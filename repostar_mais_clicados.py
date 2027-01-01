"""Reposta os produtos mais clicados da semana (ranking do painel) no WhatsApp e Telegram.

Regras:
- Lê o ranking público GET /mais-clicados do painel (últimos 7 dias, sem cliques suspeitos).
- NÃO duplica produtos em data/ofertas_fila.json: reutiliza o mesmo nº da vitrine.
- Confere o preço atual na loja na hora antes de postar (pula se esgotou, subiu > 5% ou deu CAPTCHA).
- Respeita descanso configurável por produto (padrão: 72 horas) em data/repost_mais_clicados_log.json.

Exemplos:
    python repostar_mais_clicados.py --max 4 --dry-run
    python repostar_mais_clicados.py --max 4 --destinos canal,grupo --telegram --auto
"""
from __future__ import annotations

import argparse
import json
import random
import re
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import requests

from affiliate import AffiliateConverter, resolve_deal_coupon
from auto_conferir_precos import read_current_price
from browser_local import open_browser_context
from config import BASE_DIR, DEFAULT_CLICK_TRACKER_URL, Settings
from copywriter import Copywriter
from scraper import Deal
import shopee_api
from telegram_client import TelegramClient
import whatsapp_channel as wa

BRT = timezone(timedelta(hours=-3))
REPOST_LOG_PATH = BASE_DIR / "data" / "repost_mais_clicados_log.json"
MAX_PRICE_INCREASE_RATIO = 1.05  # tolerância máxima de +5% sobre o preço da fila


def fetch_top_clicked_nums(tracker_url: str = "", timeout: int = 15) -> list[int]:
    """Consulta GET /mais-clicados no painel e retorna a lista ordenada de nº mais clicados."""
    base = "".join((tracker_url or DEFAULT_CLICK_TRACKER_URL).split()).rstrip("/")
    if not base:
        return []
    url = base if base.endswith("/mais-clicados") else f"{base}/mais-clicados"
    resp = requests.get(url, headers={"User-Agent": "AchadinhosRepost/1.0"}, timeout=timeout)
    resp.raise_for_status()
    data = resp.json()
    raw_nums = data.get("nums", []) if isinstance(data, dict) else []
    out: list[int] = []
    seen: set[int] = set()
    for n in raw_nums:
        try:
            num = int(n)
        except (TypeError, ValueError):
            continue
        if num > 0 and num not in seen:
            seen.add(num)
            out.append(num)
    return out


def load_repost_log(path: Path = REPOST_LOG_PATH) -> dict[str, str]:
    """Carrega mapa {'<num>': '<iso_timestamp>'} dos últimos reposts."""
    if not path.exists():
        return {}
    try:
        raw = json.loads(path.read_text(encoding="utf-8-sig"))
        if isinstance(raw, dict):
            posted = raw.get("posted", raw)
            if isinstance(posted, dict):
                return {str(k): str(v) for k, v in posted.items()}
    except (OSError, json.JSONDecodeError):
        pass
    return {}


def save_repost_log(posted: dict[str, str], path: Path = REPOST_LOG_PATH) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "updated_at": datetime.now(BRT).isoformat(timespec="seconds"),
        "posted": posted,
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _parse_dt(ts: str) -> datetime | None:
    if not ts:
        return None
    try:
        dt = datetime.fromisoformat(ts.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=BRT)
        return dt
    except ValueError:
        return None


def select_repost_candidates(
    top_nums: list[int],
    queue_items: list[dict[str, Any]],
    repost_log: dict[str, str],
    cooldown_hours: int = 72,
    now: datetime | None = None,
) -> list[tuple[int, dict[str, Any]]]:
    """Filtra os nº mais clicados elegíveis para repost preservando a ordem do painel."""
    ref_now = now or datetime.now(BRT)
    cutoff = ref_now - timedelta(hours=max(0, cooldown_hours))
    selected: list[tuple[int, dict[str, Any]]] = []
    total = len(queue_items)
    for num in top_nums:
        if not (1 <= num <= total):
            continue
        last_ts = _parse_dt(repost_log.get(str(num), ""))
        if cooldown_hours > 0 and last_ts is not None and last_ts > cutoff:
            continue
        item = queue_items[num - 1]
        if not str(item.get("url") or "").strip():
            continue
        if float(item.get("price") or 0) <= 0:
            continue
        selected.append((num, dict(item)))
    return selected


def evaluate_live_price(
    recorded_price: float,
    live_result: dict[str, Any],
    max_ratio: float = MAX_PRICE_INCREASE_RATIO,
) -> tuple[bool, float, str]:
    """Avalia se o produto continua com preço válido para repost."""
    if live_result.get("esgotado"):
        return False, 0.0, "esgotado"
    err = str(live_result.get("erro") or "").strip()
    if err:
        return False, 0.0, err
    preco_atual = live_result.get("preco")
    if preco_atual is None or float(preco_atual) <= 0:
        return False, 0.0, "preço atual não encontrado"
    preco_f = round(float(preco_atual), 2)
    if recorded_price > 0 and preco_f > recorded_price * max_ratio:
        pct = round((preco_f / recorded_price - 1.0) * 100)
        return False, preco_f, f"subiu +{pct}% (era R$ {recorded_price:.2f}, agora R$ {preco_f:.2f})"
    return True, preco_f, "ok"


def _check_shopee_price(url: str) -> dict[str, Any]:
    m = re.search(r"/product/(\d+)/(\d+)", url or "") or re.search(r"-i\.(\d+)\.(\d+)", url or "")
    if not m:
        return {"preco": None, "esgotado": False, "erro": "URL da Shopee sem shopId/itemId"}
    try:
        prod = shopee_api.conferir_produto(int(m.group(1)), int(m.group(2)), procura=True)
        if not prod:
            return {"preco": None, "esgotado": True, "erro": ""}
        return {"preco": float(prod["price"]), "esgotado": False, "erro": ""}
    except shopee_api.ShopeeApiError as exc:
        return {"preco": None, "esgotado": False, "erro": f"API Shopee: {exc}"}


def verify_candidates_prices(
    candidates: list[tuple[int, dict[str, Any]]],
    max_items: int,
    headless: bool = False,
    skip_price_check: bool = False,
) -> list[tuple[int, dict[str, Any]]]:
    """Confere o preço atual na loja até completar max_items aprovados."""
    if skip_price_check:
        return candidates[:max_items]

    approved: list[tuple[int, dict[str, Any]]] = []
    precisa_navegador = any(
        "shopee.com" not in str(it.get("url") or "").lower()
        for _, it in candidates
    )

    def _apply_check(num: int, item: dict[str, Any], live: dict[str, Any]) -> bool:
        recorded = float(item.get("price") or 0)
        ok, preco_atual, motivo = evaluate_live_price(recorded, live)
        title = str(item.get("title") or "")[:55]
        if not ok:
            print(f"  - [Pulado nº {num}] {title} -> {motivo}")
            return False
        updated = dict(item)
        if preco_atual > 0:
            updated["price"] = preco_atual
            orig = float(updated.get("original_price") or 0)
            if orig > preco_atual:
                updated["discount_percent"] = round((1.0 - preco_atual / orig) * 100)
        approved.append((num, updated))
        print(f"  + [OK nº {num}] {title} | R$ {updated['price']:.2f} (-{updated.get('discount_percent', 0)}%)")
        return True

    if not precisa_navegador:
        for num, item in candidates:
            if len(approved) >= max_items:
                break
            _apply_check(num, item, _check_shopee_price(str(item.get("url") or "")))
        return approved

    with open_browser_context(headless=headless) as ctx:
        page = ctx.new_page()
        try:
            for num, item in candidates:
                if len(approved) >= max_items:
                    break
                url = str(item.get("url") or "")
                if "shopee.com" in url.lower():
                    live = _check_shopee_price(url)
                else:
                    live = read_current_price(page, url)
                    time.sleep(2.0)
                _apply_check(num, item, live)
        finally:
            try:
                page.close()
            except Exception:
                pass
    return approved


def _build_deal(settings: Settings, num: int, item: dict[str, Any], channel: str) -> Deal:
    conv = AffiliateConverter(settings)
    url = str(item.get("url") or "").strip()
    res = conv.convert(url, channel=channel)
    source = str(item.get("source") or res.store)
    price = float(item.get("price") or 0)
    coupon, coupon_note = resolve_deal_coupon(
        source=source,
        url=url,
        price=price,
        settings=settings,
        explicit_coupon=str(item.get("coupon") or item.get("cupom") or ""),
        explicit_note=str(item.get("coupon_note") or item.get("cupom_obs") or ""),
    )
    return Deal(
        deal_id=f"queue_{num}",
        source=source,
        title=str(item.get("title") or "").strip(),
        price=price,
        original_price=float(item.get("original_price") or 0),
        discount_percent=int(item.get("discount_percent") or 0),
        url=url,
        affiliate_url=res.affiliate_url,
        monetized=res.monetized,
        coupon=coupon,
        coupon_note=coupon_note,
        image_url=str(item.get("image_url") or item.get("image") or "").strip(),
        price_badge=str(item.get("price_badge") or "").strip(),
    )


def build_repost_whatsapp_text(settings: Settings, num: int, item: dict[str, Any]) -> str:
    cw = Copywriter(settings)
    deal = _build_deal(settings, num, item, channel="whatsapp")
    base = cw.build_whatsapp_post(deal)
    base = base.replace(f"({deal.source})*", f"({deal.source} · nº {num})*")
    return f"🔥 *UM DOS MAIS CLICADOS DA SEMANA — AINDA EM OFERTA!*\n\n{base}"


def build_repost_telegram_text(settings: Settings, num: int, item: dict[str, Any]) -> tuple[str, str]:
    cw = Copywriter(settings)
    deal = _build_deal(settings, num, item, channel="telegram")
    base = cw.build_telegram_post(deal)
    header = "🔥 <b>UM DOS MAIS CLICADOS DA SEMANA — AINDA EM OFERTA!</b>\n\n"
    return header + base, deal.affiliate_url or deal.url


def publish_whatsapp_reposts(
    settings: Settings,
    items: list[tuple[int, dict[str, Any]]],
    targets: list[str],
    auto_mode: bool = False,
) -> set[int]:
    """Envia os reposts no WhatsApp (Canal/Grupo) e retorna o conjunto de nº enviados."""
    if not items or not targets:
        return set()

    resolved_channel = (settings.whatsapp_channel_name or wa.DEFAULT_CHANNEL_NAME).strip()
    resolved_group = (settings.whatsapp_group_name or wa.DEFAULT_GROUP_NAME).strip()
    posts = [(num, str(it.get("title") or ""), build_repost_whatsapp_text(settings, num, it), str(it.get("image_url") or it.get("image") or "")) for num, it in items]

    sent_nums: set[int] = set()
    with wa._acquire_lock() as acquired:
        if not acquired:
            print("[AVISO] Publicador do WhatsApp já está em execução. Pulando envio no WhatsApp.")
            return set()

        from playwright.sync_api import sync_playwright

        wa.DEFAULT_PROFILE_DIR.mkdir(parents=True, exist_ok=True)
        with sync_playwright() as p:
            context = p.chromium.launch_persistent_context(
                user_data_dir=str(wa.DEFAULT_PROFILE_DIR),
                channel="chrome",
                headless=False,
                viewport={"width": 1280, "height": 860},
                locale="pt-BR",
                timezone_id="America/Sao_Paulo",
                ignore_default_args=["--enable-automation"],
                args=[
                    "--disable-blink-features=AutomationControlled",
                    "--no-first-run",
                    "--no-default-browser-check",
                ],
            )
            try:
                page = context.pages[0] if context.pages else context.new_page()
                page.goto("https://web.whatsapp.com/", wait_until="domcontentloaded", timeout=60000)
                page.wait_for_selector(
                    '#pane-side, button[aria-label="Canais"], button[aria-label="Channels"], span[data-icon="newsletter-outline"]',
                    timeout=90000 if auto_mode else 180000,
                )
                time.sleep(2.5)
                tmp_img_dir = Path(tempfile.gettempdir()) / "achadinhos_wa_repost_imgs"

                for t in targets:
                    label = f"Canal '{resolved_channel}'" if t == "channel" else f"Grupo '{resolved_group}'"
                    opened = (
                        wa._open_channel_in_page(page, resolved_channel)
                        if t == "channel"
                        else wa._open_group_in_page(page, resolved_group)
                    )
                    if not (opened and wa._composer_visible(page, timeout_ms=5000)):
                        print(f"[ERRO] Não consegui abrir {label} no WhatsApp Web. Pulando.")
                        continue

                    for num, title, text, img_url in posts:
                        print(f"[WhatsApp Repost:{t}] Enviando nº {num}: {title[:55]}...")
                        delivered: bool | None = None
                        try:
                            if img_url:
                                img_file = wa._prepare_product_image(img_url, tmp_img_dir / f"repost_{num}.jpg")
                                if img_file:
                                    delivered = wa._send_photo_with_caption(page, img_file, text)
                                    if delivered is None:
                                        wa._close_media_overlay(page)
                            if delivered is None:
                                delivered = wa._send_multiline_message(page, text)
                        except Exception as exc:
                            print(f"[AVISO] Falha ao repostar nº {num} em {label}: {exc}")
                            wa._close_media_overlay(page)
                            delivered = False
                        if delivered:
                            sent_nums.add(num)
                        time.sleep(random.uniform(18.0, 28.0))
                    wa._wait_pending_delivery(page, timeout_s=15.0)
                time.sleep(2.5)
            finally:
                context.close()
    return sent_nums


def publish_telegram_reposts(
    settings: Settings,
    items: list[tuple[int, dict[str, Any]]],
) -> set[int]:
    """Envia os reposts no canal do Telegram se credenciais estiverem configuradas."""
    if not items:
        return set()
    if not (settings.telegram_bot_token and settings.telegram_channel_id):
        print("[Telegram] TELEGRAM_BOT_TOKEN ou TELEGRAM_CHANNEL_ID ausente; pulando Telegram.")
        return set()
    tg = TelegramClient(settings.telegram_bot_token)
    sent_nums: set[int] = set()
    for num, item in items:
        caption, target_url = build_repost_telegram_text(settings, num, item)
        img_url = str(item.get("image_url") or item.get("image") or "").strip()
        try:
            if img_url and img_url.startswith("http"):
                tg.send_photo(
                    chat_id=settings.telegram_channel_id,
                    photo=img_url,
                    caption=caption,
                    button_text="Ver oferta agora",
                    button_url=target_url,
                )
            else:
                tg.send_message(
                    chat_id=settings.telegram_channel_id,
                    text=caption,
                    button_text="Ver oferta agora",
                    button_url=target_url,
                )
            sent_nums.add(num)
            print(f"[Telegram Repost] Enviado nº {num}: {str(item.get('title') or '')[:55]}")
            time.sleep(2.0)
        except Exception as exc:
            print(f"[Telegram Repost] Erro ao enviar nº {num}: {exc}")
    return sent_nums


def run(
    max_items: int = 4,
    cooldown_hours: int = 72,
    targets: list[str] | None = None,
    send_telegram: bool = False,
    dry_run: bool = False,
    headless: bool = False,
    auto_mode: bool = False,
    skip_price_check: bool = False,
) -> int:
    settings = Settings.from_env()
    top_nums = fetch_top_clicked_nums(settings.click_tracker_url)
    if not top_nums:
        print("[Repost] Nenhum produto retornado por /mais-clicados.")
        return 0

    queue_items = wa._load_queue_items(prefer_remote=True)
    repost_log = load_repost_log()
    candidates = select_repost_candidates(
        top_nums=top_nums,
        queue_items=queue_items,
        repost_log=repost_log,
        cooldown_hours=cooldown_hours,
    )
    print(f"[Repost] {len(top_nums)} mais clicados no painel -> {len(candidates)} elegíveis (descanso {cooldown_hours}h).")
    if not candidates:
        return 0

    approved = verify_candidates_prices(
        candidates=candidates,
        max_items=max_items,
        headless=headless,
        skip_price_check=skip_price_check,
    )
    if not approved:
        print("[Repost] Nenhum dos mais clicados passou na conferência de preço atual.")
        return 0

    if dry_run:
        print(f"\n[DRY-RUN] {len(approved)} repost(s) aprovado(s):\n")
        for num, item in approved:
            print(f"=== nº {num} ({item.get('source')}) ===")
            print(build_repost_whatsapp_text(settings, num, item))
            print()
        return 0

    if wa.is_madrugada_brt():
        print("[Madrugada] Repost bloqueado entre 23:00 e 06:30 BRT — aguardando horário comercial.")
        return 0

    sent_nums: set[int] = set()
    active_targets = targets if targets is not None else ["channel", "group"]
    if active_targets:
        sent_nums |= publish_whatsapp_reposts(settings, approved, active_targets, auto_mode=auto_mode)
    if send_telegram:
        sent_nums |= publish_telegram_reposts(settings, approved)

    if sent_nums:
        now_iso = datetime.now(BRT).isoformat(timespec="seconds")
        for num in sent_nums:
            repost_log[str(num)] = now_iso
        save_repost_log(repost_log)
        print(f"[OK] Repost concluído: {len(sent_nums)} produto(s) republicado(s) ({sorted(sent_nums)}).")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--max", type=int, default=4, help="Quantidade de produtos mais clicados por rodada (padrão: 4)")
    p.add_argument("--descanso-horas", type=int, default=72, help="Horas mínimas antes de repostar o mesmo nº (padrão: 72)")
    p.add_argument("--destinos", type=str, default="canal,grupo", help="Destinos WhatsApp: canal,grupo | canal | grupo | nenhum")
    p.add_argument("--telegram", action="store_true", help="Também reposta no canal do Telegram")
    p.add_argument("--dry-run", action="store_true", help="Mostra os posts aprovados sem enviar")
    p.add_argument("--headless", action="store_true", help="Confere preços em navegador sem janela visível")
    p.add_argument("--auto", action="store_true", help="Modo não-interativo para agendamento")
    p.add_argument("--sem-conferir-preco", action="store_true", help="Pula conferência de preço na loja (só para teste rápido)")
    args = p.parse_args(argv)

    raw_dest = (args.destinos or "").strip().lower()
    targets = [] if raw_dest in ("nenhum", "none", "") else wa.parse_targets(raw_dest)
    return run(
        max_items=max(1, args.max),
        cooldown_hours=max(0, args.descanso_horas),
        targets=targets,
        send_telegram=args.telegram,
        dry_run=args.dry_run,
        headless=args.headless,
        auto_mode=args.auto,
        skip_price_check=args.sem_conferir_preco,
    )


if __name__ == "__main__":
    sys.exit(main())
