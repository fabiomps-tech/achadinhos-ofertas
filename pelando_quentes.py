"""Coleta ofertas que estão bombando no Pelando, limpa o link da loja e remove afiliado de terceiros.

O objetivo é descobrir produtos com procura real comprovada (alta temperatura no Pelando),
extrair apenas a URL limpa do produto em uma das lojas onde temos programa de afiliado
(Mercado Livre, Magazine Luiza, Shopee, Netshoes e Amazon), para depois validar o preço
real direto na página da loja e deixar affiliate.py gerar o NOSSO link de afiliado.

Nota sobre Promobit: atualmente protegido por verificação anti-bot (403), então não é acessado.
"""
from __future__ import annotations

import html as html_lib
import json
import re
from typing import Any
from urllib.parse import urlparse

import requests

import fila_ml

PELANDO_FEEDS: tuple[str, ...] = (
    "https://www.pelando.com.br/mais-quentes",
    "https://www.pelando.com.br/comentadas",
    "https://www.pelando.com.br/recentes",
)

LOJAS_SUPORTADAS: frozenset[str] = frozenset({"ml", "magalu", "shopee", "netshoes", "amazon"})

HEADERS = {
    "User-Agent": fila_ml.UA,
    "Accept-Language": "pt-BR,pt;q=0.9",
}

AMAZON_ASIN_RE = re.compile(r"/(?:dp|gp/product|gp/aw/d)/([A-Z0-9]{10})", re.I)

_CUPOM_RE = re.compile(
    r"(?:^\s*cupom\b|\bcupom\s+(?:shopee|mercado\s+livre|magalu|amazon|de\s+desconto)\b"
    r"|\b\d+%\s*off\s+acima\s+de\b|r\$\s*\d+\s*off\s+acima\s+de\b|\bvoucher\b|\bgr[aá]tis\b"
    r"|\b(?:ps5|ps4|playstation|xbox|nintendo\s+switch|steam|m[ií]dia\s+f[ií]sica|whiskey|bourbon)\b)",
    re.I,
)

HARDMOB_FORUM_URL = "https://www.hardmob.com.br/forums/407-Promocoes"
_HARDMOB_LOJA_PREFIX = re.compile(
    r"^\s*\[?\s*(ml|mercado\s+livre|amazon|magalu|magazine\s+luiza|shopee|netshoes)\s*\]?\s*[-:|]",
    re.I,
)


def decode_astro(val: Any) -> Any:
    """Decodifica a serialização de props do Astro: [0, valor/dict] e [1, lista]."""
    if isinstance(val, list) and len(val) == 2 and val[0] in (0, 1):
        tag, inner = val
        if tag == 0:
            if isinstance(inner, dict):
                return {k: decode_astro(v) for k, v in inner.items()}
            return inner
        if tag == 1 and isinstance(inner, list):
            return [decode_astro(x) for x in inner]
    if isinstance(val, dict):
        return {k: decode_astro(v) for k, v in val.items()}
    return val


def extrair_ofertas_html(doc: str) -> list[dict[str, Any]]:
    """Extrai a lista `initialDeals` do HTML SSR do Pelando."""
    for raw_props in re.findall(r'props="([^"]+)"', doc or ""):
        if "initialDeals" not in raw_props:
            continue
        try:
            decoded = decode_astro(json.loads(html_lib.unescape(raw_props)))
        except (ValueError, json.JSONDecodeError):
            continue
        deals = decoded.get("initialDeals")
        if isinstance(deals, list):
            return [d for d in deals if isinstance(d, dict)]
    return []


def identificar_loja(url: str) -> str:
    """Retorna o código interno da loja suportada a partir da URL (ou '' se não afiliada)."""
    host = (urlparse((url or "").strip()).netloc or "").lower().removeprefix("www.")
    if not host:
        return ""
    if "mercadolivre.com" in host or "mercadolibre.com" in host or host == "meli.la":
        return "ml"
    if "magazineluiza.com" in host or "magazinevoce.com" in host:
        return "magalu"
    if "shopee.com.br" in host or host == "s.shopee.com.br" or host == "shope.ee" or host.endswith(".shope.ee"):
        return "shopee"
    if "netshoes.com.br" in host:
        return "netshoes"
    if "amazon.com.br" in host or host in ("a.co", "amzn.to"):
        return "amazon"
    return ""


def amazon_asin(url: str) -> str:
    m = AMAZON_ASIN_RE.search(url or "")
    return m.group(1).upper() if m else ""


def limpar_url_loja(url: str, loja: str = "") -> str:
    """Remove parâmetros/slugs de afiliado de terceiros e devolve URL limpa do produto (ou '' se inválida)."""
    raw = (url or "").strip()
    if not raw.startswith(("http://", "https://")):
        return ""
    loja = loja or identificar_loja(raw)
    if not loja:
        return ""
    parsed = urlparse(raw)
    host = parsed.netloc.lower()
    path = parsed.path or ""

    if loja == "ml":
        if "click1.mercadolivre" in host or "click1.mercadolivre" in raw:
            return ""
        if host.removeprefix("www.") == "meli.la":
            return f"https://meli.la{path}" if path.strip("/") else ""
        return f"https://{host}{path}".rstrip("/")

    if loja == "magalu":
        # Remove slug de loja parceira (ex.: magazinevoce.com.br/pelando/...) para gerar URL limpa do Magalu
        if "magazinevoce.com" in host:
            parts = path.lstrip("/").split("/", 1)
            path = "/" + parts[1] if len(parts) == 2 else ""
        if "/p/" not in path:
            return ""
        return f"https://www.magazineluiza.com.br{path}"

    if loja == "shopee":
        low_path = path.lower()
        if any(bad in low_path for bad in ("/user/voucher", "/voucher-wallet", "/m/", "/cupons")):
            return ""
        m = re.search(r"/product/(\d+)/(\d+)", path)
        if m:
            return f"https://shopee.com.br/product/{m.group(1)}/{m.group(2)}"
        m2 = re.search(r"-i\.(\d+)\.(\d+)", path)
        if m2:
            return f"https://shopee.com.br/product/{m2.group(1)}/{m2.group(2)}"
        if host.removeprefix("www.") in ("s.shopee.com.br", "shope.ee"):
            return f"https://{host}{path}" if path.strip("/") else ""
        return ""

    if loja == "netshoes":
        if "/p/" not in path:
            return ""
        return f"https://www.netshoes.com.br{path}"

    if loja == "amazon":
        asin = amazon_asin(path)
        if asin:
            return f"https://www.amazon.com.br/dp/{asin}"
        if host.removeprefix("www.") in ("a.co", "amzn.to"):
            return f"https://{host}{path}" if path.strip("/") else ""
        return ""

    return ""


def parece_cupom_ou_invalido(title: str, url: str) -> bool:
    if not title or not url:
        return True
    if _CUPOM_RE.search(title):
        return True
    return False


def _chave_produto_pelando(loja: str, clean_url: str) -> str:
    if loja == "ml":
        mid = fila_ml.mlb_id(clean_url)
        return f"ml:{mid}" if mid else ""
    if loja == "magalu":
        m = re.search(r"/p/(\d+)", clean_url)
        return f"magalu:{m.group(1)}" if m else ""
    if loja == "shopee":
        m = re.search(r"/product/(\d+)/(\d+)", clean_url)
        return f"shopee:{m.group(1)}_{m.group(2)}" if m else ""
    if loja == "netshoes":
        m = re.search(r"-([A-Z0-9]{3}-\d{4}-\d{3})(?:[/?#]|$)", clean_url, re.I)
        return f"netshoes:{m.group(1).upper()}" if m else ""
    if loja == "amazon":
        asin = amazon_asin(clean_url)
        return f"amazon:{asin}" if asin else ""
    return ""


def _title_key(title: str) -> str:
    words = fila_ml.norm(title).split()
    return " ".join(words[:5])


def filtrar_e_ordenar(
    raw_deals: list[dict[str, Any]],
    existing_keys: set[str],
    familias_recentes: set[str] | None = None,
    min_temp: int = 80,
    lojas: set[str] | frozenset[str] = LOJAS_SUPORTADAS,
) -> list[dict[str, Any]]:
    """Filtra ofertas brutas do Pelando para lojas afiliadas, limpa URLs e ordena por temperatura."""
    familias_rec = familias_recentes or set()
    candidates: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    seen_urls: set[str] = set()

    for d in raw_deals:
        did = str(d.get("id") or "")
        if did and did in seen_ids:
            continue
        if did:
            seen_ids.add(did)

        if str(d.get("status") or "").lower() != "active":
            continue

        temp = d.get("temperature")
        if not isinstance(temp, (int, float)) or temp < min_temp:
            continue

        price = d.get("price")
        if not isinstance(price, (int, float)) or not (fila_ml.MIN_PRICE <= float(price) <= fila_ml.MAX_PRICE):
            continue

        title = re.sub(r"\s+", " ", str(d.get("title") or "")).strip()
        source_url = str(d.get("sourceUrl") or "").strip()
        loja = identificar_loja(source_url)
        if not loja or loja not in lojas:
            continue

        clean_url = limpar_url_loja(source_url, loja)
        if not clean_url or clean_url in seen_urls:
            continue

        if parece_cupom_ou_invalido(title, clean_url):
            continue

        # Procura=True porque já está bombando no Pelando; BLOQUEADOS continua barrado.
        if fila_ml.nao_serve(title, procura=True):
            continue

        pkey = _chave_produto_pelando(loja, clean_url)
        tkey = _title_key(title)
        if (pkey and pkey in existing_keys) or (tkey and f"t:{tkey}" in existing_keys):
            continue

        seen_urls.add(clean_url)
        score = min(int(temp), 2000)
        if fila_ml.is_temporada_verao() and fila_ml.is_verao(title):
            score += 120
        if fila_ml.familia(title) in familias_rec:
            score -= 500

        candidates.append(
            {
                "title": title,
                "url": clean_url,
                "loja": loja,
                "temperature": int(temp),
                "price_pelando": round(float(price), 2),
                "score": score,
                "pelando_slug": str(d.get("slug") or ""),
                "origem": "Pelando",
            }
        )

    candidates.sort(key=lambda c: (c["score"], c["temperature"]), reverse=True)
    return candidates


def extrair_topicos_hardmob(doc: str) -> list[dict[str, str]]:
    """Extrai tópicos recentes (não fixados) da listagem de Promoções do HardMOB."""
    out: list[dict[str, str]] = []
    items = re.findall(
        r'<li class="threadbit([^"]*)"[^>]*>(.*?)</li>\s*(?=<li class="threadbit|</ol>)',
        doc or "",
        re.S,
    )
    for cls, body in items:
        if "sticky" in cls.lower():
            continue
        a = re.search(r'class="title[^"]*"[^>]*href="([^"]+)"[^>]*>(.*?)</a>', body, re.S)
        if not a:
            continue
        href = html_lib.unescape(a.group(1)).split("?")[0].lstrip("/")
        title = re.sub(r"\s+", " ", html_lib.unescape(re.sub(r"<[^>]+>", "", a.group(2)))).strip()
        if not (href and title):
            continue
        out.append({"title": title, "thread_url": f"https://www.hardmob.com.br/{href}"})
    return out


def extrair_link_loja_hardmob(thread_html: str, lojas: set[str] | frozenset[str] = LOJAS_SUPORTADAS) -> tuple[str, str]:
    """Encontra o primeiro link de loja afiliada no tópico do HardMOB e devolve (loja, url_limpa)."""
    for raw_url in re.findall(r'href="(https?://[^"]+)"', thread_html or ""):
        url = html_lib.unescape(raw_url).strip()
        loja = identificar_loja(url)
        if not loja or loja not in lojas:
            continue
        clean = limpar_url_loja(url, loja)
        if clean:
            return loja, clean
    return "", ""


def _http_get_com_retry(url: str, timeout: int = 20, retries: int = 2) -> requests.Response | None:
    for attempt in range(retries):
        try:
            resp = requests.get(url, headers=HEADERS, timeout=timeout)
            if resp.status_code == 200:
                return resp
            return None
        except Exception as exc:
            if attempt + 1 >= retries:
                print(f"[HardMOB] Aviso ao ler {url}: {exc}")
    return None


def coletar_candidatos_hardmob(
    existing_keys: set[str],
    familias_recentes: set[str] | None = None,
    lojas: set[str] | frozenset[str] = LOJAS_SUPORTADAS,
    max_threads: int = 12,
    forum_url: str = HARDMOB_FORUM_URL,
) -> list[dict[str, Any]]:
    """Lê tópicos recentes do HardMOB Promoções em lojas afiliadas, limpa links e remove afiliado de terceiros."""
    resp = _http_get_com_retry(forum_url)
    if not resp:
        return []
    resp.encoding = resp.encoding or "utf-8"
    topics = extrair_topicos_hardmob(resp.text)
    familias_rec = familias_recentes or set()
    candidates: list[dict[str, Any]] = []
    seen_urls: set[str] = set()
    checked = 0

    for pos, top in enumerate(topics):
        if checked >= max_threads:
            break
        raw_title = top["title"]
        if not _HARDMOB_LOJA_PREFIX.search(raw_title):
            continue
        # Remove prefixo "ML - " / "Amazon - " para checar título/bloqueados
        clean_title = _HARDMOB_LOJA_PREFIX.sub("", raw_title).strip()
        if parece_cupom_ou_invalido(clean_title, top["thread_url"]):
            continue
        if fila_ml.nao_serve(clean_title, procura=True):
            continue
        tkey = _title_key(clean_title)
        if tkey and f"t:{tkey}" in existing_keys:
            continue

        checked += 1
        t_resp = _http_get_com_retry(top["thread_url"], timeout=15, retries=2)
        if not t_resp:
            continue
        loja, clean_url = extrair_link_loja_hardmob(t_resp.text, lojas=lojas)
        if not (loja and clean_url) or clean_url in seen_urls:
            continue

        pkey = _chave_produto_pelando(loja, clean_url)
        if pkey and pkey in existing_keys:
            continue

        seen_urls.add(clean_url)
        score = max(100, 350 - pos * 10)
        if fila_ml.is_temporada_verao() and fila_ml.is_verao(clean_title):
            score += 80
        if fila_ml.familia(clean_title) in familias_rec:
            score -= 500

        candidates.append(
            {
                "title": clean_title,
                "url": clean_url,
                "loja": loja,
                "temperature": score,
                "price_pelando": 0.0,
                "score": score,
                "pelando_slug": "",
                "origem": "HardMOB",
            }
        )

    candidates.sort(key=lambda c: c["score"], reverse=True)
    return candidates


def coletar_candidatos_pelando(
    existing_keys: set[str],
    familias_recentes: set[str] | None = None,
    min_temp: int = 80,
    lojas: set[str] | frozenset[str] = LOJAS_SUPORTADAS,
    feeds: tuple[str, ...] = PELANDO_FEEDS,
) -> list[dict[str, Any]]:
    """Busca os feeds públicos do Pelando e retorna candidatos limpos prontos para validação na loja."""
    raw_deals: list[dict[str, Any]] = []
    for feed_url in feeds:
        try:
            resp = requests.get(feed_url, headers=HEADERS, timeout=20)
            if resp.status_code != 200:
                print(f"[Pelando] Aviso: {feed_url} retornou HTTP {resp.status_code}.")
                continue
            resp.encoding = "utf-8"
            raw_deals.extend(extrair_ofertas_html(resp.text))
        except Exception as exc:
            print(f"[Pelando] Aviso ao ler {feed_url}: {exc}")
    return filtrar_e_ordenar(
        raw_deals,
        existing_keys=existing_keys,
        familias_recentes=familias_recentes,
        min_temp=min_temp,
        lojas=lojas,
    )
