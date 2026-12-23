"""Testes de coleta de views do YouTube, rastreamento de cliques na vitrine e curadoria."""

from __future__ import annotations

import json
from pathlib import Path

from click_analytics import aggregate_vitrine_clicks, load_csv_clicks
from config import Settings
from metrics_dashboard import build_metrics_dashboard
from site_builder import SiteBuilder
from youtube_analytics import aggregate_youtube_analytics, extract_youtube_video_id


def test_extract_youtube_video_id():
    assert extract_youtube_video_id("https://youtube.com/shorts/VB18YWYpEIk") == "VB18YWYpEIk"
    assert extract_youtube_video_id("https://www.youtube.com/watch?v=VLIzHQdQrNM&t=5s") == "VLIzHQdQrNM"
    assert extract_youtube_video_id("https://youtu.be/abcDEF_1234") == "abcDEF_1234"
    assert extract_youtube_video_id("https://example.com/nope") == ""


def test_aggregate_youtube_analytics_ranks_and_categories():
    catalog = {
        "vid00000001": {
            "video_id": "vid00000001",
            "deal_id": "d1",
            "youtube_url": "https://youtube.com/shorts/vid00000001",
            "uploaded_at": "2026-12-10T12:00:00+00:00",
            "title": "Fone Bluetooth JBL",
            "store": "Mercado Livre",
            "category_slug": "eletronicos",
            "category_label": "Eletrônicos e Tecnologia",
            "price": 129.9,
            "discount_percent": 30,
        },
        "vid00000002": {
            "video_id": "vid00000002",
            "deal_id": "d2",
            "youtube_url": "https://youtube.com/shorts/vid00000002",
            "uploaded_at": "2026-12-11T12:00:00+00:00",
            "title": "Airfryer Mondial 4L",
            "store": "Amazon",
            "category_slug": "casa",
            "category_label": "Casa, Cozinha e Ferramentas",
            "price": 249.9,
            "discount_percent": 25,
        },
    }
    fetched = {
        "vid00000001": {"views": 850, "likes": 20, "comments": 2},
        "vid00000002": {"views": 2400, "likes": 80, "comments": 5},
    }
    rep = aggregate_youtube_analytics(catalog, fetched, source_mode="api_key")
    assert rep["total_videos"] == 2
    assert rep["videos_with_views"] == 2
    assert rep["total_views"] == 3250
    assert rep["avg_views"] == 1625.0
    assert rep["top_videos"][0]["video_id"] == "vid00000002"
    assert rep["by_category"][0]["slug"] == "casa"
    assert rep["by_store"][0]["store"] == "Amazon"
    assert len(rep["by_price_band"]) == 2


def test_vitrine_click_tracking_markup_and_scripts(tmp_path: Path):
    settings = Settings(
        site_url="https://achadinhos-ofertas-7316.pages.dev",
        amazon_affiliate_tag="teste-20",
        ga4_measurement_id="G-TEST123456",
        click_tracker_url="https://tracker.example.workers.dev",
        db_path=tmp_path / "deals.db",
    )
    builder = SiteBuilder(settings, site_dir=tmp_path / "site")
    deals = [
        {
            "deal_id": "amz-1",
            "title": "Echo Dot 5a Geracao Alexa",
            "source": "Amazon",
            "price": 279.0,
            "original_price": 429.0,
            "discount_percent": 35,
            "url": "https://www.amazon.com.br/dp/B09B8VGCR8",
        }
    ]
    index_path = builder.build(deals)
    index_html = index_path.read_text(encoding="utf-8")

    assert 'data-track-click="1"' in index_html
    assert 'data-deal-slug="echo-dot-5a-geracao-alexa"' in index_html
    assert "G-TEST123456" in index_html
    assert "https://tracker.example.workers.dev/track" in index_html
    assert "tipo: 'visita'" in index_html
    assert "nao_contar" in index_html
    for nome in ("wa", "zap"):
        entrada = (tmp_path / "site" / f"{nome}.html").read_text(encoding="utf-8")
        assert "capa_vitrine.jpg" in entrada and len(entrada) < 5000
        assert not (tmp_path / "site" / nome / "index.html").exists()
    assert "tag=teste-20" in index_html

    offer_html = (tmp_path / "site" / "ofertas" / "echo-dot-5a-geracao-alexa" / "index.html").read_text(
        encoding="utf-8"
    )
    assert 'data-cta-loc="detail"' in offer_html
    assert 'data-cta-loc="sticky"' in offer_html


def test_click_analytics_csv_and_dashboard_integration(tmp_path: Path):
    data_dir = tmp_path / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    csv_path = data_dir / "clicks_import.csv"
    csv_path.write_text(
        "slug,title,store,category,price,clicks,date\n"
        "echo-dot,Echo Dot 5,Amazon,Eletrônicos e Tecnologia,279.0,14,2026-12-15\n"
        "airfryer-4l,Airfryer 4L,Mercado Livre,Casa,249.0,9,2026-12-15\n",
        encoding="utf-8",
    )
    csv_offers = load_csv_clicks(csv_path)
    clicks_report = aggregate_vitrine_clicks(csv_offers, source_mode="csv", ga4_enabled=False)
    assert clicks_report["total_clicks"] == 23
    assert clicks_report["top_offers"][0]["slug"] == "echo-dot"

    (data_dir / "vitrine_clicks.json").write_text(
        json.dumps(clicks_report, ensure_ascii=False), encoding="utf-8"
    )
    (data_dir / "youtube_views.json").write_text(
        json.dumps(
            {
                "updated_at_brt": "16/12/2026 12:00 BRT",
                "source_mode": "public_watch",
                "total_videos": 1,
                "videos_with_views": 1,
                "total_views": 1500,
                "avg_views": 1500.0,
                "median_views": 1500.0,
                "top_videos": [
                    {
                        "video_id": "vid00000001",
                        "title": "Echo Dot 5",
                        "youtube_url": "https://youtube.com/shorts/vid00000001",
                        "store": "Amazon",
                        "category_label": "Eletrônicos e Tecnologia",
                        "price": 279.0,
                        "views": 1500,
                    }
                ],
                "by_category": [
                    {
                        "slug": "eletronicos",
                        "category": "Eletrônicos e Tecnologia",
                        "videos": 1,
                        "total_views": 1500,
                        "avg_views": 1500.0,
                    }
                ],
                "by_price_band": [
                    {"band": "R$ 150 a R$ 400", "videos": 1, "total_views": 1500, "avg_views": 1500.0}
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    settings = Settings(site_url="https://achadinhos-ofertas-7316.pages.dev", db_path=tmp_path / "deals.db")
    html_path, payload = build_metrics_dashboard(base_dir=tmp_path, site_dir=tmp_path / "site", settings=settings)
    assert payload["curation"]["youtube"]["total_views"] == 1500
    assert payload["curation"]["clicks"]["total_clicks"] == 23
    dash_html = html_path.read_text(encoding="utf-8")
    assert "Curadoria: O que dá View (YouTube)" in dash_html
    assert "Echo Dot 5" in dash_html


def test_store_priority_keeps_magalu_and_ml_ahead_of_shopee(tmp_path: Path):
    from agent import AffiliateAgent
    from scraper import Deal

    settings = Settings(
        db_path=tmp_path / "deals.db",
        output_dir=tmp_path / "output",
        dry_run=True,
    )
    assert "Shopee" not in settings.paused_stores
    assert settings.store_priority[:2] == ["Magazine Luiza", "Mercado Livre"]
    assert settings.store_priority[-1] == "Shopee"

    agent = AffiliateAgent(settings)
    deals = [
        Deal("d_sh", "Shopee", "Produto Shopee", 50.0, 100.0, 50, "https://shopee.com.br/x"),
        Deal("d_amz", "Amazon", "Produto Amazon", 80.0, 120.0, 33, "https://www.amazon.com.br/dp/B000000001"),
        Deal("d_ml", "Mercado Livre", "Produto ML", 90.0, 150.0, 40, "https://www.mercadolivre.com.br/p/MLB1"),
        Deal("d_mg", "Magazine Luiza", "Produto Magalu", 110.0, 200.0, 45, "https://www.magazineluiza.com.br/p/1"),
    ]
    ordered = agent._prioritize_deals(deals)
    assert [d.source for d in ordered] == ["Magazine Luiza", "Mercado Livre", "Amazon", "Shopee"]

