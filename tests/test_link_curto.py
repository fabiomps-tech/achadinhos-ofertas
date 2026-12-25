"""Links curtos dos posts (/o/<nº>/<canal>) que contam o clique no painel."""

import json
from pathlib import Path

import pytest

import cf_pages_upload
import link_curto
from config import Settings
from link_curto import link_do_post
from scraper import Deal
from site_builder import SiteBuilder

SITE = "https://vitrineachadinhos.pages.dev"


def _deal(source="Mercado Livre", deal_id="queue_ab12_9", monetized=True):
    return Deal(deal_id=deal_id, source=source, title="Ventilador", url="https://www.mercadolivre.com.br/p/MLB1", price=100.0,
                original_price=200.0, discount_percent=50, affiliate_url="https://www.mercadolivre.com.br/p/MLB1?matt_word=x&a=1", monetized=monetized)


def test_link_do_post():
    assert link_do_post(_deal(), "telegram", SITE).startswith(f"{SITE}/o/10/tg?u=https%3A%2F%2Fwww.mercadolivre.com.br")
    assert link_do_post(_deal(), "whatsapp", SITE, conferir=lambda u: True) == f"{SITE}/o/10/wa"


@pytest.mark.parametrize("deal", [_deal("Amazon"), _deal(deal_id="rss_1"), _deal(monetized=False)])
def test_sem_link_curto_usa_o_direto(deal):
    assert link_do_post(deal, "telegram", SITE) == deal.affiliate_url


def test_whatsapp_fora_da_vitrine_usa_o_direto():
    assert link_do_post(_deal(), "whatsapp", SITE, conferir=lambda u: False) == _deal().affiliate_url


def test_formato_do_programa_do_whatsapp():
    assert link_do_post(_deal(deal_id="queue_376"), "whatsapp", SITE, conferir=lambda u: True) == f"{SITE}/o/376/wa"


def test_espera_a_vitrine_e_desiste(monkeypatch):
    respostas = iter([False, False, True])
    monkeypatch.setattr(link_curto, "_prazo", None)
    assert link_curto._esperar_no_ar("u", checar=lambda u: next(respostas), dormir=lambda s: None)
    monkeypatch.setattr(link_curto, "_prazo", 0.0)
    assert not link_curto._esperar_no_ar("u", checar=lambda u: False, dormir=lambda s: None)


def test_mapa_de_destinos(tmp_path: Path):
    s = Settings(site_url=SITE, magalu_store_slug="loja")
    SiteBuilder(s, site_dir=tmp_path).build([
        {"deal_id": "queue_ab12_9", "title": "Copo", "source": "Magazine Luiza", "price": 10.0, "url": "https://www.magazineluiza.com.br/copo/p/1/"},
        {"deal_id": "queue_ab12_10", "title": "Fone", "source": "Amazon", "price": 10.0, "url": "https://www.amazon.com.br/dp/B09B8VGCR8"},
    ])
    mapa = json.loads((tmp_path / "o.json").read_text(encoding="utf-8"))
    assert list(mapa) == ["10"]
    assert "magazinevoce.com.br/loja/" in mapa["10"]["wa"] and "utm_medium=whatsapp" in mapa["10"]["wa"]
    assert "magazinevoce.com.br/loja/" in mapa["10"]["fb"]


def test_facebook_usa_a_etiqueta_da_vitrine():
    from affiliate import AffiliateConverter
    s = Settings(ml_affiliate_matt_tool="1", ml_affiliate_matt_word="etiquetageral")
    link = AffiliateConverter(s).convert("https://www.mercadolivre.com.br/x/p/MLB1", channel="facebook").affiliate_url
    assert "matt_word=achadinhosvitrine" in link and "etiquetageral" not in link


def test_envio_leva_o_worker():
    corpo, _ = cf_pages_upload._build_multipart_form({"branch": "previa"}, cf_pages_upload._worker_files())
    assert b'name="_worker.js"; filename="_worker.js"' in corpo and b'"/o/*"' in corpo
