"""Abastece data/ofertas_fila.json automaticamente usando Playwright local (zero IA).

Segue todas as regras do projeto (AGENTS.md):
- Só acrescenta no FINAL de data/ofertas_fila.json (nunca altera posições existentes).
- Lê o preço real na página de cada produto na hora; exige desconto >= 30% (25% para alta comissão).
- Prioriza o que as pessoas mais compram (ranking e quantidade vendida no ML), sem olhar o preço,
  e evita repetir o mesmo tipo de produto das últimas 10 ofertas. Mais vendido aceita desconto >= 15%.
- No Magalu, aceita APENAS produtos vendidos e entregues pelo próprio Magazine Luiza
  e salva a foto em assets/produtos/magalu-<codigo>.jpg.
- Na Shopee, usa só a Affiliate Open API oficial (shopee_api.py), sem abrir o site.
- Nunca repete produto já existente na fila (código ML/Magalu ou 5 primeiras palavras do título).

Exemplos:
    python auto_abastecer_fila.py --ml 1 --magalu 1 --dry-run
    python auto_abastecer_fila.py --ml 2 --magalu 2 --push
"""
from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
import time
from contextlib import nullcontext
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from playwright.sync_api import BrowserContext, Page

import fila_ml
import pelando_quentes
import price_check
import shopee_api
from auto_conferir_precos import _extract_jsonld_price, _parse_brl_number
from browser_local import is_captcha_or_challenge, open_browser_context
from config import Settings
from database import DealDatabase
from scraper import preco_antigo_confiavel

ROOT = Path(__file__).resolve().parent
FILA_PATH = ROOT / "data" / "ofertas_fila.json"
ASSETS_DIR = ROOT / "assets" / "produtos"
BRT = timezone(timedelta(hours=-3))

MIN_DISCOUNT_PCT = fila_ml.MIN_DISCOUNT_PCT
MIN_PRICE = fila_ml.MIN_PRICE
MAX_PRICE = fila_ml.MAX_PRICE
MAX_DESCONTO_NAO_OFICIAL = 60  # acima disso sem loja oficial / mais vendido / Pelando costuma ser "De" inflado
MIN_NOTA_AVALIACAO = 4.5
MIN_QTD_AVALIACOES = 50


def _desconto_suspeito(discount_pct: int, confiavel: bool) -> bool:
    """True quando o desconto passa de 60% sem validação externa, loja oficial ou alta procura."""
    return discount_pct > MAX_DESCONTO_NAO_OFICIAL and not confiavel


def _avaliacao_reprovada(nota: float | None, avaliacoes: int | None, procura: bool = False) -> bool:
    """Reprova anúncios com nota baixa (< 4.5) ou poucas avaliações (< 50) no garimpo automático."""
    if procura:
        return False
    if nota is not None and nota > 0 and nota < MIN_NOTA_AVALIACAO:
        return True
    if avaliacoes is not None and avaliacoes > 0 and avaliacoes < MIN_QTD_AVALIACOES:
        return True
    return False


def _parse_int_digits(raw: Any) -> int | None:
    s = re.sub(r"[^\d]", "", str(raw or ""))
    return int(s) if s else None


def _parse_rating(raw: Any) -> float | None:
    m = re.search(r"(\d(?:[.,]\d)?)", str(raw or ""))
    if not m:
        return None
    try:
        val = float(m.group(1).replace(",", "."))
        return val if 0 < val <= 5.0 else None
    except ValueError:
        return None


def _build_fila_price_history(fila: list[dict]) -> dict[str, list[price_check.PricePoint]]:
    """Extrai pontos de preço anteriores já registrados em ofertas_fila.json por product_key."""
    hist: dict[str, list[price_check.PricePoint]] = {}
    for item in fila:
        url = str(item.get("url") or "").strip()
        price = float(item.get("price") or 0)
        ts_raw = str(item.get("added_at") or "").strip()
        if not (url and price > 0 and ts_raw):
            continue
        try:
            dt = datetime.fromisoformat(ts_raw.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=BRT)
        except ValueError:
            continue
        pkey = price_check.product_key(url)
        hist.setdefault(pkey, []).append(price_check.PricePoint(dt, price))
    return hist


def _validar_historico_preco(
    prod: dict,
    db: DealDatabase | None,
    fila_hist: dict[str, list[price_check.PricePoint]],
    use_external: bool = True,
) -> bool:
    """Rejeita oferta marcada como 'falsa' pelo histórico local ou Zoom/Buscapé e grava a observação."""
    url = str(prod.get("url") or "").strip()
    title = str(prod.get("title") or "").strip()
    price = float(prod.get("price") or 0)
    orig = prod.get("original_price")
    anchor = float(orig) if orig else None
    if not (url and price > 0):
        return True

    pkey = price_check.product_key(url)
    points: list[price_check.PricePoint] = []
    if db is not None:
        try:
            points.extend(db.get_price_history(pkey))
        except Exception:
            pass
    points.extend(fila_hist.get(pkey, []))

    local_conclusive = False
    if points:
        verdict = price_check.evaluate_discount(price, anchor, points)
        if verdict.kind == "falsa":
            motivo = "; ".join(verdict.reasons) if verdict.reasons else "preço igual ao normal"
            print(f"[Anti-Fraude] Rejeitado pelo histórico local ({motivo}): {title[:55]}")
            return False
        local_conclusive = verdict.kind != "inconclusivo"

    all_points: list[price_check.PricePoint] = list(points)
    if use_external and not local_conclusive and title:
        try:
            ext = price_check.fetch_zoom_buscape_history(title, price, timeout=8, retries=1)
        except Exception:
            ext = None
        if ext and ext.points:
            all_points.extend(ext.points)
            # Persiste os pontos do Zoom/Buscapé no banco local para formar histórico anual de 6-12 meses
            if db is not None:
                for pt in ext.points:
                    try:
                        db.record_price(pkey, pt.price, None, source=ext.source, observed_at=pt.observed_at)
                    except Exception:
                        break
            ext_verdict = price_check.evaluate_discount(price, anchor, ext.points)
            if ext_verdict.kind == "falsa":
                motivo = "; ".join(ext_verdict.reasons) if ext_verdict.reasons else "preço igual ao normal"
                print(
                    f"[Anti-Fraude {ext.source}] Rejeitado ({motivo} | match: {ext.matched_name[:40]}): "
                    f"{title[:55]}"
                )
                return False
            if ext_verdict.kind in ("real", "meia"):
                print(
                    f"[Histórico {ext.source}] {ext_verdict.label} ({ext_verdict.period_text}): "
                    f"{title[:55]}"
                )

    # Avaliação anual (até 365 dias) SOMENTE para destacar ofertas muito expressivas (nunca exclui)
    badge = price_check.evaluate_highlight_badge(price, all_points)
    if badge:
        prod["price_badge"] = badge
        print(f"[Destaque Histórico] {badge}: {title[:55]}")

    if db is not None:
        try:
            db.record_price(pkey, price, anchor, source=str(prod.get("source") or ""))
        except Exception:
            pass
    return True

ML_VERAO_URLS = [
    "https://lista.mercadolivre.com.br/ventilador_Discount_15-100",
    "https://lista.mercadolivre.com.br/protetor-solar_Discount_15-100",
    "https://lista.mercadolivre.com.br/caixa-termica-cooler_Discount_15-100",
    "https://lista.mercadolivre.com.br/piscina-inflavel_Discount_15-100",
]

ML_KITS_URLS = [
    "https://lista.mercadolivre.com.br/kit-camisetas_Discount_20-100",
    "https://lista.mercadolivre.com.br/kit-cuecas-meias_Discount_20-100",
    "https://lista.mercadolivre.com.br/kit-potes-hermeticos_Discount_20-100",
    "https://lista.mercadolivre.com.br/kit-toalhas-banho_Discount_20-100",
]

# Destaques recorrentes das vitrines de impulso dos grandes varejistas (raio-X 31/12/2026)
ML_VITRINE_URLS = [
    "https://lista.mercadolivre.com.br/passadeira-a-vapor_Discount_20-100",
    "https://lista.mercadolivre.com.br/aspirador-portatil-sem-fio_Discount_20-100",
]

ML_OFFERS_URLS = (
    list(fila_ml.ML_BUSCAS_ALVO)
    + (ML_VERAO_URLS if fila_ml.is_temporada_verao() else [])
    + ML_KITS_URLS
    + ML_VITRINE_URLS
)

MAGALU_VITRINE_URL = "https://www.magazineluiza.com.br/selecao/ofertasdodia/"

# Buscas 1P (vendido e entregue pelo Magalu) com 1 produto por URL (juntar vários termos com + zera a busca)
MAGALU_BUSCAS_URLS = [
    "https://www.magazineluiza.com.br/busca/ventilador/?filters=entity---magazineluiza",
    "https://www.magazineluiza.com.br/busca/air+fryer/?filters=entity---magazineluiza",
    "https://www.magazineluiza.com.br/busca/aspirador/?filters=entity---magazineluiza",
    "https://www.magazineluiza.com.br/busca/purificador+de+agua/?filters=entity---magazineluiza",
    "https://www.magazineluiza.com.br/busca/liquidificador/?filters=entity---magazineluiza",
    "https://www.magazineluiza.com.br/busca/cafeteira/?filters=entity---magazineluiza",
    "https://www.magazineluiza.com.br/busca/lavadora+alta+pressao/?filters=entity---magazineluiza",
    "https://www.magazineluiza.com.br/busca/panela+de+pressao/?filters=entity---magazineluiza",
    "https://www.magazineluiza.com.br/busca/passadeira+a+vapor/?filters=entity---magazineluiza",
    "https://www.magazineluiza.com.br/busca/parafusadeira/?filters=entity---magazineluiza",
    "https://www.magazineluiza.com.br/busca/caixa+termica/?filters=entity---magazineluiza",
    "https://www.magazineluiza.com.br/busca/smartwatch/?filters=entity---magazineluiza",
]

MAGALU_OFFERS_URLS = [MAGALU_VITRINE_URL] + MAGALU_BUSCAS_URLS

AMAZON_EM_ALTA_URLS = [
    "https://www.amazon.com.br/gp/movers-and-shakers/",
]

# Mais Vendidos da Amazon por departamento (usado no resgate quando a rodada fica abaixo do mínimo)
AMAZON_BESTSELLERS_URLS = [
    "https://www.amazon.com.br/gp/bestsellers/kitchen/",
    "https://www.amazon.com.br/gp/bestsellers/home/",
    "https://www.amazon.com.br/gp/bestsellers/hi/",
    "https://www.amazon.com.br/gp/bestsellers/electronics/",
    "https://www.amazon.com.br/gp/bestsellers/sports/",
]

NETSHOES_OFFERS_URLS = [
    "https://www.netshoes.com.br/lst/ofertas",
    "https://www.netshoes.com.br/busca?nsCat=Natural&q=tenis+corrida&sort=highest-discount",
    "https://www.netshoes.com.br/busca?nsCat=Natural&q=tenis+casual&sort=highest-discount",
    "https://www.netshoes.com.br/busca?nsCat=Natural&q=camiseta+esportiva&sort=highest-discount",
    "https://www.netshoes.com.br/busca?nsCat=Natural&q=mochila+academia&sort=highest-discount",
]


def _shopee_code(url: str) -> str:
    m = re.search(r"/product/(\d+)/(\d+)", url or "")
    if m:
        return f"{m.group(1)}_{m.group(2)}"
    m2 = re.search(r"-i\.(\d+)\.(\d+)", url or "")
    if m2:
        return f"{m2.group(1)}_{m2.group(2)}"
    return ""


def _netshoes_code(url: str) -> str:
    m = re.search(r"/p/[^?#]*-([A-Z0-9]{3}-\d{4}-\d{3})", url or "", re.I)
    if m:
        return m.group(1).upper()
    m2 = re.search(r"-([A-Z0-9]{3}-\d{4}-\d{3})(?:[/?#]|$)", url or "", re.I)
    return m2.group(1).upper() if m2 else ""


def _magalu_code(url: str) -> str:
    m = re.search(r"/p/(\d+)", url or "")
    return m.group(1) if m else ""


def _amazon_asin(url: str) -> str:
    return pelando_quentes.amazon_asin(url)


def _title_key(title: str) -> str:
    words = fila_ml.norm(title).split()
    return " ".join(words[:5])


def _load_existing_keys(fila: list[dict]) -> set[str]:
    keys: set[str] = set()
    for item in fila:
        url = str(item.get("url") or "")
        mid = fila_ml.mlb_id(url)
        if mid:
            keys.add(f"ml:{mid}")
        mcode = _magalu_code(url)
        if mcode:
            keys.add(f"magalu:{mcode}")
        ncode = _netshoes_code(url)
        if ncode:
            keys.add(f"netshoes:{ncode}")
        scode = _shopee_code(url)
        if scode:
            keys.add(f"shopee:{scode}")
        asin = _amazon_asin(url)
        if asin:
            keys.add(f"amazon:{asin}")
        tkey = _title_key(str(item.get("title") or ""))
        if tkey:
            keys.add(f"t:{tkey}")
    return keys


def _is_avoided(title: str, procura: bool = False) -> bool:
    return fila_ml.nao_serve(title, procura)


def _familias_recentes(quantas: int = 10) -> set[str]:
    try:
        fila = json.loads(FILA_PATH.read_text(encoding="utf-8-sig"))
    except (OSError, json.JSONDecodeError):
        return set()
    return {fila_ml.familia(str(d.get("title") or "")) for d in fila[-quantas:]} - {""}


def _score_candidate(title: str, price: float, discount_pct: int, posicao: int = 0, vendidos: int = 0) -> int:
    """Procura (ranking e quantidade vendida) primeiro; preço não conta; evita repetir o mesmo tipo de produto."""
    return fila_ml.pontuar(title, price, discount_pct, posicao, vendidos, _familias_recentes())


ML_MAX_PAGES_PER_RUN = 4
ML_PAGE_PAUSE_S = 4.0


def _selecionar_urls_ml_rodada(
    urls: list[str],
    max_pages: int = ML_MAX_PAGES_PER_RUN,
    agora: datetime | None = None,
) -> list[str]:
    """Seleciona um recorte rotativo de páginas do ML por rodada para evitar rajadas."""
    if not urls or max_pages <= 0:
        return []
    qtd = min(max_pages, len(urls))
    dt = agora or datetime.now(BRT)
    slot = dt.toordinal() * 12 + (dt.hour // 2)
    inicio = (slot * qtd) % len(urls)
    return [urls[(inicio + i) % len(urls)] for i in range(qtd)]


def _collect_ml_candidates(ctx: BrowserContext, existing: set[str], max_pages: int = ML_MAX_PAGES_PER_RUN) -> list[dict]:
    """Coleta links candidatos nas páginas de ofertas do Mercado Livre em rodízio leve."""
    candidates: list[dict] = []
    seen_urls: set[str] = set()
    urls_rodada = _selecionar_urls_ml_rodada(ML_OFFERS_URLS, max_pages=max_pages)
    for idx, url in enumerate(urls_rodada):
        if idx > 0:
            time.sleep(ML_PAGE_PAUSE_S)
        page = ctx.new_page()
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=50000)
            page.wait_for_timeout(3000)
            if is_captcha_or_challenge(page):
                print(f"[ML] Aviso: CAPTCHA em {url} — pulando.")
                break
            # Extrai cartões via JS na página real do navegador
            items = page.evaluate("""() => {
                const out = [];
                const cards = document.querySelectorAll('.poly-card, .promotion-item');
                for (const c of cards) {
                    const a = c.querySelector('a.poly-component__title, a.promotion-item__link-container, a[href*="/p/MLB"]');
                    if (!a || !a.href) continue;
                    const title = (a.innerText || a.getAttribute('title') || '').trim();
                    const curEl = c.querySelector('.poly-price__current .andes-money-amount__fraction, .andes-money-amount:not(.andes-money-amount--previous) .andes-money-amount__fraction');
                    const oldEl = c.querySelector('s .andes-money-amount__fraction, .andes-money-amount--previous .andes-money-amount__fraction');
                    const discEl = c.querySelector('.andes-money-amount__discount, .poly-price__discount-polylabel, .promotion-item__discount-text');
                    out.push({
                        title,
                        url: a.href.split('#')[0].split('?')[0],
                        cur: curEl ? curEl.innerText : '',
                        old: oldEl ? oldEl.innerText : '',
                        disc: discEl ? discEl.innerText : '',
                        texto: (c.innerText || '').slice(0, 600),
                    });
                }
                return out;
            }""")
            for it in items:
                link = str(it.get("url") or "")
                title = str(it.get("title") or "").strip()
                posicao, vendidos = fila_ml.ler_procura(str(it.get("texto") or ""))
                procura = fila_ml.tem_procura(posicao, vendidos)
                if not link or not title or "click1.mercadolivre" in link:
                    continue
                if link in seen_urls or _is_avoided(title, procura):
                    continue
                mid = fila_ml.mlb_id(link)
                tkey = _title_key(title)
                if (mid and f"ml:{mid}" in existing) or (tkey and f"t:{tkey}" in existing):
                    continue
                cur = _parse_brl_number(it.get("cur")) or 0.0
                old = _parse_brl_number(it.get("old")) or 0.0
                disc_m = re.search(r"(\d+)\s*%", str(it.get("disc") or ""))
                disc = int(disc_m.group(1)) if disc_m else (round((1 - cur / old) * 100) if old > cur > 0 else 0)
                if disc < fila_ml.min_desconto_para(title, procura):
                    continue
                if cur and not (MIN_PRICE <= cur <= MAX_PRICE):
                    continue
                seen_urls.add(link)
                candidates.append({
                    "title": title,
                    "url": link,
                    "score": _score_candidate(title, cur or 150.0, disc, posicao, vendidos),
                    "posicao": posicao,
                    "vendidos": vendidos,
                })
        except Exception as exc:
            print(f"[ML] Aviso ao ler {url}: {exc}")
        finally:
            try:
                page.close()
            except Exception:
                pass
    candidates.sort(key=lambda c: c["score"], reverse=True)
    return candidates


def _verify_ml_product(ctx: BrowserContext, url: str, posicao: int = 0, vendidos: int = 0, procura: bool = False) -> dict | None:
    """Abre a página do produto no ML e lê título, preço atual, preço original e imagem."""
    page = ctx.new_page()
    try:
        page.goto(url, wait_until="domcontentloaded", timeout=50000)
        page.wait_for_timeout(3000)
        if is_captcha_or_challenge(page):
            return None
        data = page.evaluate("""() => {
            const h1 = document.querySelector('h1.ui-pdp-title, h1');
            const title = h1 ? h1.innerText.trim() : '';
            const bodyTxt = (document.body.innerText || '').slice(0, 3500).toLowerCase();
            if (bodyTxt.includes('publicação pausada') || bodyTxt.includes('anúncio pausado') || bodyTxt.includes('sem estoque')) {
                return { unavailable: true };
            }
            const curMeta = document.querySelector('meta[itemprop="price"]');
            const curFrac = document.querySelector('.ui-pdp-price__second-line .andes-money-amount__fraction, .ui-pdp-price__main-container .andes-money-amount:not(.andes-money-amount--previous) .andes-money-amount__fraction');
            const curCents = document.querySelector('.ui-pdp-price__second-line .andes-money-amount__cents, .ui-pdp-price__main-container .andes-money-amount:not(.andes-money-amount--previous) .andes-money-amount__cents');
            const oldWrap = document.querySelector('.ui-pdp-price__original-value, s.andes-money-amount--previous');
            const oldFrac = oldWrap ? oldWrap.querySelector('.andes-money-amount__fraction') : null;
            const oldCents = oldWrap ? oldWrap.querySelector('.andes-money-amount__cents') : null;
            const ogImg = document.querySelector('meta[property="og:image"]');
            const galImg = document.querySelector('.ui-pdp-gallery__figure img');
            const ratingEl = document.querySelector('.ui-pdp-review__rating');
            const revEl = document.querySelector('.ui-pdp-review__amount');
            const sellerTxt = (
                (document.querySelector('.ui-pdp-seller__header__title, .ui-pdp-seller__label-sold, .ui-pdp-official-store-link') || {}).innerText || ''
            ).toLowerCase();
            return {
                unavailable: false,
                title,
                curMeta: curMeta ? curMeta.getAttribute('content') : '',
                curTxt: curFrac ? (curFrac.innerText.trim() + ',' + (curCents ? curCents.innerText.trim() : '00')) : '',
                oldTxt: oldFrac ? (oldFrac.innerText.trim() + ',' + (oldCents ? oldCents.innerText.trim() : '00')) : '',
                imageUrl: (ogImg && ogImg.getAttribute('content')) || (galImg && galImg.getAttribute('src')) || '',
                ratingTxt: ratingEl ? ratingEl.innerText.trim() : '',
                reviewsTxt: revEl ? revEl.innerText.trim() : '',
                officialStore: sellerTxt.includes('loja oficial') || !!document.querySelector('.ui-pdp-official-store-link'),
            };
        }""")
        if not data or data.get("unavailable"):
            return None
        title = str(data.get("title") or "").strip()
        price = _parse_brl_number(data.get("curTxt")) or _parse_brl_number(data.get("curMeta"))
        original = _parse_brl_number(data.get("oldTxt"))
        image_url = str(data.get("imageUrl") or "").strip()
        if not (title and price and original and image_url):
            return None
        if not preco_antigo_confiavel(title, price, original):
            return None
        if original <= price or not (MIN_PRICE <= price <= MAX_PRICE):
            return None
        discount_pct = round((1.0 - price / original) * 100)
        tem_proc = procura or fila_ml.tem_procura(posicao, vendidos)
        official = bool(data.get("officialStore"))
        if _desconto_suspeito(discount_pct, confiavel=(tem_proc or official)):
            print(f"[ML] Desconto suspeito ({discount_pct}% OFF sem loja oficial/alta procura), pulando: {title[:50]}")
            return None
        nota = _parse_rating(data.get("ratingTxt"))
        avaliacoes = _parse_int_digits(data.get("reviewsTxt"))
        if _avaliacao_reprovada(nota, avaliacoes, procura=procura):
            print(f"[ML] Avaliação baixa/insuficiente (nota={nota}, aval={avaliacoes}), pulando: {title[:50]}")
            return None
        if discount_pct < fila_ml.min_desconto_para(title, tem_proc) or _is_avoided(title, tem_proc):
            return None
        clean_url = page.url.split("#")[0].split("?")[0]
        return {
            "title": title,
            "source": "Mercado Livre",
            "price": round(price, 2),
            "original_price": round(original, 2),
            "discount_percent": discount_pct,
            "url": clean_url,
            "image_url": image_url,
            "added_at": datetime.now(BRT).isoformat(timespec="seconds"),
            **({"vendidos": vendidos} if vendidos else {}),
        }
    except Exception as exc:
        print(f"[ML] Aviso ao verificar {url}: {exc}")
        return None
    finally:
        try:
            page.close()
        except Exception:
            pass


def _collect_magalu_candidates(ctx: BrowserContext, existing: set[str]) -> list[dict]:
    """Coleta links candidatos na vitrine Ofertas do Dia + 3 buscas 1P em rodízio do Magazine Luiza."""
    candidates: list[dict] = []
    seen_codes: set[str] = set()
    urls_rodada = [MAGALU_VITRINE_URL] + _selecionar_urls_ml_rodada(MAGALU_BUSCAS_URLS, max_pages=3)
    for url in urls_rodada:
        page = ctx.new_page()
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=50000)
            page.wait_for_timeout(3500)
            if is_captcha_or_challenge(page):
                print(f"[Magalu] Aviso: CAPTCHA em {url} — pulando.")
                break
            items = page.evaluate("""() => {
                const out = [];
                const links = document.querySelectorAll('a[href*="/p/"]');
                for (const a of links) {
                    const href = a.href || '';
                    if (!/\\/p\\/\\d+/.test(href)) continue;
                    const titleEl = a.querySelector('[data-testid="product-title"], h2, h3');
                    const title = (titleEl ? titleEl.innerText : a.innerText || '').trim().split('\\n')[0];
                    const curEl = a.querySelector('[data-testid="price-value"]');
                    const oldEl = a.querySelector('[data-testid="price-original"]');
                    out.push({
                        title,
                        url: href.split('#')[0].split('?')[0],
                        cur: curEl ? curEl.innerText : '',
                        old: oldEl ? oldEl.innerText : '',
                    });
                }
                return out;
            }""")
            for it in items:
                link = str(it.get("url") or "")
                title = str(it.get("title") or "").strip()
                code = _magalu_code(link)
                if not (link and title and code) or code in seen_codes or _is_avoided(title):
                    continue
                tkey = _title_key(title)
                if f"magalu:{code}" in existing or (tkey and f"t:{tkey}" in existing):
                    continue
                cur = _parse_brl_number(it.get("cur")) or 0.0
                old = _parse_brl_number(it.get("old")) or 0.0
                disc = round((1 - cur / old) * 100) if old > cur > 0 else 0
                if old > 0 and disc < fila_ml.min_desconto_para(title, loja="magalu") - 5:
                    continue
                if cur and not (MIN_PRICE <= cur <= MAX_PRICE):
                    continue
                seen_codes.add(code)
                candidates.append({
                    "title": title,
                    "url": link,
                    "score": _score_candidate(title, cur or 150.0, disc or 40),
                })
        except Exception as exc:
            print(f"[Magalu] Aviso ao ler {url}: {exc}")
        finally:
            try:
                page.close()
            except Exception:
                pass
    candidates.sort(key=lambda c: c["score"], reverse=True)
    return candidates


def _is_valid_image_bytes(raw: bytes) -> bool:
    if not raw or len(raw) < 4000:
        return False
    # Rejeita respostas HTML de bloqueio/403 do CDN
    head = raw[:64].lstrip().lower()
    if head.startswith((b"<html", b"<!doctype", b"<svg", b"{")):
        return False
    try:
        import io
        from PIL import Image
        im = Image.open(io.BytesIO(raw))
        return im.width >= 120 and im.height >= 120
    except Exception:
        return True


def _download_product_image(page: Page, image_url: str, prefix: str, code: str) -> str:
    """Baixa a foto do produto para assets/produtos/<prefix>-<codigo>.jpg (evita bloqueio de CDN)."""
    if not (image_url and code):
        return image_url
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    safe_code = re.sub(r"[^a-zA-Z0-9_-]", "", code).lower()
    dest = ASSETS_DIR / f"{prefix}-{safe_code}.jpg"
    headers = {
        "Accept": "image/jpeg,image/png,image/webp,*/*;q=0.8",
        "Referer": page.url or "https://www.magazineluiza.com.br/",
    }
    try:
        resp = page.request.get(image_url, headers=headers, timeout=20000)
        body = resp.body() if resp.ok else b""
        if _is_valid_image_bytes(body):
            dest.write_bytes(body)
            return f"assets/produtos/{prefix}-{safe_code}.jpg"
    except Exception:
        pass
    # Fallback 1: captura a foto principal pelos seletores específicos da galeria
    selectors = [
        'img[data-testid="image-selected"]',
        '[data-testid="image-selected"] img',
        '[data-testid="image-selected-thumbnail"] img',
        'img[src*="static.netshoes.com.br"]',
        'img[src*="susercontent.com"]',
    ]
    for sel in selectors:
        try:
            img_el = page.locator(sel).first
            if img_el.count() > 0:
                img_el.scroll_into_view_if_needed(timeout=4000)
                shot = img_el.screenshot(type="jpeg", quality=92, timeout=8000)
                if _is_valid_image_bytes(shot):
                    dest.write_bytes(shot)
                    return f"assets/produtos/{prefix}-{safe_code}.jpg"
        except Exception:
            continue
    # Fallback 2: encontra a maior imagem visível do produto na página (evita ícones/logos)
    try:
        best_src = page.evaluate("""() => {
            let best = null;
            let bestArea = 0;
            for (const img of document.querySelectorAll('img')) {
                const rect = img.getBoundingClientRect();
                const w = Math.max(img.naturalWidth || 0, rect.width || 0);
                const h = Math.max(img.naturalHeight || 0, rect.height || 0);
                if (w < 250 || h < 250) continue;
                const area = w * h;
                if (area > bestArea && img.src) {
                    bestArea = area;
                    best = img.src;
                }
            }
            return best;
        }""")
        if best_src:
            img_el = page.locator(f'img[src="{best_src}"]').first
            if img_el.count() > 0:
                img_el.scroll_into_view_if_needed(timeout=4000)
                shot = img_el.screenshot(type="jpeg", quality=92, timeout=8000)
                if _is_valid_image_bytes(shot):
                    dest.write_bytes(shot)
                    return f"assets/produtos/{prefix}-{safe_code}.jpg"
    except Exception:
        pass
    return image_url


def _collect_netshoes_candidates(ctx: BrowserContext, existing: set[str]) -> list[dict]:
    """Coleta links candidatos nas páginas de ofertas/busca da Netshoes."""
    candidates: list[dict] = []
    seen_codes: set[str] = set()
    for url in NETSHOES_OFFERS_URLS:
        page = ctx.new_page()
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=50000)
            page.wait_for_timeout(3500)
            if is_captcha_or_challenge(page):
                print(f"[Netshoes] Aviso: CAPTCHA em {url} — pulando.")
                break
            items = page.evaluate("""() => {
                const out = [];
                const links = document.querySelectorAll('a[href*="/p/"]');
                for (const a of links) {
                    const href = a.href || '';
                    if (!href.includes('netshoes.com.br/p/')) continue;
                    const card = a.closest('article, [class*="card"], [class*="item"], li') || a;
                    const titleEl = card.querySelector('h2, h3, [class*="title"], [class*="name"]');
                    const title = (titleEl ? titleEl.innerText : a.getAttribute('title') || a.innerText || '').trim().split('\\n')[0];
                    const txt = (card.innerText || '');
                    const prices = txt.match(/R\\$\\s*[\\d.]+,\\d{2}/g) || [];
                    const discM = txt.match(/(\\d+)%\\s*OFF/i);
                    out.push({
                        title,
                        url: href.split('#')[0].split('?')[0],
                        prices,
                        disc: discM ? discM[1] : '',
                    });
                }
                return out;
            }""")
            for it in items:
                link = str(it.get("url") or "")
                title = str(it.get("title") or "").strip()
                code = _netshoes_code(link) or link.rstrip("/").split("/")[-1]
                if not (link and title and code) or code in seen_codes or _is_avoided(title):
                    continue
                tkey = _title_key(title)
                if f"netshoes:{code}" in existing or (tkey and f"t:{tkey}" in existing):
                    continue
                nums = [v for v in (_parse_brl_number(p) for p in (it.get("prices") or [])) if v]
                cur = min(nums) if nums else 0.0
                old = max(nums) if len(nums) >= 2 else 0.0
                disc = int(it["disc"]) if str(it.get("disc") or "").isdigit() else (
                    round((1 - cur / old) * 100) if old > cur > 0 else 0
                )
                if disc and disc < fila_ml.min_desconto_para(title, loja="netshoes") - 5:
                    continue
                if cur and not (MIN_PRICE <= cur <= MAX_PRICE):
                    continue
                seen_codes.add(code)
                candidates.append({
                    "title": title,
                    "url": link,
                    "score": _score_candidate(title, cur or 180.0, disc or 40),
                })
        except Exception as exc:
            print(f"[Netshoes] Aviso ao ler {url}: {exc}")
        finally:
            try:
                page.close()
            except Exception:
                pass
    candidates.sort(key=lambda c: c["score"], reverse=True)
    return candidates


def _verify_netshoes_product(ctx: BrowserContext, url: str, dry_run: bool, procura: bool = False) -> dict | None:
    """Abre a página do produto na Netshoes e lê título, preço atual, preço original e imagem."""
    page = ctx.new_page()
    try:
        page.goto(url, wait_until="domcontentloaded", timeout=50000)
        page.wait_for_timeout(3500)
        if is_captcha_or_challenge(page):
            return None
        data = page.evaluate("""() => {
            const bodyTxt = (document.body.innerText || '');
            const low = bodyTxt.toLowerCase();
            if (low.includes('produto indisponível') || low.includes('produto esgotado') || low.includes('ops! produto')) {
                return { unavailable: true };
            }
            const h1 = document.querySelector('h1');
            const oldEl = document.querySelector('del, s, [class*="list-price"], [class*="old-price"], [class*="reduce"]');
            const curEl = document.querySelector('[data-testid="price-value"], .default-price strong, .saleInCents-value, [class*="sale-price"]');
            const ogImg = document.querySelector('meta[property="og:image"]');
            const mainImg = document.querySelector('img[src*="static.netshoes.com.br"]');
            // Fallback: busca preços no bloco principal
            const priceBox = document.querySelector('[class*="price-box"], [class*="price__"], main');
            const boxPrices = priceBox ? (priceBox.innerText.match(/R\\$\\s*[\\d.]+,\\d{2}/g) || []).slice(0, 6) : [];
            return {
                unavailable: false,
                title: h1 ? h1.innerText.trim() : '',
                curTxt: curEl ? curEl.innerText.trim() : '',
                oldTxt: oldEl ? oldEl.innerText.trim() : '',
                boxPrices,
                imageUrl: (ogImg && ogImg.getAttribute('content')) || (mainImg && mainImg.getAttribute('src')) || '',
            };
        }""")
        if not data or data.get("unavailable"):
            return None
        title = str(data.get("title") or "").strip()
        price = _parse_brl_number(data.get("curTxt"))
        if price is None:
            price, oos = _extract_jsonld_price(page)
            if oos:
                return None
        original = _parse_brl_number(data.get("oldTxt"))
        if not (price and original):
            nums = sorted({v for v in (_parse_brl_number(p) for p in (data.get("boxPrices") or [])) if v})
            if len(nums) >= 2:
                price = price or nums[0]
                original = original or nums[-1]
        image_url = str(data.get("imageUrl") or "").strip()
        if not (title and price and original and image_url):
            return None
        if original <= price or not (MIN_PRICE <= price <= MAX_PRICE):
            return None
        discount_pct = round((1.0 - price / original) * 100)
        if discount_pct < fila_ml.min_desconto_para(title, procura, loja="netshoes") or _is_avoided(title, procura):
            return None
        clean_url = page.url.split("#")[0].split("?")[0]
        code = _netshoes_code(clean_url) or clean_url.rstrip("/").split("/")[-1][:16]
        final_img = image_url if dry_run else _download_product_image(page, image_url, "netshoes", code)
        # Netshoes também bloqueia CDN em datacenter: exige foto local salva em assets/produtos/
        if not dry_run and not str(final_img).startswith("assets/produtos/"):
            print(f"[Netshoes] Pulando {title[:45]} — foto não pôde ser salva localmente.")
            return None
        return {
            "title": title,
            "source": "Netshoes",
            "price": round(price, 2),
            "original_price": round(original, 2),
            "discount_percent": discount_pct,
            "url": clean_url,
            "image_url": final_img,
            "added_at": datetime.now(BRT).isoformat(timespec="seconds"),
        }
    except Exception as exc:
        print(f"[Netshoes] Aviso ao verificar {url}: {exc}")
        return None
    finally:
        try:
            page.close()
        except Exception:
            pass


def _download_magalu_image(page: Page, image_url: str, code: str) -> str:
    return _download_product_image(page, image_url, "magalu", code)


def _verify_magalu_product(ctx: BrowserContext, url: str, dry_run: bool, procura: bool = False) -> dict | None:
    """Abre a página do produto no Magalu e exige vendido e entregue pelo próprio Magazine Luiza."""
    page = ctx.new_page()
    try:
        page.goto(url, wait_until="domcontentloaded", timeout=50000)
        page.wait_for_timeout(3500)
        if is_captcha_or_challenge(page):
            return None
        data = page.evaluate("""() => {
            const unavail = document.querySelector('[data-testid="product-unavailable"]');
            if (unavail) return { unavailable: true };
            const bodyTxt = (document.body.innerText || '');
            const low = bodyTxt.toLowerCase();
            if (low.includes('produto indisponível') || low.includes('este produto não está disponível')) {
                return { unavailable: true };
            }
            const h1 = document.querySelector('[data-testid="heading-product-title"], h1');
            const curEl = document.querySelector('[data-testid="price-value"]');
            const oldEl = document.querySelector('[data-testid="price-original"]');
            const ogImg = document.querySelector('meta[property="og:image"]');
            const mainImg = document.querySelector('[data-testid="image-selected-thumbnail"] img, img[data-testid="image-selected"]');
            // Verifica se é vendido e entregue pelo próprio Magazine Luiza
            const soldByMagalu = /vendido\\s+e\\s+entregue\\s+por\\s+magalu|vendido\\s+e\\s+entregue\\s+por\\s+magazine\\s+luiza/i.test(bodyTxt);
            let jsonSellerMagalu = false;
            const nextData = document.querySelector('#__NEXT_DATA__');
            if (nextData && nextData.textContent) {
                if (/"seller_id"\\s*:\\s*"magazineluiza"/i.test(nextData.textContent) ||
                    /"seller"\\s*:\\s*\\{[^}]*"id"\\s*:\\s*"magazineluiza"/i.test(nextData.textContent)) {
                    jsonSellerMagalu = true;
                }
            }
            return {
                unavailable: false,
                title: h1 ? h1.innerText.trim() : '',
                curTxt: curEl ? curEl.innerText.trim() : '',
                oldTxt: oldEl ? oldEl.innerText.trim() : '',
                imageUrl: (ogImg && ogImg.getAttribute('content')) || (mainImg && mainImg.getAttribute('src')) || '',
                isOwnSeller: soldByMagalu || jsonSellerMagalu,
            };
        }""")
        if not data or data.get("unavailable") or not data.get("isOwnSeller"):
            return None
        title = str(data.get("title") or "").strip()
        price = _parse_brl_number(data.get("curTxt"))
        if price is None:
            price, oos = _extract_jsonld_price(page)
            if oos:
                return None
        original = _parse_brl_number(data.get("oldTxt"))
        image_url = str(data.get("imageUrl") or "").strip()
        if not (title and price and original and image_url):
            return None
        if original <= price or not (MIN_PRICE <= price <= MAX_PRICE):
            return None
        discount_pct = round((1.0 - price / original) * 100)
        if discount_pct < fila_ml.min_desconto_para(title, procura, loja="magalu") or _is_avoided(title, procura):
            return None
        clean_url = page.url.split("#")[0].split("?")[0]
        code = _magalu_code(clean_url)
        final_img = image_url if dry_run else _download_magalu_image(page, image_url, code)
        # Magalu bloqueia CDN externo em datacenter: exige foto local salva em assets/produtos/
        if not dry_run and not str(final_img).startswith("assets/produtos/"):
            print(f"[Magalu] Pulando {title[:45]} — foto não pôde ser salva localmente.")
            return None
        return {
            "title": title,
            "source": "Magazine Luiza",
            "price": round(price, 2),
            "original_price": round(original, 2),
            "discount_percent": discount_pct,
            "url": clean_url,
            "image_url": final_img,
            "added_at": datetime.now(BRT).isoformat(timespec="seconds"),
        }
    except Exception as exc:
        print(f"[Magalu] Aviso ao verificar {url}: {exc}")
        return None
    finally:
        try:
            page.close()
        except Exception:
            pass


def _git_push_fila(added: list[dict]) -> None:
    git_dir = ROOT / ".git"
    if (git_dir / "rebase-merge" / "head-name").exists() or (git_dir / "rebase-apply" / "head-name").exists():
        print("[AVISO] Repositório local em rebase — pulando git push automático.")
        return
    files = ["data/ofertas_fila.json"]
    for item in added:
        img = str(item.get("image_url") or "")
        if img.startswith("assets/produtos/") and (ROOT / img).exists():
            files.append(img)
    subprocess.run(["git", "add", "-f", "--", *files], cwd=ROOT, check=False)
    diff = subprocess.run(["git", "diff", "--cached", "--quiet", "--", *files], cwd=ROOT)
    if diff.returncode == 0:
        return
    subprocess.run(
        ["git", "commit", "-m", f"chore: abastecer fila (+{len(added)} ofertas)", "--", *files],
        cwd=ROOT,
        check=False,
    )
    subprocess.run(["git", "push", "origin", "HEAD:main"], cwd=ROOT, check=False)


def _collect_shopee_candidates(existing: set[str], familias_da_rodada: set[str] | None = None) -> list[dict]:
    """Ofertas da API da Shopee ainda fora da fila e de tipos que não apareceram há pouco, melhores primeiro."""
    evitar = _familias_recentes() | (familias_da_rodada or set())
    candidates = [
        o for o in shopee_api.buscar_ofertas()
        if f"shopee:{_shopee_code(o['url'])}" not in existing
        and f"t:{_title_key(o['title'])}" not in existing
        and fila_ml.familia(o["title"]) not in evitar
    ]
    candidates.sort(
        key=lambda o: fila_ml.pontuar(o["title"], o["price"], o["discount_percent"], vendidos=o.get("vendidos", 0)),
        reverse=True,
    )
    return candidates


def _verify_shopee_product(url: str, procura: bool = False) -> dict | None:
    """Confere preço e desconto atuais de um produto da Shopee pela API oficial."""
    code = _shopee_code(url)
    if not code:
        return None
    loja, item = code.split("_")
    try:
        return shopee_api.conferir_produto(int(loja), int(item), procura)
    except shopee_api.ShopeeApiError as exc:
        print(f"[Shopee] Aviso ao verificar {url}: {exc}")
        return None


def _collect_amazon_em_alta_candidates(
    ctx: BrowserContext,
    existing: set[str],
    urls: list[str] | None = None,
    label: str = "Amazon Em Alta",
) -> list[dict]:
    """Coleta candidatos das vitrines 'Em Alta' ou 'Mais Vendidos' da Amazon Brasil."""
    candidates: list[dict] = []
    seen_asins: set[str] = set()
    for url in (urls or AMAZON_EM_ALTA_URLS):
        page = ctx.new_page()
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=45000)
            page.wait_for_timeout(3500)
            if is_captcha_or_challenge(page):
                print(f"[{label}] Aviso: CAPTCHA em {url} — pulando.")
                break
            page.evaluate("window.scrollBy(0, 900)")
            page.wait_for_timeout(1200)
            items = page.evaluate("""() => {
                const out = [];
                const seen = new Set();
                const links = document.querySelectorAll('a[href*="/dp/"]');
                for (const a of links) {
                    const m = (a.href || '').match(/\\/dp\\/([A-Z0-9]{10})/i);
                    if (!m) continue;
                    const asin = m[1].toUpperCase();
                    if (seen.has(asin)) continue;
                    const card = a.closest('#gridItemRoot, .zg-grid-general-faceout, .p13n-sc-uncoverable-faceout, li') || a.parentElement;
                    const txt = (card ? card.innerText : a.innerText || '').trim();
                    const img = card ? card.querySelector('img[alt]') : a.querySelector('img[alt]');
                    const titleEl = card ? card.querySelector('.p13n-sc-truncate-desktop-type2, [class*="Title"], span.a-truncate-full') : null;
                    const lines = txt.split('\\n').map(s => s.trim()).filter(s => s.length > 14 && !/^R\\$|^\\d+%|^oferta|^patrocinado/i.test(s));
                    let title = (titleEl ? titleEl.innerText : '') || (img ? img.getAttribute('alt') : '') || lines[0] || '';
                    title = title.trim().split('\\n')[0];
                    if (!title || title.length < 6) continue;
                    seen.add(asin);
                    const priceM = txt.match(/R\\$\\s*([\\d.]+,\\d{2})/);
                    out.push({
                        asin,
                        title: title.slice(0, 140),
                        url: 'https://www.amazon.com.br/dp/' + asin,
                        cur: priceM ? priceM[1] : '',
                    });
                }
                return out.slice(0, 40);
            }""")
            for it in items:
                asin = str(it.get("asin") or "").upper()
                title = str(it.get("title") or "").strip()
                link = str(it.get("url") or "")
                if not (asin and title and link) or asin in seen_asins:
                    continue
                if _is_avoided(title, procura=False):
                    continue
                tkey = _title_key(title)
                if f"amazon:{asin}" in existing or (tkey and f"t:{tkey}" in existing):
                    continue
                cur = _parse_brl_number(it.get("cur")) or 0.0
                if cur and not (MIN_PRICE <= cur <= MAX_PRICE):
                    continue
                seen_asins.add(asin)
                candidates.append({
                    "title": title,
                    "url": link,
                    "score": _score_candidate(title, cur or 150.0, 30, posicao=5),
                })
        except Exception as exc:
            print(f"[{label}] Aviso ao ler {url}: {exc}")
        finally:
            try:
                page.close()
            except Exception:
                pass
    candidates.sort(key=lambda c: c["score"], reverse=True)
    return candidates


def _verify_amazon_product(ctx: BrowserContext, url: str, dry_run: bool = False, procura: bool = True) -> dict | None:
    """Abre a página do produto na Amazon Brasil, valida preço real e devolve URL limpa /dp/ASIN."""
    page = ctx.new_page()
    try:
        page.goto(url, wait_until="domcontentloaded", timeout=50000)
        page.wait_for_timeout(3500)
        if is_captcha_or_challenge(page):
            return None
        data = page.evaluate("""() => {
            const outOfStock = document.querySelector('#outOfStock, #availability .a-color-price');
            const availTxt = ((document.querySelector('#availability') || {}).innerText || '').toLowerCase();
            if (availTxt.includes('não disponível') || availTxt.includes('indisponível')) {
                return { unavailable: true };
            }
            const t = document.querySelector('#productTitle');
            const curEl = document.querySelector(
                '#corePriceDisplay_desktop_feature_div .priceToPay .a-offscreen, ' +
                '#corePrice_feature_div .apexPriceToPay .a-offscreen, ' +
                '.priceToPay .a-offscreen, ' +
                '.a-price .a-offscreen'
            );
            const oldEl = document.querySelector(
                '#corePriceDisplay_desktop_feature_div .basisPrice .a-offscreen, ' +
                '.basisPrice .a-offscreen'
            );
            const imgEl = document.querySelector('#landingImage, #imgBlkFront');
            const ogImg = document.querySelector('meta[property="og:image"]');
            const ratingEl = document.querySelector('#acrPopover .a-icon-alt, [data-hook="rating-out-of-text"]');
            const revEl = document.querySelector('#acrCustomerReviewText');
            return {
                unavailable: false,
                title: t ? t.innerText.trim() : '',
                curTxt: curEl ? curEl.innerText.trim() : '',
                oldTxt: oldEl ? oldEl.innerText.trim() : '',
                imageUrl: (imgEl && (imgEl.getAttribute('data-old-hires') || imgEl.getAttribute('src'))) ||
                          (ogImg && ogImg.getAttribute('content')) || '',
                ratingTxt: ratingEl ? ratingEl.innerText.trim() : '',
                reviewsTxt: revEl ? revEl.innerText.trim() : '',
            };
        }""")
        if not data or data.get("unavailable"):
            return None
        title = str(data.get("title") or "").strip()
        price = _parse_brl_number(data.get("curTxt"))
        original = _parse_brl_number(data.get("oldTxt"))
        image_url = str(data.get("imageUrl") or "").strip()
        asin = _amazon_asin(page.url or url)
        if not (title and price and original and image_url and asin):
            return None
        if not preco_antigo_confiavel(title, price, original):
            print(f"[Amazon] Preço antigo suspeito (R$ {original} p/ R$ {price}), pulando: {title[:50]}")
            return None
        if original <= price or not (MIN_PRICE <= price <= MAX_PRICE):
            return None
        discount_pct = round((1.0 - price / original) * 100)
        nota = _parse_rating(data.get("ratingTxt"))
        avaliacoes = _parse_int_digits(data.get("reviewsTxt"))
        if _avaliacao_reprovada(nota, avaliacoes, procura=procura):
            print(f"[Amazon] Avaliação baixa/insuficiente (nota={nota}, aval={avaliacoes}), pulando: {title[:50]}")
            return None
        if discount_pct < fila_ml.min_desconto_para(title, procura) or _is_avoided(title, procura):
            return None
        return {
            "title": title,
            "source": "Amazon",
            "price": round(price, 2),
            "original_price": round(original, 2),
            "discount_percent": discount_pct,
            "url": f"https://www.amazon.com.br/dp/{asin}",
            "image_url": image_url,
            "added_at": datetime.now(BRT).isoformat(timespec="seconds"),
        }
    except Exception as exc:
        print(f"[Amazon] Aviso ao verificar {url}: {exc}")
        return None
    finally:
        try:
            page.close()
        except Exception:
            pass


def _product_existing_key(prod: dict) -> str:
    url = str(prod.get("url") or "")
    src = str(prod.get("source") or "").lower()
    if "mercado livre" in src:
        mid = fila_ml.mlb_id(url)
        return f"ml:{mid}" if mid else ""
    if "magazine" in src or "magalu" in src:
        code = _magalu_code(url)
        return f"magalu:{code}" if code else ""
    if "shopee" in src:
        code = _shopee_code(url)
        return f"shopee:{code}" if code else ""
    if "netshoes" in src:
        code = _netshoes_code(url)
        return f"netshoes:{code}" if code else ""
    if "amazon" in src:
        asin = _amazon_asin(url)
        return f"amazon:{asin}" if asin else ""
    return ""


def _verify_pelando_candidate(ctx: BrowserContext, cand: dict, dry_run: bool) -> dict | None:
    loja = cand.get("loja")
    url = str(cand.get("url") or "")
    if loja == "ml":
        prod = _verify_ml_product(ctx, url, procura=True)
    elif loja == "magalu":
        prod = _verify_magalu_product(ctx, url, dry_run=dry_run, procura=True)
    elif loja == "shopee":
        prod = _verify_shopee_product(url, procura=True)
    elif loja == "netshoes":
        prod = _verify_netshoes_product(ctx, url, dry_run=dry_run, procura=True)
    elif loja == "amazon":
        prod = _verify_amazon_product(ctx, url, dry_run=dry_run, procura=True)
    else:
        return None
    if not prod:
        return None
    atrativo = fila_ml.is_atrativo(prod["title"])
    if fila_ml.nao_serve(prod["title"], procura=atrativo):
        print(f"[Pelando/HardMOB] Produto fora do perfil ({prod['title'][:55]}), pulando.")
        return None
    if not atrativo and prod["discount_percent"] < 25:
        print(
            f"[Pelando/HardMOB] Desconto fraco ({prod['discount_percent']}% OFF) "
            f"para item fora das categorias âncora, pulando: {prod['title'][:55]}"
        )
        return None
    return prod


def run(
    n_ml: int,
    n_magalu: int,
    n_netshoes: int,
    dry_run: bool,
    headless: bool,
    push: bool,
    n_shopee: int = 0,
    n_pelando: int = 0,
    pelando_min_temp: int = 80,
    n_hardmob: int = 0,
    n_amazon_em_alta: int = 0,
    min_itens: int = 0,
) -> int:
    fila = json.loads(FILA_PATH.read_text(encoding="utf-8-sig")) if FILA_PATH.exists() else []
    existing = _load_existing_keys(fila)
    added: list[dict] = []

    # A Shopee vem da API: rodada só com ela não abre o navegador
    usa_navegador = any(n > 0 for n in (n_ml, n_magalu, n_netshoes, n_pelando, n_hardmob, n_amazon_em_alta))
    with open_browser_context(headless=headless) if usa_navegador else nullcontext() as ctx:
        # 0. Termômetro Pelando (ofertas bombando, validadas direto na loja para gerar o nosso link)
        pelando_picked: list[dict] = []
        p_cands: list[dict] = []
        h_cands: list[dict] = []
        a_cands: list[dict] = []
        n_cands: list[dict] = []
        m_cands: list[dict] = []
        s_cands: list[dict] = []
        familias_bombando: set[str] = set()
        if n_pelando > 0:
            print(f"Buscando até {n_pelando} oferta(s) bombando no Pelando (temp >= {pelando_min_temp}°)...")
            p_cands = pelando_quentes.coletar_candidatos_pelando(
                existing_keys=existing,
                familias_recentes=_familias_recentes(),
                min_temp=pelando_min_temp,
            )
            print(f"  -> {len(p_cands)} candidato(s) do Pelando em lojas afiliadas.")
            for cand in p_cands[:20]:
                if len(pelando_picked) >= n_pelando:
                    break
                fam = fila_ml.familia(cand["title"])
                if fam and fam in familias_bombando:
                    continue
                prod = _verify_pelando_candidate(ctx, cand, dry_run=dry_run)
                if not prod:
                    continue
                pkey = _product_existing_key(prod)
                tkey = _title_key(prod["title"])
                if (pkey and pkey in existing) or (tkey and f"t:{tkey}" in existing):
                    continue
                if pkey:
                    existing.add(pkey)
                if tkey:
                    existing.add(f"t:{tkey}")
                if fam:
                    familias_bombando.add(fam)
                pelando_picked.append(prod)
                print(
                    f"  + [Pelando->{prod['source']}] {cand['temperature']}° | "
                    f"{prod['title'][:55]} | R$ {prod['price']:.2f} (-{prod['discount_percent']}%)"
                )

        # 0b. HardMOB Promoções (fórum de ofertas quentes, validadas na loja com o nosso link)
        hardmob_picked: list[dict] = []
        if n_hardmob > 0:
            print(f"Buscando até {n_hardmob} oferta(s) no HardMOB Promoções...")
            h_cands = pelando_quentes.coletar_candidatos_hardmob(
                existing_keys=existing,
                familias_recentes=_familias_recentes(),
            )
            print(f"  -> {len(h_cands)} candidato(s) do HardMOB em lojas afiliadas.")
            for cand in h_cands[:15]:
                if len(hardmob_picked) >= n_hardmob:
                    break
                fam = fila_ml.familia(cand["title"])
                if fam and fam in familias_bombando:
                    continue
                prod = _verify_pelando_candidate(ctx, cand, dry_run=dry_run)
                if not prod:
                    continue
                pkey = _product_existing_key(prod)
                tkey = _title_key(prod["title"])
                if (pkey and pkey in existing) or (tkey and f"t:{tkey}" in existing):
                    continue
                if pkey:
                    existing.add(pkey)
                if tkey:
                    existing.add(f"t:{tkey}")
                if fam:
                    familias_bombando.add(fam)
                hardmob_picked.append(prod)
                print(
                    f"  + [HardMOB->{prod['source']}] {prod['title'][:55]} | "
                    f"R$ {prod['price']:.2f} (-{prod['discount_percent']}%)"
                )
        # 0c. Amazon Em Alta (Movers & Shakers: picos reais de vendas nas últimas 24h)
        amazon_picked: list[dict] = []
        if n_amazon_em_alta > 0:
            print(f"Buscando até {n_amazon_em_alta} oferta(s) na Amazon Em Alta (Movers & Shakers)...")
            a_cands = _collect_amazon_em_alta_candidates(ctx, existing)
            print(f"  -> {len(a_cands)} candidato(s) na Amazon Em Alta.")
            for cand in a_cands[:12]:
                if len(amazon_picked) >= n_amazon_em_alta:
                    break
                fam = fila_ml.familia(cand["title"])
                if fam and fam in familias_bombando:
                    continue
                prod = _verify_amazon_product(ctx, cand["url"], dry_run=dry_run, procura=True)
                if not prod:
                    continue
                asin = _amazon_asin(prod["url"])
                tkey = _title_key(prod["title"])
                if (asin and f"amazon:{asin}" in existing) or (tkey and f"t:{tkey}" in existing):
                    continue
                if asin:
                    existing.add(f"amazon:{asin}")
                if tkey:
                    existing.add(f"t:{tkey}")
                if fam:
                    familias_bombando.add(fam)
                amazon_picked.append(prod)
                print(
                    f"  + [Amazon Em Alta] {prod['title'][:58]} | "
                    f"R$ {prod['price']:.2f} (-{prod['discount_percent']}%)"
                )

        # 1. Netshoes (via Rakuten Advertising MID 43984)
        netshoes_picked: list[dict] = []
        if n_netshoes > 0:
            print(f"Buscando até {n_netshoes} oferta(s) da Netshoes (>= {MIN_DISCOUNT_PCT}% OFF)...")
            n_cands = _collect_netshoes_candidates(ctx, existing)
            print(f"  -> {len(n_cands)} candidato(s) nas ofertas da Netshoes.")
            for cand in n_cands[:15]:
                if len(netshoes_picked) >= n_netshoes:
                    break
                prod = _verify_netshoes_product(ctx, cand["url"], dry_run=dry_run)
                if not prod:
                    continue
                ncode = _netshoes_code(prod["url"])
                tkey = _title_key(prod["title"])
                if (ncode and f"netshoes:{ncode}" in existing) or (tkey and f"t:{tkey}" in existing):
                    continue
                if ncode:
                    existing.add(f"netshoes:{ncode}")
                if tkey:
                    existing.add(f"t:{tkey}")
                netshoes_picked.append(prod)
                print(f"  + [Netshoes] {prod['title'][:60]} | R$ {prod['price']:.2f} (-{prod['discount_percent']}%)")

        # 2. Magalu (vendido e entregue pelo próprio Magazine Luiza)
        magalu_picked: list[dict] = []
        if n_magalu > 0:
            print(f"Buscando até {n_magalu} oferta(s) do Magazine Luiza (vendido por Magalu, >= {MIN_DISCOUNT_PCT}% OFF)...")
            m_cands = _collect_magalu_candidates(ctx, existing)
            print(f"  -> {len(m_cands)} candidato(s) na vitrine do Magalu.")
            for cand in m_cands[:15]:
                if len(magalu_picked) >= n_magalu:
                    break
                prod = _verify_magalu_product(ctx, cand["url"], dry_run=dry_run)
                if not prod:
                    continue
                code = _magalu_code(prod["url"])
                tkey = _title_key(prod["title"])
                if (code and f"magalu:{code}" in existing) or (tkey and f"t:{tkey}" in existing):
                    continue
                if code:
                    existing.add(f"magalu:{code}")
                if tkey:
                    existing.add(f"t:{tkey}")
                magalu_picked.append(prod)
                print(f"  + [Magalu] {prod['title'][:60]} | R$ {prod['price']:.2f} (-{prod['discount_percent']}%)")

        # 3. Shopee Brasil (Affiliate Open API)
        shopee_picked: list[dict] = []
        if n_shopee > 0:
            print(f"Buscando até {n_shopee} oferta(s) da Shopee pela API oficial...")
            familias_shopee = {
                fila_ml.familia(p["title"])
                for p in pelando_picked + hardmob_picked + netshoes_picked + magalu_picked
            }
            try:
                s_cands = _collect_shopee_candidates(existing, familias_shopee)
            except shopee_api.ShopeeApiError as exc:
                print(f"[Shopee] Sem ofertas nesta rodada: {exc}")
                s_cands = []
            print(f"  -> {len(s_cands)} candidato(s) na API da Shopee.")
            for prod in s_cands:
                if len(shopee_picked) >= n_shopee:
                    break
                fam = fila_ml.familia(prod["title"])
                tkey = _title_key(prod["title"])
                if fam in familias_shopee or f"t:{tkey}" in existing:
                    continue
                familias_shopee.add(fam)
                existing.update({f"shopee:{_shopee_code(prod['url'])}", f"t:{tkey}"})
                shopee_picked.append(prod)
                print(f"  + [Shopee] {prod['title'][:60]} | R$ {prod['price']:.2f} (-{prod['discount_percent']}%)")

        # 4. Mercado Livre (só raspa listagens do ML quando --ml > 0; se Magalu não atingiu a meta, completa com ML)
        ml_target = (n_ml + max(0, n_magalu - len(magalu_picked))) if n_ml > 0 else 0
        ml_picked: list[dict] = []
        ml_cands: list[dict] = []
        if ml_target > 0:
            print(f"Buscando até {ml_target} oferta(s) do Mercado Livre (>= {MIN_DISCOUNT_PCT}% OFF)...")
            ml_cands = _collect_ml_candidates(ctx, existing)
            print(f"  -> {len(ml_cands)} candidato(s) nas ofertas do ML.")
            familias_da_rodada: set[str] = set()
            for cand in ml_cands[:30]:
                if len(ml_picked) >= ml_target:
                    break
                if fila_ml.familia(cand["title"]) in familias_da_rodada:
                    continue
                prod = _verify_ml_product(ctx, cand["url"], cand.get("posicao", 0), cand.get("vendidos", 0))
                if not prod:
                    continue
                familias_da_rodada.add(fila_ml.familia(cand["title"]))
                mid = fila_ml.mlb_id(prod["url"])
                tkey = _title_key(prod["title"])
                if (mid and f"ml:{mid}" in existing) or (tkey and f"t:{tkey}" in existing):
                    continue
                if mid:
                    existing.add(f"ml:{mid}")
                if tkey:
                    existing.add(f"t:{tkey}")
                ml_picked.append(prod)
                print(f"  + [ML] {prod['title'][:60]} | R$ {prod['price']:.2f} (-{prod['discount_percent']}%)")

        added = pelando_picked + hardmob_picked + amazon_picked + shopee_picked + netshoes_picked + ml_picked + magalu_picked

        # Garante pelo menos 1 produto atrativo/âncora por rodada (evita rodada só com itens muito nichados)
        if added and not any(fila_ml.is_atrativo(str(d.get("title") or "")) for d in added):
            if n_ml <= 0:
                print("[Atrativo] --ml 0 ativo; pulando busca âncora nas listagens do ML.")
            elif ml_target > 0 and not ml_cands:
                print("[Atrativo] ML sem candidatos nesta rodada (possível CAPTCHA); pulando busca âncora extra.")
            else:
                print("[Atrativo] Rodada sem item âncora; buscando 1 oferta atrativa no Mercado Livre...")
                cands_ancora = [
                    c for c in (ml_cands or _collect_ml_candidates(ctx, existing))
                    if fila_ml.is_atrativo(str(c.get("title") or ""))
                ]
                for cand in cands_ancora[:12]:
                    prod = _verify_ml_product(ctx, cand["url"], cand.get("posicao", 0), cand.get("vendidos", 0))
                    if not prod:
                        continue
                    mid = fila_ml.mlb_id(prod["url"])
                    tkey = _title_key(prod["title"])
                    if (mid and f"ml:{mid}" in existing) or (tkey and f"t:{tkey}" in existing):
                        continue
                    if mid:
                        existing.add(f"ml:{mid}")
                    if tkey:
                        existing.add(f"t:{tkey}")
                    added.append(prod)
                    print(f"  + [ML Âncora] {prod['title'][:60]} | R$ {prod['price']:.2f} (-{prod['discount_percent']}%)")
                    break
        try:
            db: DealDatabase | None = DealDatabase(Settings.from_env().db_path)
        except Exception:
            db = None
        fila_hist = _build_fila_price_history(fila)
        added = [d for d in added if _validar_historico_preco(d, db, fila_hist)]

        # 5. Complementação automática para atingir o mínimo de itens por rodada (e nunca zerar)
        target_min = max(1, min_itens) if usa_navegador else min_itens
        if target_min > 0 and len(added) < target_min:
            print(f"[Mínimo] Rodada com {len(added)}/{target_min} itens; buscando complementação nas fontes disponíveis...")
            familias_usadas = {fila_ml.familia(str(d.get("title") or "")) for d in added} - {""}

            def _try_add(prod: dict | None, tag: str) -> bool:
                if not prod:
                    return False
                pkey = _product_existing_key(prod)
                tkey = _title_key(prod["title"])
                if (pkey and pkey in existing) or (tkey and f"t:{tkey}" in existing):
                    return False
                if not _validar_historico_preco(prod, db, fila_hist):
                    return False
                fam = fila_ml.familia(prod["title"])
                if fam and fam in familias_usadas:
                    return False
                if pkey:
                    existing.add(pkey)
                if tkey:
                    existing.add(f"t:{tkey}")
                if fam:
                    familias_usadas.add(fam)
                added.append(prod)
                print(
                    f"  + [Complemento {tag}] {prod['title'][:58]} | "
                    f"R$ {prod['price']:.2f} (-{prod['discount_percent']}%)"
                )
                return True

            # Prioriza sobras na ordem: ML -> Magalu -> Shopee -> Netshoes -> Pelando -> Amazon Em Alta -> HardMOB
            for cand in ml_cands[:45]:
                if len(added) >= target_min:
                    break
                if fila_ml.familia(cand["title"]) in familias_usadas:
                    continue
                _try_add(_verify_ml_product(ctx, cand["url"], cand.get("posicao", 0), cand.get("vendidos", 0)), "ML")

            for cand in m_cands[:25]:
                if len(added) >= target_min:
                    break
                if fila_ml.familia(cand["title"]) in familias_usadas:
                    continue
                _try_add(_verify_magalu_product(ctx, cand["url"], dry_run=dry_run), "Magalu")

            for prod in s_cands:
                if len(added) >= target_min:
                    break
                if fila_ml.familia(prod["title"]) in familias_usadas:
                    continue
                _try_add(prod, "Shopee")

            for cand in n_cands[:25]:
                if len(added) >= target_min:
                    break
                if fila_ml.familia(cand["title"]) in familias_usadas:
                    continue
                _try_add(_verify_netshoes_product(ctx, cand["url"], dry_run=dry_run), "Netshoes")

            for cand in p_cands[:35]:
                if len(added) >= target_min:
                    break
                if fila_ml.familia(cand["title"]) in familias_usadas:
                    continue
                _try_add(_verify_pelando_candidate(ctx, cand, dry_run=dry_run), "Pelando")

            for cand in a_cands[:20]:
                if len(added) >= target_min:
                    break
                if fila_ml.familia(cand["title"]) in familias_usadas:
                    continue
                _try_add(_verify_amazon_product(ctx, cand["url"], dry_run=dry_run, procura=True), "Amazon Em Alta")

            for cand in h_cands[:25]:
                if len(added) >= target_min:
                    break
                if fila_ml.familia(cand["title"]) in familias_usadas:
                    continue
                _try_add(_verify_pelando_candidate(ctx, cand, dry_run=dry_run), "HardMOB")

            # Rede de segurança anti-zero (mesmo sem ML):
            # Camada 1: Amazon Mais Vendidos (2 departamentos em rodízio)
            if len(added) < target_min and ctx is not None:
                bs_urls = _selecionar_urls_ml_rodada(AMAZON_BESTSELLERS_URLS, max_pages=2)
                print(f"[Resgate 1/3] Buscando em Amazon Mais Vendidos ({len(bs_urls)} departamentos)...")
                bs_cands = _collect_amazon_em_alta_candidates(ctx, existing, urls=bs_urls, label="Amazon Mais Vendidos")
                print(f"  -> {len(bs_cands)} candidato(s) na Amazon Mais Vendidos.")
                for cand in bs_cands[:20]:
                    if len(added) >= target_min:
                        break
                    if fila_ml.familia(cand["title"]) in familias_usadas:
                        continue
                    _try_add(_verify_amazon_product(ctx, cand["url"], dry_run=dry_run, procura=True), "Amazon Mais Vendidos")

            # Camada 2: Pelando morno (temp >= 30°) para horários de manhã cedo
            if len(added) < target_min and ctx is not None and pelando_min_temp > 30:
                print("[Resgate 2/3] Buscando ofertas recentes no Pelando (temp >= 30°)...")
                p_morno = pelando_quentes.coletar_candidatos_pelando(
                    existing_keys=existing,
                    familias_recentes=_familias_recentes() | familias_usadas,
                    min_temp=30,
                )
                print(f"  -> {len(p_morno)} candidato(s) no Pelando 30°+.")
                for cand in p_morno[:20]:
                    if len(added) >= target_min:
                        break
                    if fila_ml.familia(cand["title"]) in familias_usadas:
                        continue
                    _try_add(_verify_pelando_candidate(ctx, cand, dry_run=dry_run), "Pelando 30°+")

            # Camada 3: Reserva Magalu 1P / Netshoes aceitando desconto real >= 15%
            if len(added) < target_min and ctx is not None:
                print("[Resgate 3/3] Conferindo reserva Magalu 1P e Netshoes (>= 15% OFF)...")
                for cand in m_cands[:25]:
                    if len(added) >= target_min:
                        break
                    if fila_ml.familia(cand["title"]) in familias_usadas:
                        continue
                    _try_add(_verify_magalu_product(ctx, cand["url"], dry_run=dry_run, procura=True), "Magalu Reserva")
                for cand in n_cands[:25]:
                    if len(added) >= target_min:
                        break
                    if fila_ml.familia(cand["title"]) in familias_usadas:
                        continue
                    _try_add(_verify_netshoes_product(ctx, cand["url"], dry_run=dry_run, procura=True), "Netshoes Reserva")

        added.sort(
            key=lambda d: (
                fila_ml.pontuar(
                    str(d.get("title") or ""),
                    float(d.get("price") or 0),
                    int(d.get("discount_percent") or 0),
                    vendidos=int(d.get("vendidos") or 0),
                )
                + (40 if fila_ml.is_atrativo(str(d.get("title") or "")) else 0)
                + (50 if d.get("price_badge") else 0)
            ),
            reverse=True,
        )

    if not added:
        print("Nenhuma oferta nova qualificada encontrada nesta rodada.")
        return 0

    if dry_run:
        print(f"\n[DRY-RUN] {len(added)} oferta(s) encontrada(s) (não gravado em ofertas_fila.json):")
        print(json.dumps(added, ensure_ascii=False, indent=2))
        return 0

    # Re-lê a fila na hora de gravar para nunca sobrescrever adições concorrentes
    fila_atual = json.loads(FILA_PATH.read_text(encoding="utf-8-sig")) if FILA_PATH.exists() else []
    fila_atual.extend(added)
    FILA_PATH.write_text(json.dumps(fila_atual, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"\nGravadas +{len(added)} oferta(s) no FINAL de data/ofertas_fila.json (total: {len(fila_atual)}).")

    if push:
        _git_push_fila(added)
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--ml", type=int, default=1, help="Quantidade de ofertas do Mercado Livre (padrão: 1)")
    p.add_argument("--magalu", type=int, default=1, help="Quantidade de ofertas do Magalu (padrão: 1)")
    p.add_argument("--netshoes", type=int, default=1, help="Quantidade de ofertas da Netshoes (padrão: 1)")
    p.add_argument("--shopee", type=int, default=2, help="Quantidade de ofertas da Shopee (padrão: 2)")
    p.add_argument("--pelando", type=int, default=0, help="Quantidade de ofertas bombando do Pelando (padrão: 0)")
    p.add_argument("--pelando-min-temp", type=int, default=80, help="Temperatura mínima no Pelando (padrão: 80)")
    p.add_argument("--hardmob", type=int, default=0, help="Quantidade de ofertas do HardMOB Promoções (padrão: 0)")
    p.add_argument("--amazon-em-alta", type=int, default=0, help="Quantidade de ofertas da Amazon Em Alta / Movers & Shakers (padrão: 0)")
    p.add_argument("--min-itens", type=int, default=0, help="Mínimo de ofertas por rodada; completa com sobras das lojas disponíveis (padrão: 0)")
    p.add_argument("--dry-run", action="store_true", help="Apenas mostra o que encontraria, sem gravar")
    p.add_argument("--headless", action="store_true", help="Roda navegador sem janela visível")
    p.add_argument("--push", action="store_true", help="Faz commit e push de ofertas_fila.json e imagens ao final")
    p.add_argument("--retry-empty", type=int, default=0, help="Tentativas extras se a rodada terminar com 0 ofertas (padrão: 0)")
    p.add_argument("--retry-wait", type=int, default=240, help="Espera em segundos antes de tentar novamente (padrão: 240)")
    args = p.parse_args(argv)
    total_added = 0
    target_min = max(1, args.min_itens)
    for attempt in range(max(0, args.retry_empty) + 1):
        before_count = len(json.loads(FILA_PATH.read_text(encoding="utf-8-sig"))) if FILA_PATH.exists() else 0
        remaining_min = max(0, args.min_itens - total_added) if args.min_itens > 0 else 0
        rc = run(
            args.ml,
            args.magalu,
            args.netshoes,
            args.dry_run,
            args.headless,
            args.push,
            n_shopee=args.shopee,
            n_pelando=args.pelando,
            pelando_min_temp=args.pelando_min_temp,
            n_hardmob=args.hardmob,
            n_amazon_em_alta=args.amazon_em_alta,
            min_itens=remaining_min,
        )
        after_count = len(json.loads(FILA_PATH.read_text(encoding="utf-8-sig"))) if FILA_PATH.exists() else 0
        total_added += max(0, after_count - before_count)
        if args.dry_run or total_added >= target_min or attempt >= max(0, args.retry_empty):
            return rc
        wait_s = max(30, args.retry_wait)
        print(
            f"\n[Retry {attempt + 1}/{args.retry_empty}] Rodada com {total_added}/{target_min} oferta(s); "
            f"aguardando {wait_s}s para tentar completar..."
        )
        time.sleep(wait_s)
    return 0


if __name__ == "__main__":
    sys.exit(main())
