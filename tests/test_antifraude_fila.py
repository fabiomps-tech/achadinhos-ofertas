"""Testes das travas contra desconto falso / superfaturado no abastecimento da fila."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import auto_abastecer_fila as aaf
import price_check
import shopee_api as sa
from database import DealDatabase


def test_desconto_suspeito_acima_de_60_sem_confianca() -> None:
    assert aaf._desconto_suspeito(65, confiavel=False) is True
    assert aaf._desconto_suspeito(60, confiavel=False) is False
    assert aaf._desconto_suspeito(70, confiavel=True) is False


def test_avaliacao_reprovada() -> None:
    assert aaf._avaliacao_reprovada(4.2, 200, procura=False) is True
    assert aaf._avaliacao_reprovada(4.8, 12, procura=False) is True
    assert aaf._avaliacao_reprovada(4.7, 120, procura=False) is False
    # Sem dado disponível não bloqueia
    assert aaf._avaliacao_reprovada(None, None, procura=False) is False
    # Oferta validada (Pelando/HardMOB) não é barrada por avaliação
    assert aaf._avaliacao_reprovada(4.1, 10, procura=True) is False


def test_shopee_rejeita_desconto_maior_que_60_sem_alta_procura() -> None:
    no_suspeito = {
        "itemId": 999,
        "shopId": 10,
        "productName": "Fone Bluetooth Generico XYZ",
        "priceMin": "50.00",
        "priceMax": "50.00",
        "priceDiscountRate": 68,
        "sales": 250,  # abaixo de 1000 (sem alta procura)
        "imageUrl": "https://cf.shopee.com.br/file/999",
    }
    assert sa.para_oferta(no_suspeito, procura=False) is None

    # Com alta procura (>= 1000 vendas), aceita normalmente
    no_confiavel = {**no_suspeito, "sales": 2500}
    res = sa.para_oferta(no_confiavel, procura=False)
    assert res is not None
    assert res["discount_percent"] == 68


def test_validar_historico_rejeita_falsa_e_grava_real(tmp_path: Path) -> None:
    db = DealDatabase(tmp_path / "deals.db")
    url = "https://www.mercadolivre.com.br/ventilador/p/MLB12345678"
    pkey = price_check.product_key(url)
    now = datetime.now(timezone.utc)
    # Histórico mostra que o produto sempre custou ~R$ 150
    for dias in (30, 20, 10, 5):
        db.record_price(pkey, 150.0, 180.0, source="Mercado Livre", observed_at=now - timedelta(days=dias))

    # Oferta "falsa": preço igual ao normal (R$ 150) dizendo "De R$ 250"
    falsa = {
        "title": "Ventilador Turbo",
        "source": "Mercado Livre",
        "price": 150.0,
        "original_price": 250.0,
        "url": url,
    }
    assert aaf._validar_historico_preco(falsa, db, {}) is False

    # Oferta real: R$ 119 (bem abaixo da mediana de R$ 150)
    real = {
        "title": "Ventilador Turbo",
        "source": "Mercado Livre",
        "price": 119.0,
        "original_price": 180.0,
        "url": url,
    }
    assert aaf._validar_historico_preco(real, db, {}) is True
    # Verifica que o novo preço foi gravado no histórico
    pontos = db.get_price_history(pkey)
    assert any(abs(p.price - 119.0) < 0.01 for p in pontos)


def test_zoom_rejeita_match_estilo_generico() -> None:
    hits = [
        {
            "type": "product",
            "name": "Copo Térmico Para Cerveja Mokha 473Ml - Estilo Stanley",
            "url": "/copo-termico/mokha-estilo-stanley",
            "price": 75.0,
        },
        {
            "type": "product",
            "name": "Copo Térmico Stanley Quencher 3 em 1",
            "url": "/copo-termico/stanley-quencher",
            "price": 180.0,
        },
    ]
    best = price_check.select_best_catalog_hit("Copo Térmico Stanley 3 em 1", 132.99, hits)
    assert best is not None
    assert "Mokha" not in best["name"]
    assert "Stanley" in best["name"]

    # Se só existir o genérico "Estilo Stanley", deve retornar None
    only_fake = price_check.select_best_catalog_hit("Copo Térmico Stanley 3 em 1", 132.99, [hits[0]])
    assert only_fake is None


def test_validar_historico_consulta_zoom_quando_sem_local(tmp_path: Path, monkeypatch) -> None:
    db = DealDatabase(tmp_path / "deals.db")
    now = datetime.now(timezone.utc)
    hist_40d = [
        price_check.PricePoint(now - timedelta(days=d), 150.0)
        for d in (35, 25, 15, 5)
    ]

    monkeypatch.setattr(
        price_check,
        "fetch_zoom_buscape_history",
        lambda title, price, **kw: price_check.ExternalPriceHistory(
            points=hist_40d,
            source="Zoom",
            matched_name="Air Fryer Mondial 4L",
            product_url="https://www.zoom.com.br/air-fryer",
        ),
    )

    falsa = {
        "title": "Air Fryer Mondial 4L",
        "source": "Amazon",
        "price": 150.0,
        "original_price": 240.0,
        "url": "https://www.amazon.com.br/dp/B099999999",
    }
    assert aaf._validar_historico_preco(falsa, db, {}) is False

    real = {
        "title": "Air Fryer Mondial 4L",
        "source": "Amazon",
        "price": 115.0,
        "original_price": 199.0,
        "url": "https://www.amazon.com.br/dp/B099999998",
    }
    assert aaf._validar_historico_preco(real, db, {}) is True
    assert real.get("price_badge") == "Menor preço em 35 dias"
    # Os 40 pontos do Zoom também ficam gravados no banco local para formar histórico anual
    assert len(db.get_price_history(price_check.product_key(real["url"]))) >= 4


def test_destaque_anual_365_dias_sem_excluir() -> None:
    from config import Settings
    from copywriter import Copywriter
    from scraper import Deal

    now = datetime(2026, 12, 31, 15, 0, tzinfo=timezone.utc)
    hist_ano = [
        price_check.PricePoint(now - timedelta(days=340), 399.0),
        price_check.PricePoint(now - timedelta(days=200), 369.0),
        price_check.PricePoint(now - timedelta(days=90), 349.0),
        price_check.PricePoint(now - timedelta(days=20), 359.0),
    ]
    badge = price_check.evaluate_highlight_badge(299.0, hist_ano, now=now)
    assert badge == "Menor preço em 1 ano"

    # Preço normal não gera selo (mas nunca exclui)
    assert price_check.evaluate_highlight_badge(360.0, hist_ano, now=now) == ""

    # Copywriter exibe o selo no WhatsApp e Telegram
    cw = Copywriter(Settings())
    deal = Deal(
        deal_id="queue_1",
        source="Amazon",
        title="Air Fryer Mondial 4L",
        price=299.0,
        original_price=449.0,
        discount_percent=33,
        url="https://www.amazon.com.br/dp/B000000001",
        price_badge=badge,
    )
    assert "🏆 *Menor preço em 1 ano!*" in cw.build_whatsapp_post(deal)
    assert "🏆 <b>Menor preço em 1 ano!</b>" in cw.build_telegram_post(deal)
