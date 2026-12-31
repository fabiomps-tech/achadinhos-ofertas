"""Formato "Black Friday real ou falsa?": identifica o produto, compara o preço com o histórico e dá o veredito.

O veredito só sai com histórico suficiente. Sem dados, o resultado é "inconclusivo"
e nenhum vídeo deve ser gerado: o formato vive de confiança, e chute derruba confiança.
"""

from __future__ import annotations

import hashlib
import json
import re
import statistics
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlparse

from scraper import Deal

# Regras do veredito (ajuste aqui se quiser ser mais ou menos rigoroso)
MIN_POINTS = 3            # mínimo de preços anteriores observados
MIN_SPAN_DAYS = 7         # o histórico precisa cobrir pelo menos esta janela
WINDOW_DAYS = 90          # só olha os últimos N dias para o veredito anti-fraude
ANNUAL_WINDOW_DAYS = 365  # janela anual (somente para destaque positivo, nunca para excluir)
EXCLUDE_RECENT_HOURS = 24  # ignora o próprio preço de hoje na comparação
REAL_BELOW_LOWEST = 0.98  # "real": pelo menos 2% abaixo do menor preço já visto...
REAL_BELOW_MEDIAN = 0.85  # ...ou pelo menos 15% abaixo do preço normal (mediana)
FAKE_NEAR_MEDIAN = 0.97   # "falsa": preço de hoje igual ou acima do normal (até 3% abaixo)
INFLATED_ANCHOR = 1.10    # "falsa": "De R$ X" mais de 10% acima do maior preço já visto

_AMAZON_ASIN = re.compile(r"/(?:dp|gp/product|gp/aw/d)/([A-Z0-9]{10})", re.IGNORECASE)
_ML_ID = re.compile(r"(MLB)-?(\d{6,})", re.IGNORECASE)
_SHOPEE_DOT = re.compile(r"-i\.(\d+)\.(\d+)")
_SHOPEE_PATH = re.compile(r"/product/(\d+)/(\d+)")
_MAGALU_ID = re.compile(r"/p/([a-z0-9]+)/?", re.IGNORECASE)


@dataclass
class PricePoint:
    observed_at: datetime
    price: float


@dataclass
class Verdict:
    kind: str  # "real" | "meia" | "falsa" | "inconclusivo"
    reasons: list[str] = field(default_factory=list)
    current_price: float = 0.0
    anchor_price: float | None = None
    lowest_before: float | None = None
    typical_before: float | None = None
    highest_before: float | None = None
    points_used: int = 0
    span_days: int = 0

    @property
    def period_text(self) -> str:
        """Período coberto pelo histórico, para não afirmar "menor preço da história"."""
        if self.span_days >= 330:
            return "em 1 ano"
        if self.span_days >= 80:
            return f"em {round(self.span_days / 30)} meses"
        return f"em {self.span_days} dias"

    @property
    def label(self) -> str:
        return {
            "real": "DESCONTO REAL",
            "meia": "MEIA-VERDADE",
            "falsa": "BLACK FRAUDE",
            "inconclusivo": "SEM HISTÓRICO",
        }[self.kind]


@dataclass
class ManualCheck:
    deal: Deal
    history: list[PricePoint]
    history_source: str
    note: str = ""


def product_key(url: str) -> str:
    """Chave estável do produto, independente de tags de afiliado e parâmetros de rastreio."""
    parsed = urlparse(url.strip())
    host = parsed.netloc.lower()
    if "amazon." in host:
        m = _AMAZON_ASIN.search(parsed.path)
        if m:
            return f"amazon:{m.group(1).upper()}"
    if "mercadolivre" in host or "mercadolibre" in host:
        m = _ML_ID.search(parsed.path)
        if m:
            return f"ml:MLB{m.group(2)}"
    if "shopee." in host:
        m = _SHOPEE_DOT.search(parsed.path) or _SHOPEE_PATH.search(parsed.path)
        if m:
            return f"shopee:{m.group(1)}.{m.group(2)}"
    if "magazineluiza" in host or "magazinevoce" in host:
        m = _MAGALU_ID.search(parsed.path)
        if m:
            return f"magalu:{m.group(1).lower()}"
    base = f"{host}{parsed.path}".rstrip("/")
    return "url:" + hashlib.md5(base.encode("utf-8")).hexdigest()[:16]


def _as_utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def evaluate_discount(
    current_price: float,
    anchor_price: float | None,
    history: list[PricePoint],
    now: datetime | None = None,
    window_days: int = WINDOW_DAYS,
) -> Verdict:
    """Compara o preço de hoje (e o "De R$") com o histórico observado antes de hoje."""
    now = _as_utc(now or datetime.now(timezone.utc))
    cutoff = now - timedelta(hours=EXCLUDE_RECENT_HOURS)
    window_start = now - timedelta(days=window_days)
    before = sorted(
        (p for p in history if window_start <= _as_utc(p.observed_at) <= cutoff and p.price > 0),
        key=lambda p: _as_utc(p.observed_at),
    )

    verdict = Verdict(kind="inconclusivo", current_price=current_price, anchor_price=anchor_price,
                      points_used=len(before))
    if current_price <= 0:
        verdict.reasons.append("Preço atual desconhecido.")
        return verdict
    if len(before) < MIN_POINTS:
        verdict.reasons.append(f"Só {len(before)} preço(s) anterior(es); são necessários {MIN_POINTS}.")
        return verdict
    span = _as_utc(before[-1].observed_at) - _as_utc(before[0].observed_at)
    if span < timedelta(days=MIN_SPAN_DAYS):
        verdict.reasons.append(f"Histórico cobre só {span.days} dia(s); são necessários {MIN_SPAN_DAYS}.")
        return verdict

    prices = [p.price for p in before]
    lowest, highest = min(prices), max(prices)
    typical = statistics.median(prices)
    verdict.lowest_before, verdict.highest_before, verdict.typical_before = lowest, highest, typical
    verdict.span_days = (now - _as_utc(before[0].observed_at)).days

    if current_price < lowest * REAL_BELOW_LOWEST or current_price <= typical * REAL_BELOW_MEDIAN:
        verdict.kind = "real"
        if current_price < lowest:
            verdict.reasons.append(f"Menor preço {verdict.period_text}.")
        verdict.reasons.append(f"{round((1 - current_price / typical) * 100)}% abaixo do preço normal.")
        return verdict

    inflated = anchor_price is not None and anchor_price > highest * INFLATED_ANCHOR
    if current_price >= typical * FAKE_NEAR_MEDIAN or (inflated and current_price >= lowest):
        verdict.kind = "falsa"
        if current_price >= typical * FAKE_NEAR_MEDIAN:
            if current_price > typical * 1.03:
                verdict.reasons.append("Mais caro que o normal: pura Black Fraude!")
            else:
                verdict.reasons.append("Mesmo preço de sempre: não é promoção.")
        if inflated:
            verdict.reasons.append("O \"De R$\" nunca foi cobrado: preço de antes inflado.")
        return verdict

    verdict.kind = "meia"
    verdict.reasons.append(f"Caiu {round((1 - current_price / typical) * 100)}% do normal, "
                           "mas já esteve mais barato.")
    return verdict


def evaluate_highlight_badge(
    current_price: float,
    history: list[PricePoint],
    now: datetime | None = None,
    window_days: int = ANNUAL_WINDOW_DAYS,
) -> str:
    """Avalia até 1 ano de histórico SOMENTE para destacar ofertas muito expressivas (nunca exclui)."""
    if current_price <= 0 or not history:
        return ""
    verdict = evaluate_discount(current_price, None, history, now=now, window_days=window_days)
    if verdict.kind != "real":
        return ""
    if verdict.lowest_before and current_price <= verdict.lowest_before * REAL_BELOW_LOWEST:
        return f"Menor preço {verdict.period_text}"
    if verdict.typical_before and current_price <= verdict.typical_before * REAL_BELOW_MEDIAN:
        pct = round((1.0 - current_price / verdict.typical_before) * 100)
        return f"{pct}% abaixo do preço normal ({verdict.period_text})"
    return ""


def load_manual_check(path: Path) -> ManualCheck:
    """Lê um JSON com histórico de preço externo (ex.: Zoom, Buscapé, Keepa) para checagem manual."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    price = float(data["preco_atual"])
    anchor = data.get("preco_de")
    anchor_f = float(anchor) if anchor else None
    discount = round((1 - price / anchor_f) * 100) if anchor_f and anchor_f > price else 0
    url = str(data.get("url", "")).strip()
    deal = Deal(
        deal_id="bfcheck_" + product_key(url or data["titulo"]).replace(":", "_"),
        source=str(data.get("loja", "Oferta")),
        title=str(data["titulo"]).strip(),
        price=price,
        original_price=anchor_f,
        discount_percent=discount,
        url=url,
        image_url=str(data.get("imagem_url", "")).strip(),
    )
    history = [
        PricePoint(_as_utc(datetime.fromisoformat(str(item["data"]))), float(item["preco"]))
        for item in data.get("historico", [])
    ]
    history.sort(key=lambda p: p.observed_at)
    source = str(data.get("fonte_historico", "")).strip()
    if not source:
        raise ValueError("Informe 'fonte_historico' (de onde veio o histórico): o vídeo cita a fonte.")
    return ManualCheck(deal=deal, history=history, history_source=source,
                       note=str(data.get("observacao", "")).strip())


# ---------- Busca automática de histórico real (Zoom / Buscapé) ----------

_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
_NEXT_DATA_RE = re.compile(
    r'<script[^>]*\bid=["\']__NEXT_DATA__["\'][^>]*>(.*?)</script>',
    re.IGNORECASE | re.DOTALL,
)
_STOPWORDS = {
    "com", "para", "por", "sem", "cor", "preto", "preta", "branco", "branca",
    "cinza", "azul", "verde", "rosa", "bege", "unissex", "masculino", "feminino",
    "original", "de", "da", "do", "dos", "das", "em", "e", "a", "o", "na", "no",
    "x", "un", "uni", "con", "bivolt", "110v", "127v", "220v",
}
_VARIANT_WORDS = {
    "max", "pro", "ultra", "lite", "mini", "plus", "black", "gold",
    "intense", "sport", "studio", "se", "fe",
}
_IMITATION_WORDS = {
    "estilo", "tipo", "similar", "compativel", "replica", "inspirado", "generico",
}
_GENERIC_WORDS = {
    "capilar", "antiqueda", "facial", "corporal", "desodorante", "colonia",
    "creme", "serum", "locao", "hidratante", "tonico", "shampoo", "sabonete",
    "premium", "pure", "puro", "pura", "infantil", "adulto", "smart", "wifi",
    "wireless", "bluetooth", "full", "hd", "4k", "led", "digital", "eletrico",
    "eletrica", "portatil", "recarregavel", "profissional", "tradicional",
}
_POWDER_WORDS = {"po", "pote", "refil", "sache"}
_CAPSULE_WORDS = {"capsula", "capsulas", "comprimido", "comprimidos", "goma", "gomas"}
_UNIT_SIZE_RE = re.compile(r"\b(\d+(?:[.,]\d+)?)\s*(ml|g|kg|l|gb|tb|mah)\b")
_SPEC_TOKEN_RE = re.compile(
    r"^(?:\d+(?:ml|g|kg|l|w|v|gb|tb|mah|hz|psi|mm|cm|m|db|k|p|rpm|pol|btu|btus)|[45]g)$"
)
_BUNDLE_RE = re.compile(
    r"\b(?:kit|combo|pack)\b|\+\s*sd\b|\b\d+\s*(?:unidades|unid|pecas|resmas|potes)\b|\bc/\s*\d+\b",
    re.IGNORECASE,
)


@dataclass
class ExternalPriceHistory:
    points: list[PricePoint]
    source: str
    matched_name: str
    product_url: str


def _strip_accents(text: str) -> str:
    nfkd = unicodedata.normalize("NFKD", text or "")
    return "".join(ch for ch in nfkd if not unicodedata.combining(ch))


def _normalize_tokens(text: str) -> list[str]:
    clean = _strip_accents(text).lower()
    raw_tokens = re.findall(r"[a-z0-9]+", clean)
    return [t for t in raw_tokens if t not in _STOPWORDS and (len(t) >= 2 or t.isdigit())]


def _extract_model_codes(text: str) -> set[str]:
    clean = _strip_accents(text).lower()
    codes: set[str] = set()
    for tok in re.findall(r"\b(?=[a-z0-9]*[a-z])(?=[a-z0-9]*\d)[a-z0-9]{3,}\b", clean):
        if not _SPEC_TOKEN_RE.match(tok):
            codes.add(tok)
    for prefix, num in re.findall(r"\b([a-z]{1,4})\s+(\d{2,4}[a-z]?)\b", clean):
        if prefix in _STOPWORDS or prefix in {"kit", "ate", "tam", "num", "top", "aro"}:
            continue
        joined = f"{prefix}{num}"
        if not _SPEC_TOKEN_RE.match(joined):
            codes.add(joined)
    return codes


def _is_bundle(text: str) -> bool:
    return bool(_BUNDLE_RE.search(_strip_accents(text).lower()))


def _extract_unit_sizes(text: str) -> set[tuple[str, str]]:
    clean = _strip_accents(text).lower()
    return {(num.replace(",", "."), unit) for num, unit in _UNIT_SIZE_RE.findall(clean)}


def _build_search_queries(deal_title: str) -> list[str]:
    clean = re.sub(r"[^\w\sÀ-ÿ.,/-]", " ", deal_title or "")
    words = [w for w in clean.split() if w.lower() not in {"com", "para", "em", "de", "da", "do", "x", "-"}]
    if not words:
        return []
    q1 = " ".join(words[:6]).strip()
    q2 = " ".join(words[:4]).strip()
    queries = [q1]
    if q2 and q2.lower() != q1.lower():
        queries.append(q2)
    return queries


def _extract_next_data(html_text: str) -> dict | None:
    match = _NEXT_DATA_RE.search(html_text or "")
    if not match:
        return None
    try:
        data = json.loads(match.group(1))
        return data if isinstance(data, dict) else None
    except json.JSONDecodeError:
        return None


def select_best_catalog_hit(deal_title: str, deal_price: float, hits: list[dict]) -> dict | None:
    """Escolhe o item de catálogo (`type == 'product'`) mais compatível, evitando variantes erradas."""
    deal_tokens = _normalize_tokens(deal_title)
    if not deal_tokens:
        return None
    deal_token_set = set(deal_tokens)
    deal_distinctive = {
        t for t in deal_token_set if t not in _GENERIC_WORDS and not _SPEC_TOKEN_RE.match(t)
    }
    deal_variants = deal_token_set & _VARIANT_WORDS
    deal_codes = _extract_model_codes(deal_title)
    deal_bundle = _is_bundle(deal_title)
    deal_sizes = _extract_unit_sizes(deal_title)
    deal_powder = bool(deal_token_set & _POWDER_WORDS)
    deal_caps = bool(deal_token_set & _CAPSULE_WORDS)
    denom = max(1, min(len(deal_tokens), 5))

    best_score: tuple[int, float, float] | None = None
    best_hit: dict | None = None

    for hit in hits:
        if not isinstance(hit, dict) or hit.get("type") != "product":
            continue
        url = hit.get("url")
        if not isinstance(url, str) or not url.startswith("/") or url.startswith("/lead"):
            continue
        cand_name = str(hit.get("name") or hit.get("shortName") or "").strip()
        if not cand_name:
            continue

        if deal_bundle != _is_bundle(cand_name):
            continue

        cand_tokens = set(_normalize_tokens(cand_name))
        if (cand_tokens & _IMITATION_WORDS) - deal_token_set:
            continue
        extra_variants = (cand_tokens & _VARIANT_WORDS) - deal_variants
        if extra_variants:
            continue

        # Evita trocar pó por cápsulas ou tamanhos diferentes (ex.: 500g vs 120 cápsulas / 100ml vs 200ml)
        cand_powder = bool(cand_tokens & _POWDER_WORDS)
        cand_caps = bool(cand_tokens & _CAPSULE_WORDS)
        if (deal_powder and cand_caps and not deal_caps) or (deal_caps and cand_powder and not deal_powder):
            continue
        if deal_sizes:
            cand_sizes = _extract_unit_sizes(cand_name)
            if cand_sizes and not (deal_sizes & cand_sizes):
                continue

        cand_compact = re.sub(r"[^a-z0-9]", "", _strip_accents(cand_name).lower())
        cand_codes = _extract_model_codes(cand_name)
        exact_model = 0
        if deal_codes:
            matched_codes = [c for c in deal_codes if c in cand_codes or c in cand_compact]
            if not matched_codes:
                continue
            exact_model = 1
        elif cand_codes:
            # Oferta sem código específico, mas candidato tem código: aceita só se título bater bem
            exact_model = 0

        cand_price_raw = hit.get("price")
        price_ratio = 1.0
        if deal_price > 0 and isinstance(cand_price_raw, (int, float)) and cand_price_raw > 0:
            price_ratio = float(cand_price_raw) / deal_price
            if price_ratio < 0.35 or price_ratio > 3.2:
                continue

        shared = len(deal_token_set & cand_tokens)
        overlap_ratio = shared / denom
        if shared < 2 or overlap_ratio < 0.50:
            continue

        # Exige pelo menos 2 palavras distintivas (ou modelo exato + 1 palavra distintiva)
        distinctive_shared = len(deal_distinctive & cand_tokens)
        if distinctive_shared < 2 and not (exact_model == 1 and distinctive_shared >= 1):
            continue

        score = (exact_model, overlap_ratio, -abs(price_ratio - 1.0))
        if best_score is None or score > best_score:
            best_score = score
            best_hit = hit

    return best_hit


def parse_mosaico_price_history(next_data: dict) -> list[PricePoint]:
    """Extrai a série diária de `priceHistory` embutida no `__NEXT_DATA__` do Zoom/Buscapé."""
    redux = (next_data.get("props") or {}).get("initialReduxState") or {}
    ph_root = (redux.get("priceHistory") or {}).get("priceHistory") or {}
    if not isinstance(ph_root, dict):
        return []

    by_day: dict[str, PricePoint] = {}
    for entry in ph_root.values():
        if not isinstance(entry, dict):
            continue
        for day in entry.get("days") or []:
            if not isinstance(day, dict):
                continue
            raw_date = str(day.get("date") or "").strip()
            raw_price = day.get("price")
            if not raw_date or not isinstance(raw_price, (int, float)) or raw_price <= 0:
                continue
            try:
                dt = datetime.strptime(raw_date[:10], "%Y-%m-%d").replace(hour=12, tzinfo=timezone.utc)
            except ValueError:
                continue
            val = float(raw_price)
            if raw_date not in by_day or val < by_day[raw_date].price:
                by_day[raw_date] = PricePoint(observed_at=dt, price=val)

    return sorted(by_day.values(), key=lambda p: p.observed_at)


def _fetch_html(url: str, timeout: int = 12, retries: int = 2) -> str | None:
    headers = {"User-Agent": _USER_AGENT, "Accept-Language": "pt-BR,pt;q=0.9"}
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read().decode("utf-8", errors="ignore")
        except (urllib.error.URLError, TimeoutError, OSError):
            if attempt < retries:
                time.sleep(1.0)
    return None


def fetch_zoom_buscape_history(
    deal_title: str,
    deal_price: float,
    timeout: int = 12,
    retries: int = 2,
) -> ExternalPriceHistory | None:
    """Consulta o histórico real de ~40 dias no Zoom ou Buscapé para o produto informado."""
    queries = _build_search_queries(deal_title)
    if not queries:
        return None

    sites = (
        ("Zoom", "https://www.zoom.com.br"),
        ("Buscapé", "https://www.buscape.com.br"),
    )
    for source_name, base_url in sites:
        for query in queries:
            search_url = f"{base_url}/search?q={urllib.parse.quote_plus(query)}"
            html_search = _fetch_html(search_url, timeout=timeout, retries=retries)
            if not html_search:
                continue
            next_search = _extract_next_data(html_search)
            if not next_search:
                continue
            hits = (
                (next_search.get("props") or {})
                .get("initialReduxState", {})
                .get("hits", {})
                .get("hits", [])
            )
            if not isinstance(hits, list):
                continue
            hit = select_best_catalog_hit(deal_title, deal_price, hits)
            if not hit:
                continue

            prod_url = f"{base_url}{hit['url']}"
            html_prod = _fetch_html(prod_url, timeout=timeout, retries=retries)
            if not html_prod:
                continue
            next_prod = _extract_next_data(html_prod)
            if not next_prod:
                continue
            points = parse_mosaico_price_history(next_prod)
            if (
                len(points) >= MIN_POINTS
                and (points[-1].observed_at - points[0].observed_at) >= timedelta(days=MIN_SPAN_DAYS)
            ):
                return ExternalPriceHistory(
                    points=points,
                    source=source_name,
                    matched_name=str(hit.get("name") or deal_title),
                    product_url=prod_url,
                )
    return None
