"""Ofertas da Shopee pela Affiliate Open API oficial (GraphQL, query productOfferV2), sem navegador.

Credenciais no .env: SHOPEE_APP_ID e SHOPEE_APP_SECRET.
O schema não traz o preço antigo: ele é calculado pelo preço atual e pelo desconto informados pela Shopee.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import time
from datetime import datetime, timedelta, timezone

import requests

import fila_ml
from config import load_dotenv
from scraper import preco_antigo_confiavel

ENDPOINT = "https://open-api.affiliate.shopee.com.br/graphql"
BRT = timezone(timedelta(hours=-3))

ORDEM_MAIS_VENDIDOS = 2  # sortType
LISTA_DESTAQUES = 2  # listType: melhor desempenho (não aceita sortType junto)
POR_PAGINA = 50
MIN_VENDAS = 100  # abaixo disso não há procura comprovada
# Anúncio com variações de preços diferentes: o preço do vídeo não valeria para o produto da foto.
MAX_VARIACAO_PRECO = 1.05

CODIGO_LIMITE_DE_USO = 10030
# Assinatura/credencial inválida, conta sem acesso ou bloqueada: repetir a busca não adianta.
CODIGOS_DE_ACESSO = {401, 403, 10020, 10031, 10032, 10033, 10034, 10035}

BUSCAS = [
    "fone bluetooth", "smartwatch", "air fryer", "aspirador portátil", "liquidificador", "caixa de som bluetooth",
    "câmera wifi", "parafusadeira", "mochila", "massageador", "organizador", "luminária led",
    "kit potes herméticos", "kit camisetas", "kit cuecas", "kit meias", "kit toalhas", "kit ferramentas",
]
BUSCAS_VERAO = [
    "ventilador", "garrafa térmica", "copo térmico", "cooler", "protetor solar", "piscina inflável",
    "cadeira de praia", "purificador de água",
]

CAMPOS = "itemId shopId productName priceMin priceMax priceDiscountRate sales imageUrl"

COMO_CONFIGURAR = (
    "faltam SHOPEE_APP_ID e SHOPEE_APP_SECRET no .env. "
    "Pegue os dois em https://affiliate.shopee.com.br, menu Open API (AppID e Senha/Secret)."
)


class ShopeeApiError(RuntimeError):
    def __init__(self, mensagem: str, codigo: int = 0) -> None:
        super().__init__(mensagem)
        self.codigo = codigo


def credenciais() -> tuple[str, str]:
    load_dotenv()
    app_id = "".join(os.getenv("SHOPEE_APP_ID", "").split())
    segredo = "".join(os.getenv("SHOPEE_APP_SECRET", "").split())
    if not (app_id and segredo):
        raise ShopeeApiError(COMO_CONFIGURAR)
    return app_id, segredo


def assinar(app_id: str, segredo: str, corpo: str, ts: int) -> str:
    """Cabeçalho Authorization: SHA256(AppId + Timestamp + corpo + Secret)."""
    assinatura = hashlib.sha256(f"{app_id}{ts}{corpo}{segredo}".encode("utf-8")).hexdigest()
    return f"SHA256 Credential={app_id}, Timestamp={ts}, Signature={assinatura}"


def montar_query(**filtros: int | str) -> str:
    args = ", ".join(f"{k}: {json.dumps(v, ensure_ascii=False)}" for k, v in filtros.items())
    return f"{{ productOfferV2({args}) {{ nodes {{ {CAMPOS} }} }} }}"


def consultar(query: str) -> list[dict]:
    """Envia a consulta assinada e devolve os produtos."""
    app_id, segredo = credenciais()
    corpo = json.dumps({"query": query}, ensure_ascii=False)
    headers = {
        "Content-Type": "application/json",
        "Authorization": assinar(app_id, segredo, corpo, int(time.time())),
    }
    try:
        resp = requests.post(ENDPOINT, data=corpo.encode("utf-8"), headers=headers, timeout=30)
    except requests.RequestException as exc:
        raise ShopeeApiError(f"sem resposta da API ({type(exc).__name__})") from exc
    try:
        dados = resp.json()
    except ValueError as exc:
        raise ShopeeApiError(f"resposta inválida da API (HTTP {resp.status_code})", resp.status_code) from exc
    if not isinstance(dados, dict):
        raise ShopeeApiError(f"resposta inválida da API (HTTP {resp.status_code})", resp.status_code)
    if dados.get("errors"):
        primeiro = dados["errors"][0]
        extra = primeiro.get("extensions") or {}
        codigo = int(extra.get("code") or 0)
        raise ShopeeApiError(f"erro {codigo}: {extra.get('message') or primeiro.get('message')}", codigo)
    if resp.status_code >= 400:
        raise ShopeeApiError(f"HTTP {resp.status_code}", resp.status_code)
    return ((dados.get("data") or {}).get("productOfferV2") or {}).get("nodes") or []


def para_oferta(no: dict, procura: bool = False) -> dict | None:
    """Converte um produto da API para o formato da fila; None se faltar dado ou não passar nas regras.

    procura=True: a procura já foi comprovada fora da Shopee (ex.: Pelando), então as vendas não são exigidas.
    """
    try:
        titulo = re.sub(r"\s+", " ", no.get("productName") or "").strip()
        imagem = (no.get("imageUrl") or "").strip()
        loja, item = int(no["shopId"]), int(no["itemId"])
        preco, preco_max = float(no["priceMin"]), float(no["priceMax"])
        desconto, vendas = int(no["priceDiscountRate"]), int(no.get("sales") or 0)
    except (KeyError, TypeError, ValueError):
        return None
    if not (titulo and imagem and loja and item) or not 0 < desconto < 100:
        return None
    if not procura and vendas < MIN_VENDAS:
        return None
    procura = procura or fila_ml.tem_procura(vendidos=vendas)
    if desconto < (fila_ml.MIN_DISCOUNT_MAIS_VENDIDO if procura else fila_ml.MIN_DISCOUNT_PCT):
        return None
    if not fila_ml.MIN_PRICE <= preco <= fila_ml.MAX_PRICE or preco_max > preco * MAX_VARIACAO_PRECO:
        return None
    original = round(preco / (1 - desconto / 100), 2)
    if fila_ml.nao_serve(titulo, procura) or not preco_antigo_confiavel(titulo, preco, original):
        return None
    return {
        "title": titulo,
        "source": "Shopee",
        "price": round(preco, 2),
        "original_price": original,
        "discount_percent": desconto,
        "url": f"https://shopee.com.br/product/{loja}/{item}",
        "image_url": imagem,
        "added_at": datetime.now(BRT).isoformat(timespec="seconds"),
        **({"vendidos": vendas} if vendas else {}),
    }


def buscar_ofertas() -> list[dict]:
    """Mais vendidos (destaques, geral e por termo) que passam nas regras da fila, sem repetir anúncio."""
    credenciais()
    termos = (BUSCAS_VERAO if fila_ml.is_temporada_verao() else []) + BUSCAS
    pagina = {"page": 1, "limit": POR_PAGINA}
    base = {"sortType": ORDEM_MAIS_VENDIDOS, **pagina}
    filtros = [{"listType": LISTA_DESTAQUES, **pagina}, base] + [{"keyword": t, **base} for t in termos]
    ofertas: dict[str, dict] = {}
    for filtro in filtros:
        try:
            nos = consultar(montar_query(**filtro))
        except ShopeeApiError as exc:
            if exc.codigo in CODIGOS_DE_ACESSO:
                raise
            print(f"[Shopee] Aviso na busca '{filtro.get('keyword', 'mais vendidos')}': {exc}")
            if exc.codigo == CODIGO_LIMITE_DE_USO:
                break
            continue
        for no in nos:
            oferta = para_oferta(no)
            if oferta:
                ofertas.setdefault(oferta["url"], oferta)
        time.sleep(1)
    return list(ofertas.values())


def conferir_produto(loja: int, item: int, procura: bool = False) -> dict | None:
    """Lê preço e desconto atuais de um produto específico."""
    for no in consultar(montar_query(shopId=loja, itemId=item, page=1, limit=1)):
        if str(no.get("itemId")) == str(item) and str(no.get("shopId")) == str(loja):
            return para_oferta(no, procura)
    return None
