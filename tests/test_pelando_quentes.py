"""Testes unitários para pelando_quentes.py (extração SSR, limpeza de links e filtros)."""
from __future__ import annotations

import html
import json

import pelando_quentes as pq
from affiliate import AffiliateConverter
from config import Settings


def test_decode_astro_and_extract_html():
    payload = {
        "initialDeals": [
            1,
            [
                [
                    0,
                    {
                        "id": [0, "deal-1"],
                        "title": [0, "Smartwatch Samsung Galaxy Watch8 44mm"],
                        "temperature": [0, 1592],
                        "price": [0, 869.1],
                        "status": [0, "active"],
                        "sourceUrl": [
                            0,
                            "https://www.magazinevoce.com.br/pelando/smartwatch-samsung/p/238534300/te/smwt/?utm_source=pelando",
                        ],
                    },
                ]
            ],
        ]
    }
    doc = f'<astro-island props="{html.escape(json.dumps(payload), quote=True)}"></astro-island>'
    deals = pq.extrair_ofertas_html(doc)
    assert len(deals) == 1
    assert deals[0]["temperature"] == 1592
    assert deals[0]["price"] == 869.1


def test_limpar_url_remove_afiliado_de_terceiros():
    # Magalu: remove /pelando/ e converte para magazineluiza.com.br
    m_clean = pq.limpar_url_loja(
        "https://www.magazinevoce.com.br/pelando/smartwatch-samsung/p/238534300/te/smwt/?utm_source=pelando"
    )
    assert m_clean == "https://www.magazineluiza.com.br/smartwatch-samsung/p/238534300/te/smwt/"
    assert "pelando" not in m_clean

    # Amazon: remove tag/linkCode do Pelando e mantém apenas /dp/ASIN
    a_clean = pq.limpar_url_loja(
        "https://www.amazon.com.br/dp/B0CW3RW688?lv=shuf&tag=pelando-20&linkCode=ogi"
    )
    assert a_clean == "https://www.amazon.com.br/dp/B0CW3RW688"
    assert "pelando" not in a_clean

    # Shopee: canonicaliza e barra voucher-wallet
    s_clean = pq.limpar_url_loja(
        "https://shopee.com.br/product/344390826/47270099423?d_id=2ce40&af_siteid=pelando"
    )
    assert s_clean == "https://shopee.com.br/product/344390826/47270099423"
    assert pq.limpar_url_loja("https://shopee.com.br/user/voucher-wallet") == ""

    # ML: limpa query params e barra click1
    ml_clean = pq.limpar_url_loja(
        "https://www.mercadolivre.com.br/ventilador-mondial/p/MLB123456?matt_tool=99999"
    )
    assert ml_clean == "https://www.mercadolivre.com.br/ventilador-mondial/p/MLB123456"
    assert pq.limpar_url_loja("https://click1.mercadolivre.com.br/mclics/clicks/external/MLB/foo") == ""


def test_url_limpa_gera_link_do_proprio_afiliado():
    settings = Settings(
        amazon_affiliate_tag="meutag-20",
        ml_affiliate_matt_tool="12345678",
        ml_affiliate_matt_word="achadinhos",
        magalu_store_slug="minhaloja",
        shopee_affiliate_id="987654321",
        rakuten_publisher_id="pub123",
    )
    conv = AffiliateConverter(settings)

    magalu = conv.convert(
        pq.limpar_url_loja("https://www.magazinevoce.com.br/pelando/produto-x/p/238534300/ar/arvm/")
    )
    assert magalu.monetized
    assert "magazinevoce.com.br/minhaloja/" in magalu.affiliate_url
    assert "pelando" not in magalu.affiliate_url

    amazon = conv.convert(
        pq.limpar_url_loja("https://www.amazon.com.br/dp/B0CW3RW688?tag=pelando-20")
    )
    assert amazon.monetized
    assert amazon.affiliate_url == "https://www.amazon.com.br/dp/B0CW3RW688?tag=meutag-20"


def test_filtrar_e_ordenar_respeita_bloqueados_cupons_duplicados_e_temperatura():
    raw = [
        {
            "id": "1",
            "title": "Whisky Johnnie Walker Black Label 750ml",
            "temperature": 900,
            "price": 89.99,
            "status": "active",
            "sourceUrl": "https://www.amazon.com.br/dp/B000000001",
        },
        {
            "id": "2",
            "title": "Cupom Shopee R$ 5 OFF acima de R$ 25",
            "temperature": 950,
            "price": 25.0,
            "status": "active",
            "sourceUrl": "https://s.shopee.com.br/abc123",
        },
        {
            "id": "3",
            "title": "Ar Condicionado Split Inverter Elgin 9000 BTUs",
            "temperature": 905,
            "price": 1488.0,
            "status": "active",
            "sourceUrl": "https://www.amazon.com.br/dp/B0CW3RW688?tag=pelando-20",
        },
        {
            "id": "4",
            "title": "Smartwatch Samsung Galaxy Watch8 44mm",
            "temperature": 1592,
            "price": 869.1,
            "status": "active",
            "sourceUrl": "https://www.magazinevoce.com.br/pelando/smartwatch/p/238534300/te/smwt/",
        },
        {
            "id": "5",
            "title": "Produto ja na fila",
            "temperature": 1800,
            "price": 199.0,
            "status": "active",
            "sourceUrl": "https://www.mercadolivre.com.br/produto/p/MLB999999",
        },
    ]
    cands = pq.filtrar_e_ordenar(raw, existing_keys={"ml:MLB999999"}, min_temp=80)
    assert [c["loja"] for c in cands] == ["magalu", "amazon"]
    assert cands[0]["temperature"] == 1592
    assert cands[1]["url"] == "https://www.amazon.com.br/dp/B0CW3RW688"


def test_hardmob_extrai_topicos_e_remove_tag_hmob():
    forum_html = """
    <ol>
      <li class="threadbit sticky"><a class="title" href="threads/1-FAQ?s=abc">FAQ</a></li>
      <li class="threadbit new"><a class="title" href="threads/843851-Amazon-Protetor?s=abc">Amazon - Protetor Solar Neutrogena - R$ 29,09</a></li>
    </ol>
    """
    tops = pq.extrair_topicos_hardmob(forum_html)
    assert len(tops) == 1
    assert tops[0]["thread_url"] == "https://www.hardmob.com.br/threads/843851-Amazon-Protetor"

    thread_html = '<a href="https://www.amazon.com.br/gp/product/B08NVMP2YZ?tag=hmob-20">ir</a>'
    loja, clean = pq.extrair_link_loja_hardmob(thread_html)
    assert loja == "amazon"
    assert clean == "https://www.amazon.com.br/dp/B08NVMP2YZ"
    assert "hmob" not in clean


def test_barra_jogos_playstation_e_whiskey():
    assert pq.parece_cupom_ou_invalido("Marvel's Wolverine - PlayStation 5", "https://www.amazon.com.br/dp/B000000001")
    assert pq.parece_cupom_ou_invalido("Jack Daniel's Tennessee Whiskey 750ml", "https://www.amazon.com.br/dp/B000000002")
