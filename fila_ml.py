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
import math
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

# Estratégia (23/12/2026, decisão do Fabio): vender o que as pessoas querem comprar; o preço não importa tanto.
# Limites largos só para barrar erro de leitura e item barato demais para render comissão.
MIN_PRICE = 25.0
MAX_PRICE = 5000.0
# Mais vendido do Mercado Livre entra com desconto menor, porque já tem procura comprovada.
MIN_DISCOUNT_MAIS_VENDIDO = 15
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

# Sazonalidade de verão (dezembro a fevereiro): dá prioridade extra na pontuação sem furar bloqueios nem repetição
VERAO_MESES = frozenset({12, 1, 2})
VERAO_TERMOS = [
    "ventilador", "climatizador", "ar condicionado", "circulador de ar", "umidificador",
    "piscina", "boia", "cadeira de praia", "guarda-sol", "guarda sol", "ombrelone",
    "barraca", "caixa termica", "cooler", "bolsa termica", "churrasqueira", "esteira de praia",
    "oculos de sol", "copo termico", "garrafa termica", "stanley", "contigo", "squeeze",
    "purificador", "bebedouro", "maquina de gelo", "sorveteira",
    "protetor solar", "bloqueador solar", "bronzeador", "pos sol", "repelente", "agua termal",
    "chinelo", "havaianas", "sandalia", "rasteirinha", "bermuda", "sunga", "biquini",
    "maio", "bone", "chapeu", "camisa uv", "protecao uv",
]

# Categorias com alto giro/views comprovados no canal e ticket médio forte
PRIORIDADE = [
    "purificador", "bebedouro", "filtro de agua",
    "smartwatch", "galaxy fit", "amazfit", "mi band", "garmin", "monitor esportivo",
    "lavadora de alta pressao", "lavadora alta pressao", "wap", "karcher",
    "air fryer", "fritadeira eletrica", "fritadeira sem oleo",
    "robo aspirador", "aspirador vertical", "aspirador de po",
    "aspirador portatil", "aspirador automotivo", "soprador portatil", "soprador de ar",
    "passadeira a vapor", "vaporizador de roupas",
    "organizador giratorio", "organizador de cozinha", "organizador de geladeira",
    "potes hermeticos", "cabides de veludo", "kit cabides",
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

# Nunca entram, nem sendo mais vendidos (restritos, nicho extremo ou produto digital)
BLOQUEADOS = [
    # Bebidas alcoólicas e tabaco
    "cerveja", "vinho", "whisky", "whiskey", "bourbon", "vodka", "aperol", "aperitivo",
    "campari", "licor", "gin", "rum", "tequila", "espumante", "champagne", "cachaca",
    "conhaque", "saque", "cigarro", "vape",
    # Conteúdo adulto, armas, remédios e suplementos
    "erotico", "vibrador", "sex shop", "arma", "airsoft", "pistola de pressao",
    "faca tatica", "remedio", "medicamento", "suplemento", "whey", "creatina", "omega", "vitamina",
    # Compra de supermercado / mercearia: vende muito, mas rende centavos e ninguém assiste ao vídeo
    "papel higienico", "papel toalha", "amaciante", "sabao", "detergente", "desinfetante", "percarbonato",
    "agua sanitaria", "cif", "lysoform", "fralda", "racao", "pilha", "capsula",
    "cafe em po", "cafe em graos", "cafe gourmet", "cafe torrado", "cafe soluvel", "cafe especial",
    "azeite", "arroz", "feijao", "macarrao", "leite em po", "achocolatado",
    "energetico", "red bull",
    # Produtos digitais / cartões-presente
    "gift card", "cartao presente", "(digital)", "razer gold", "recarga",
    # Hardware interno / peças de montar PC (público nichado, péssimo como achadinho geral)
    "placa mae", "placa-mae", "motherboard", "processador amd", "processador intel",
    "ryzen", "intel core", "core i3", "core i5", "core i7", "core i9", "athlon", "xeon",
    "memoria ram", "ddr4", "ddr5", "placa de video", "geforce", "rtx", "gtx", "radeon",
    "fonte atx", "gabinete gamer", "water cooler", "air cooler", "cooler para processador",
    "cooler cpu", "ssd nvme", "ssd m.2", "hd interno", "pasta termica",
    "lga 1700", "lga 1200", "socket am4", "socket am5",
    "b550m", "b650m", "b760m", "h610m", "a520m", "x670", "z790",
    # Miniaturas/colecionáveis nichados e peças automotivas pesadas
    "miniatura", "diecast", "burago", "bburago", "action figure", "funko",
    "1/43", "1:43", "1/64", "1:64", "1/24", "1:24", "1/18", "1:18",
    "pneu", "macaco hidraulico", "oleo de motor", "pastilha de freio", "amortecedor", "bateria automotiva",
]

# Só entram se forem mais vendidos (sem procura comprovada renderam pouco)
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
]

# Avulsos de baixo apelo/comissão: barrados quando vendidos sozinhos sem procura comprovada,
# mas liberados em formato de kit/conjunto (conversão alta por impulso).
EVITAR_AVULSO = [
    "calca jeans", "camiseta basica", "cueca", "calcinha", "meia",
    "fronha", "lencol", "jogo de cama", "toalha de banho", "tapete", "cortina",
    "capa de sofa", "travesseiro",
    "talheres", "faqueiro", "bule", "porta tempero", "pote hermetico", "varal",
    "cabide", "escorredor",
]

# Bônus leve para misturar kits em geral (especialmente compra por impulso até R$ 120)
KIT_BONUS = 20
KIT_IMPULSO_MAX_PRICE = 120.0
KIT_IMPULSO_BONUS = 10
_KIT_RE = re.compile(
    r"\b(?:kits?|pack|combo)\b"
    r"|\b(?:conjunto|jogo)\s+(?:de\s+|com\s+|c/\s*)?(?:\d+|panelas?|potes?|toalhas?|cama|lencol|talheres|ferramentas?)\b"
    r"|\b(?:c/|com)\s*(?:[2-9]|[1-9]\d)\s*(?:pecas?|un(?:id(?:ades?)?)?|pares?|potes?|camisetas?|cuecas?|meias?|toalhas?|shorts?|bermudas?|cabides?|panos?|fronhas?)\b"
)

# Rankings de mais vendidos por categoria (posição e quantidade vendida) e, depois, a vitrine de ofertas.
ML_BUSCAS_ALVO = [
    "https://www.mercadolivre.com.br/mais-vendidos/MLB5726",    # Eletrodomésticos
    "https://www.mercadolivre.com.br/mais-vendidos/MLB1574",    # Casa, Móveis e Decoração
    "https://www.mercadolivre.com.br/mais-vendidos/MLB1246",    # Beleza e Cuidado Pessoal
    "https://www.mercadolivre.com.br/mais-vendidos/MLB1000",    # Eletrônicos, Áudio e Vídeo
    "https://www.mercadolivre.com.br/mais-vendidos/MLB1051",    # Celulares e Telefones
    "https://www.mercadolivre.com.br/mais-vendidos/MLB263532",  # Ferramentas
    "https://www.mercadolivre.com.br/mais-vendidos/MLB1276",    # Esportes e Fitness
    "https://www.mercadolivre.com.br/mais-vendidos/MLB1430",    # Calçados, Roupas e Bolsas
    "https://www.mercadolivre.com.br/mais-vendidos/MLB1648",    # Informática
    "https://www.mercadolivre.com.br/mais-vendidos/MLB1144",    # Games
    "https://www.mercadolivre.com.br/mais-vendidos/MLB5672",    # Acessórios para Veículos
    "https://www.mercadolivre.com.br/mais-vendidos/MLB1132",    # Brinquedos
    "https://www.mercadolivre.com.br/ofertas",
    "https://www.mercadolivre.com.br/ofertas?page=2",
    "https://www.mercadolivre.com.br/ofertas?page=3",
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


def is_temporada_verao(hoje: datetime | None = None) -> bool:
    dt = hoje or datetime.now(BRT)
    return dt.month in VERAO_MESES


def is_verao(title: str) -> bool:
    t = norm(title)
    return any(re.search(rf"(?<![a-z]){re.escape(w)}(?![a-z])", t) for w in VERAO_TERMOS)


def is_prioridade(title: str) -> bool:
    t = norm(title)
    return is_alta_comissao(t) or any(w in t for w in PRIORIDADE)


def ler_procura(texto: str) -> tuple[int, int]:
    """Lê do cartão a posição no ranking e a quantidade vendida: '3º MAIS VENDIDO ... +250mil vendidos' -> (3, 250000)."""
    t = re.sub(r"\s+", " ", texto or "").lower()
    pos = re.search(r"(\d{1,3})\s*[º°o]\s*mais vendido", t)
    qtd = re.search(r"\+?\s*(\d+(?:[.,]\d+)?)\s*(mil|milh[aãoõ]\w*|m\b)?\s*vendidos", t)
    vendidos = 0
    if qtd:
        num, escala = qtd.group(1), qtd.group(2) or ""
        if escala:
            vendidos = int(float(num.replace(",", ".")) * (1000 if escala == "mil" else 1_000_000))
        else:
            vendidos = int(re.sub(r"\D", "", num))
    return (int(pos.group(1)) if pos else 0), vendidos


def tem_procura(posicao: int = 0, vendidos: int = 0) -> bool:
    return posicao > 0 or vendidos >= 1000


def familia(title: str) -> str:
    """Tipo do produto (primeira palavra que diz algo): 'Kit 2 Ventilador Arno' -> 'ventilador'."""
    ignorar = {"kit", "conjunto", "jogo", "de", "do", "da", "com", "para", "par", "novo", "nova", "mini", "super", "combo", "original"}
    for w in re.findall(r"[a-z]{3,}", norm(title)):
        if w not in ignorar:
            return re.sub(r"(?<=[rz])es$|s$", "", w)
    return ""


def is_kit(title: str) -> bool:
    return bool(_KIT_RE.search(norm(title)))


def nao_serve(title: str, procura: bool = False) -> bool:
    t = norm(title)
    if any(re.search(rf"(?<![a-z]){re.escape(b)}s?(?![a-z])", t) for b in BLOQUEADOS):
        return True
    if procura:
        return False
    if any(b in t for b in EVITAR):
        return True
    if not is_kit(title) and any(b in t for b in EVITAR_AVULSO):
        return True
    return False


def is_atrativo(title: str) -> bool:
    """Retorna True se o produto pertence às categorias âncora de alto apelo geral."""
    t = norm(title)
    return any(p in t for p in PRIORIDADE) or is_verao(title)


def pontuar(title: str, price: float, discount_pct: int, posicao: int = 0, vendidos: int = 0, familias_recentes: set[str] | None = None) -> int:
    """Nota da oferta: procura primeiro (forçando mais vendidos), depois desconto e itens âncora."""
    nota = min(discount_pct, 60)
    if posicao:
        nota += max(0, 62 - 2 * posicao)
        if posicao <= 10:
            nota += 25  # bônus extra para Top 10 mais vendidos
    if vendidos >= 100:
        nota += min(75, round(15 * math.log10(vendidos / 100)) + 15)
        if vendidos >= 1000:
            nota += 20  # bônus extra para campeões de vendas (+1.000 vendidos)
    nota += min(int(estimar_comissao_brl(title, price) / 4), 10)
    if is_atrativo(title):
        nota += 30
    if is_temporada_verao() and is_verao(title):
        nota += 35
    if is_kit(title):
        nota += KIT_BONUS
        if 0 < price <= KIT_IMPULSO_MAX_PRICE:
            nota += KIT_IMPULSO_BONUS
    if familias_recentes and familia(title) in familias_recentes:
        nota -= 80  # varia a vitrine: nada de patinete todo dia
    return nota


def min_desconto_para(title: str, procura: bool = False, loja: str = "") -> int:
    if procura:
        return MIN_DISCOUNT_MAIS_VENDIDO
    if loja.strip().lower() in {"magalu", "magazine luiza", "netshoes"}:
        return 20 if is_atrativo(title) else 25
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
        if nao_serve(t):
            return False
        disc = 100 * (1 - c["price_card"] / c["old_card"]) if c["old_card"] else 0
        min_disc = min_desconto_para(c["title"])
        return disc >= min_disc and MIN_PRICE <= c["price_card"] <= MAX_PRICE

    recentes = {familia(d.get("title", "")) for d in fila[-10:]} - {""}

    def nota(c: dict) -> int:
        return pontuar(c["title"], c["price_card"], round(100 * (1 - c["price_card"] / c["old_card"])), familias_recentes=recentes)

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
        if nao_serve(titulo_final):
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
