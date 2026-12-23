"""Abastece data/ofertas_fila.json com ofertas de alta comissão do Mercado Livre, sem IA e sem o PC.

Roda no GitHub Actions (fila_ml.yml). Lê as páginas públicas de ofertas e buscas direcionadas
do Mercado Livre, confere o preço real na página de cada produto e acrescenta N ofertas novas
ao FINAL da fila, priorizando categorias de maior comissão e ticket médio R$ 130–680.

Uso:
  python fila_ml.py --n 2            # grava
  python fila_ml.py --n 2 --dry-run  # só mostra o que gravaria
"""

from __future__ import annotations

import argparse
import html
import json
import re
import sys
import time
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parent
FILA = ROOT / "data" / "ofertas_fila.json"
BRT = timezone(timedelta(hours=-3))
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")
HEADERS = {"User-Agent": UA, "Accept-Language": "pt-BR,pt;q=0.9"}

# Estratégia de cliques + ROI (22/12/2026):
# Faixa R$ 50–150 gera muito mais cliques impulsivos; teto R$ 450 mantém ventiladores/casa
# sem inundar a fila com itens de R$ 500–680 de baixa taxa de clique.
MIN_PRICE = 45.0
MAX_PRICE = 450.0
IDEAL_PRICE_MIN = 50.0
IDEAL_PRICE_MAX = 150.0
MIN_DISCOUNT_PCT = 30
MIN_DISCOUNT_ALTA_COMISSAO = 25

# Categorias campeãs de comissão direta no Mercado Livre (15% a 26%)
ALTA_COMISSAO = [
    "patinete", "bicicleta", "triciclo", "hoverboard", "skate eletrico",
    "relogio masculino", "relogio feminino", "relogio champion", "relogio casio",
    "relogio technos", "relogio orient", "relogio mondaine", "relogio seculus",
    "relogio mormaii", "relogio invicta", "relogio",
    "ventilador", "climatizador", "circulador de ar", "ar condicionado portatil",
]

# Categorias com alto giro/views comprovados no canal e ticket médio forte
PRIORIDADE = [
    "purificador", "bebedouro", "filtro de agua",
    "smartwatch", "galaxy fit", "amazfit", "mi band", "garmin", "monitor esportivo",
    "lavadora de alta pressao", "lavadora alta pressao", "wap", "karcher",
    "air fryer", "fritadeira eletrica", "fritadeira sem oleo",
    "robo aspirador", "aspirador vertical", "aspirador de po",
    "jogo de panelas", "panela de pressao eletrica", "panela eletrica", "micro-ondas", "microondas",
    "liquidificador", "sanduicheira", "grill", "mixer", "batedeira", "chuveiro",
    "cafeteira expresso", "nespresso", "dolce gusto", "churrasqueira eletrica",
    "maleta de ferramentas", "kit ferramentas", "parafusadeira", "furadeira",
    "camera wi-fi", "camera wifi", "intelbras", "fechadura digital",
    "pistola massageadora", "massageador", "colchao inflavel", "barra fixa",
    "caixa de som", "jbl", "boombox", "fone bluetooth", "fone de ouvido", "qcy", "headset",
    "mouse sem fio", "teclado", "lampada inteligente",
    "garrafa termica", "copo termico", "stanley", "contigo",
    "tenis nike", "tenis adidas", "tenis puma", "tenis asics", "tenis mizuno",
    "tenis olympikus", "tenis new balance", "tenis fila", "mochila", "mala de viagem",
]

# Itens proibidos, 0-view ou de comissão minúscula (ex.: acessórios de celular 2,5% = R$ 0,73)
EVITAR = [
    # Restritos / eletrônicos caros / games
    "cerveja", "vinho", "whisky", "vodka", "adulto", "sex", "arma", "pistola airsoft",
    "pistola de pressao", "pistola cola", "faca tatica", "remedio", "medicamento",
    "suplemento", "whey", "creatina", "omega", "vitamina",
    "iphone", "galaxy s", "smartphone", "celular", "playstation", "xbox", "nintendo", "jogo ps",
    # Acessórios de celular (comissão 2,5%)
    "carregador", "cabo usb", "cabo tipo c", "capinha", "capa celular", "pelicula",
    "suporte celular", "adaptador usb", "power bank",
    # Supermercado, limpeza e consumíveis (0 views no canal)
    "nutella", "chocolate", "cafe em po", "capsula", "sabao", "detergente", "amaciante",
    "lysoform", "desinfetante", "papel higienico", "fralda", "racao", "shampoo",
    "condicionador", "sabonete", "desodorante", "creme dental",
    # Moda genérica e têxteis baratos (baixa conversão / baixa comissão)
    "calca jeans", "camiseta basica", "kit camiseta", "cueca", "calcinha", "meia",
    "fronha", "lencol", "jogo de cama", "toalha de banho", "tapete", "cortina",
    "capa de sofa", "travesseiro",
    # Básicos avulsos de baixo apelo
    "talheres", "faqueiro", "bule", "porta tempero", "pote hermetico", "varal",
    "cabide", "escorredor",
]

# Buscas direcionadas do ML além da vitrine /ofertas (equilíbrio entre cliques R$ 50-150 e alta comissão)
ML_BUSCAS_ALVO = [
    "https://www.mercadolivre.com.br/ofertas",
    "https://www.mercadolivre.com.br/ofertas?page=2",
    "https://www.mercadolivre.com.br/ofertas?page=3",
    "https://lista.mercadolivre.com.br/garrafa-termica-stanley_Desconto_30-100_NoIndex_True",
    "https://lista.mercadolivre.com.br/fone-bluetooth-qcy_Desconto_30-100_NoIndex_True",
    "https://lista.mercadolivre.com.br/parafusadeira-furadeira_Desconto_30-100_NoIndex_True",
    "https://lista.mercadolivre.com.br/liquidificador-mondial_Desconto_30-100_NoIndex_True",
    "https://lista.mercadolivre.com.br/ventilador-arno_Desconto_25-100_NoIndex_True",
    "https://lista.mercadolivre.com.br/patinete_Desconto_25-100_NoIndex_True",
    "https://lista.mercadolivre.com.br/relogio-masculino-champion_Desconto_25-100_NoIndex_True",
    "https://lista.mercadolivre.com.br/purificador-de-agua_Desconto_25-100_NoIndex_True",
]


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", s.lower()).strip()


def mlb_id(url: str) -> str:
    m = re.search(r"/p/(MLB\d+)", url) or re.search(r"(MLB-?\d+)", url)
    return m.group(1).replace("-", "") if m else ""


def is_alta_comissao(title: str) -> bool:
    t = norm(title)
    return any(w in t for w in ALTA_COMISSAO)


def is_prioridade(title: str) -> bool:
    t = norm(title)
    return is_alta_comissao(t) or any(w in t for w in PRIORIDADE)


def min_desconto_para(title: str) -> int:
    return MIN_DISCOUNT_ALTA_COMISSAO if is_alta_comissao(title) else MIN_DISCOUNT_PCT


def estimar_comissao_brl(title: str, price: float) -> float:
    """Estima ganho direto em R$ por venda com base nas alíquotas reais do ML."""
    t = norm(title)
    if any(w in t for w in ("patinete", "bicicleta", "triciclo", "hoverboard")):
        taxa = 0.24
    elif "relogio" in t:
        taxa = 0.16
    elif any(w in t for w in ("ventilador", "climatizador", "circulador")):
        taxa = 0.15
    elif any(w in t for w in ("smartwatch", "galaxy fit", "amazfit", "tenis", "ferramenta", "parafusadeira", "furadeira")):
        taxa = 0.10
    elif any(w in t for w in ("lavadora", "air fryer", "fritadeira", "aspirador", "panela", "camera", "massageador", "colchao", "jbl", "caixa de som")):
        taxa = 0.08
    else:
        taxa = 0.05
    return round(price * taxa, 2)


def get(url: str) -> str:
    r = requests.get(url, headers=HEADERS, timeout=30)
    r.raise_for_status()
    return r.text


def _num(txt: str) -> float:
    txt = (txt or "").replace(".", "").replace(",", ".")
    try:
        return float(re.sub(r"[^\d.]", "", txt) or 0)
    except ValueError:
        return 0.0


def _extrair_cards(doc: str) -> list[dict]:
    out: list[dict] = []
    partes = re.split(r'<div class="poly-card', doc)[1:]
    for card in partes:
        a = re.search(r'<a[^>]+href="([^"]+)"[^>]*class="[^"]*poly-component__title[^"]*"[^>]*>(.*?)</a>', card, re.S) \
            or re.search(r'class="[^"]*poly-component__title[^"]*"[^>]*href="([^"]+)"[^>]*>(.*?)</a>', card, re.S)
        if not a:
            continue
        link = html.unescape(a.group(1)).split("#")[0].split("?")[0]
        title = re.sub(r"<[^>]+>", "", html.unescape(a.group(2))).strip()
        if "click1.mercadolivre" in link:
            continue
        cur = re.search(r'poly-price__current.*?andes-money-amount__fraction[^>]*>([\d.]+)<', card, re.S)
        old = re.search(r'<s[^>]*andes-money-amount--previous.*?andes-money-amount__fraction[^>]*>([\d.]+)<', card, re.S)
        if not (cur and old):
            continue
        out.append({"title": title, "url": link, "price_card": _num(cur.group(1)), "old_card": _num(old.group(1))})
    return out


def listar_ofertas(paginas: int = 3) -> list[dict]:
    """Cartões das páginas /ofertas + buscas direcionadas de alta comissão."""
    out: list[dict] = []
    urls = ML_BUSCAS_ALVO[: max(paginas, 3)] + ML_BUSCAS_ALVO[3:]
    seen: set[str] = set()
    for idx, url in enumerate(urls, 1):
        try:
            doc = get(url)
        except Exception as exc:
            print(f"Aviso: não li {url}: {exc}")
            continue
        cards = _extrair_cards(doc)
        if not cards and idx <= 3:
            titulo = re.search(r"<title>(.*?)</title>", doc, re.S)
            print(f"Aviso: página {idx} sem cartões ({len(doc)} bytes, título: {titulo.group(1).strip()[:80] if titulo else '?'}; "
                  f"poly={doc.count('poly-')}, price={doc.count('andes-money-amount__fraction')})")
        for c in cards:
            chave = mlb_id(c["url"]) or c["url"]
            if chave not in seen:
                seen.add(chave)
                out.append(c)
        time.sleep(1.5)
    return out


def conferir_produto(url: str) -> dict | None:
    """Abre a página do produto e lê preço atual, preço 'de' e imagem."""
    try:
        doc = get(url)
    except Exception as exc:
        print(f"Aviso: não abri {url}: {exc}")
        return None
    p = re.search(r'<meta itemprop="price" content="([\d.]+)"', doc)
    o = re.search(r'ui-pdp-price__original-value.*?andes-money-amount__fraction[^>]*>([\d.]+)<(?:.*?andes-money-amount__cents[^>]*>(\d+)<)?', doc, re.S)
    img = re.search(r'<meta property="og:image" content="([^"]+)"', doc) \
        or re.search(r'ui-pdp-gallery__figure.*?<img[^>]+src="(https://[^"]+)"', doc, re.S)
    h1 = re.search(r'<h1[^>]*>(.*?)</h1>', doc, re.S)
    if not (p and o and img):
        return None
    price = float(p.group(1))
    original = _num(o.group(1)) + (int(o.group(2)) / 100 if o.group(2) else 0)
    if original <= price:
        return None
    return {"price": round(price, 2), "original_price": round(original, 2), "image_url": img.group(1),
            "title_page": re.sub(r"<[^>]+>", "", html.unescape(h1.group(1))).strip() if h1 else ""}


def titulo_curto(t: str, limite: int = 75) -> str:
    t = re.sub(r"\s+", " ", t).strip()
    if len(t) <= limite:
        return t
    return t[:limite].rsplit(" ", 1)[0]


def escolher(cands: list[dict], fila: list[dict], n: int) -> list[dict]:
    ids = {mlb_id(d.get("url", "")) for d in fila} - {""}
    urls = {d.get("url", "") for d in fila}
    titulos = {norm(d.get("title", ""))[:40] for d in fila}

    def ok(c: dict) -> bool:
        t = norm(c["title"])
        if c["url"] in urls or (mlb_id(c["url"]) and mlb_id(c["url"]) in ids) or t[:40] in titulos:
            return False
        if any(w in t for w in EVITAR):
            return False
        disc = 100 * (1 - c["price_card"] / c["old_card"]) if c["old_card"] else 0
        min_disc = min_desconto_para(c["title"])
        return disc >= min_disc and MIN_PRICE <= c["price_card"] <= MAX_PRICE

    def nota(c: dict) -> tuple:
        ideal_band = IDEAL_PRICE_MIN <= c["price_card"] <= IDEAL_PRICE_MAX
        mid_band = IDEAL_PRICE_MAX < c["price_card"] <= 280.0
        alta = is_alta_comissao(c["title"])
        prio = is_prioridade(c["title"])
        comissao = min(estimar_comissao_brl(c["title"], c["price_card"]), 30.0)
        disc = 1 - c["price_card"] / c["old_card"]
        return (ideal_band, prio or alta, mid_band, disc, comissao)

    vistos, escolhidos = set(), []
    for c in sorted(filter(ok, cands), key=nota, reverse=True):
        chave = mlb_id(c["url"]) or c["url"]
        if chave in vistos:
            continue
        vistos.add(chave)
        info = conferir_produto(c["url"])
        time.sleep(1.5)
        if not info:
            continue
        titulo_final = info["title_page"] or c["title"]
        if any(w in norm(titulo_final) for w in EVITAR):
            continue
        if not (MIN_PRICE <= info["price"] <= MAX_PRICE):
            continue
        disc = round(100 * (1 - info["price"] / info["original_price"]))
        if disc < min_desconto_para(titulo_final):
            continue
        escolhidos.append({
            "title": titulo_curto(titulo_final),
            "source": "Mercado Livre",
            "price": info["price"],
            "original_price": info["original_price"],
            "discount_percent": disc,
            "url": c["url"],
            "image_url": info["image_url"],
            "added_at": datetime.now(BRT).strftime("%Y-%m-%dT%H:%M:00-03:00"),
        })
        if len(escolhidos) >= n:
            break
    return escolhidos


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=2)
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    fila = json.loads(FILA.read_text(encoding="utf-8"))
    cands = listar_ofertas()
    print(f"{len(cands)} ofertas lidas nas páginas do Mercado Livre.")
    novos = escolher(cands, fila, args.n)
    for d in novos:
        est = estimar_comissao_brl(d["title"], d["price"])
        print(f"+ {d['title']} | R$ {d['price']:.2f} (de R$ {d['original_price']:.2f}, -{d['discount_percent']}%, ~R$ {est:.2f} com.) | {d['url']}")
    if not novos:
        print("Nenhuma oferta nova encontrada nesta rodada.")
        return 0
    if args.dry_run:
        return 0
    fila.extend(novos)
    FILA.write_text(json.dumps(fila, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Fila agora com {len(fila)} itens.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
