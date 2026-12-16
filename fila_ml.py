"""Abastece data/ofertas_fila.json com ofertas do Mercado Livre, sem IA e sem o PC.

Roda no GitHub Actions (fila_ml.yml). Lê as páginas públicas de ofertas do Mercado Livre,
confere o preço na página de cada produto e acrescenta N ofertas novas ao FINAL da fila.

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

# Decisão do Fabio (15/12/2026): verão/casa e presentes de Natal vendem e rodam mais.
PRIORIDADE = [
    "ventilador", "climatizador", "purificador", "bebedouro", "chuveiro", "lavadora",
    "air fryer", "fritadeira", "panela", "liquidificador", "cafeteira", "aspirador",
    "relogio", "smartwatch", "pulseira", "patinete", "brinquedo", "boneca", "carrinho",
    "stanley", "copo termico", "garrafa termica", "kit", "perfume", "secador", "chapinha",
    "aparador", "barbeador", "fone", "caixa de som", "mochila", "mala", "tenis",
]
EVITAR = [
    "cerveja", "vinho", "whisky", "vodka", "adulto", "sex", "arma", "pistola", "faca tatica",
    "remedio", "medicamento", "suplemento", "whey", "creatina", "omega", "vitamina",
    "iphone", "galaxy s", "smartphone", "celular", "playstation", "xbox", "nintendo", "jogo ps",
]


def norm(s: str) -> str:
    s = unicodedata.normalize("NFKD", s or "").encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", s.lower()).strip()


def mlb_id(url: str) -> str:
    m = re.search(r"/p/(MLB\d+)", url) or re.search(r"(MLB-?\d+)", url)
    return m.group(1).replace("-", "") if m else ""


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


def listar_ofertas(paginas: int = 3) -> list[dict]:
    """Cartões da página /ofertas: título, link, preço e preço 'de'."""
    out: list[dict] = []
    for page in range(1, paginas + 1):
        url = "https://www.mercadolivre.com.br/ofertas" + (f"?page={page}" if page > 1 else "")
        try:
            doc = get(url)
        except Exception as exc:
            print(f"Aviso: não li {url}: {exc}")
            continue
        partes = re.split(r'<div class="poly-card', doc)[1:]
        if not partes:
            titulo = re.search(r"<title>(.*?)</title>", doc, re.S)
            print(f"Aviso: página {page} sem cartões ({len(doc)} bytes, título: {titulo.group(1).strip()[:80] if titulo else '?'}; "
                  f"poly={doc.count('poly-')}, price={doc.count('andes-money-amount__fraction')})")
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
        disc = 1 - c["price_card"] / c["old_card"] if c["old_card"] else 0
        return disc >= 0.35 and 40 <= c["price_card"] <= 800

    def nota(c: dict) -> tuple:
        t = norm(c["title"])
        prio = any(w in t for w in PRIORIDADE)
        faixa = 50 <= c["price_card"] <= 300
        return (prio, faixa, 1 - c["price_card"] / c["old_card"])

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
        disc = round(100 * (1 - info["price"] / info["original_price"]))
        if disc < 35:
            continue
        escolhidos.append({
            "title": titulo_curto(info["title_page"] or c["title"]),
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
        print(f"+ {d['title']} | R$ {d['price']:.2f} (de R$ {d['original_price']:.2f}, -{d['discount_percent']}%) | {d['url']}")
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
