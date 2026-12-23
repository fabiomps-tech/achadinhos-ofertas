from datetime import datetime, timezone
from unittest import mock

import metrics_cloud as mc


class _Resp:
    def __init__(self, payload=None, text=""):
        self._payload = payload
        self.text = text

    def raise_for_status(self):
        pass

    def json(self):
        return self._payload


def _fake_get(url, params=None, timeout=None, headers=None):
    if url.endswith("/channels"):
        return _Resp({"items": [{"statistics": {"subscriberCount": "5", "viewCount": "7823", "videoCount": "193"},
                                 "contentDetails": {"relatedPlaylists": {"uploads": "UUx"}}}]})
    if url.endswith("/playlistItems"):
        return _Resp({"items": [{"contentDetails": {"videoId": "a"}}, {"contentDetails": {"videoId": "b"}}]})
    if url.endswith("/videos"):
        return _Resp({"items": [
            {"id": "a", "snippet": {"title": "Patinete Atentu", "publishedAt": "2026-12-08"}, "statistics": {"viewCount": "40"}},
            {"id": "b", "snippet": {"title": "Stanley Copo", "publishedAt": "2026-12-12"}, "statistics": {"viewCount": "12", "likeCount": "1"}},
        ]})
    if "t.me/s/" in url:
        html = ('<span class="counter_value">4</span> <span class="counter_type">subscribers</span>'
                + '<span class="tgme_widget_message_views">1</span>' * 3
                + '<span class="tgme_widget_message_views">1.2K</span>')
        return _Resp(text=html)
    raise AssertionError(url)


def test_youtube_collects_channel_and_videos():
    with mock.patch.object(mc.requests, "get", side_effect=_fake_get):
        yt = mc.collect_youtube(api_key=" k \n", channel_id="UC1")
    assert yt["ok"] and yt["total_views"] == 7823 and yt["subscribers"] == 5
    assert [v["views"] for v in yt["videos"]] == [40, 12]


def test_youtube_without_key_is_reported_not_raised():
    assert mc.collect_youtube(api_key="", channel_id="UC1")["ok"] is False


def test_telegram_parses_public_page():
    with mock.patch.object(mc.requests, "get", side_effect=_fake_get):
        tg = mc.collect_telegram("https://t.me/achadinhos_ofertas_br_7316")
    assert tg["ok"] and tg["subscribers"] == 4 and tg["views_recent_posts"] == 1203 and tg["posts_read"] == 4


def test_telegram_private_invite_has_no_public_page():
    assert mc.collect_telegram("https://t.me/joinchat/AAAA")["ok"] is False


def test_deltas_and_history(tmp_path):
    prev = {"date": "2026-12-11", "youtube": {"ok": True, "videos": [{"id": "a", "views": 30}]}}
    cur = {"videos": [{"id": "a", "title": "x", "views": 40}, {"id": "b", "title": "y", "views": 12}]}
    d = mc.youtube_deltas(cur, prev)
    assert [(v["id"], v["gained"], v["is_new"]) for v in d] == [("b", 12, True), ("a", 10, False)]
    path = tmp_path / "h.json"
    h = mc.save_history(path, [prev], {"date": "2026-12-12", "youtube": {"ok": False}})
    h = mc.save_history(path, h, {"date": "2026-12-12", "youtube": {"ok": True}})
    assert [x["date"] for x in mc.load_history(path)] == ["2026-12-11", "2026-12-12"]
    assert mc.previous_snapshot(h, "2026-12-12")["date"] == "2026-12-11"


def test_store_lookup():
    assert mc.store_of("Stanley Copo", {"stanley copo": "Amazon"}) == "Amazon"
    assert mc.store_of("Outro", {}) == "?"


def test_store_lookup_with_youtube_suffix():
    db = {"Barra Fixa de Parede Pull-up Completa Uso Interno e Externo": "Mercado Livre"}
    assert mc.store_of("Barra Fixa de Parede Pull-up Completa Uso Interno e Externo Pr por R$ 89,90", db) == "Mercado Livre"


def test_tiktok_ready_filters_last_24h():
    now = datetime(2026, 12, 12, 12, tzinfo=timezone.utc)
    idx = {"tiktok_prontos/a.mp4": "2026-12-12T09:00:00+00:00", "tiktok_prontos/a.txt": "2026-12-12T09:00:00+00:00",
           "tiktok_prontos/old.mp4": "2026-12-10T09:00:00+00:00", "shorts/x.mp4": "2026-12-12T09:00:00+00:00"}
    resp = _Resp(idx); resp.status_code = 200
    with mock.patch.object(mc.requests, "get", return_value=resp):
        r = mc.tiktok_ready("o/r", now)
    assert [v["name"] for v in r] == ["a.mp4"] and r[0]["caption"].endswith("a.txt")


def test_vitrine_parses_cloudflare_graphql():
    payload = {"data": {"viewer": {"accounts": [{
        "total": [{"count": 120, "sum": {"visits": 45}}],
        "pages": [{"count": 60, "dimensions": {"requestPath": "/"}}, {"count": 9, "dimensions": {"requestPath": "/oferta/stanley/"}}],
        "refs": [{"count": 30, "dimensions": {"refererHost": ""}}, {"count": 8, "dimensions": {"refererHost": "www.tiktok.com"}}],
    }]}}}
    with mock.patch.object(mc.requests, "post", return_value=_Resp(payload)):
        v = mc.collect_vitrine(datetime(2026, 12, 12, tzinfo=timezone.utc), token="t", account="a", site_tag="s")
    assert v["ok"] and v["visits"] == 45 and v["pageviews"] == 120
    assert v["referrers"][0] == ("(direto/app)", 30)


def test_vitrine_without_setup_is_reported():
    assert mc.collect_vitrine(datetime(2026, 12, 12, tzinfo=timezone.utc), token="t", account="a", site_tag="")["ok"] is False


def test_vitrine_falls_back_to_request_host_when_site_tag_returns_zero():
    empty = _Resp({"data": {"viewer": {"accounts": [{"total": [], "pages": [], "refs": []}]}}})
    empty.status_code = 200
    by_host = _Resp({"data": {"viewer": {"accounts": [{
        "total": [{"count": 25, "sum": {"visits": 18}}],
        "pages": [{"count": 15, "dimensions": {"requestPath": "/"}}],
        "refs": [{"count": 10, "dimensions": {"refererHost": ""}}],
    }]}}})
    by_host.status_code = 200
    with mock.patch.object(mc.requests, "post", side_effect=[empty, by_host]):
        v = mc.collect_vitrine(
            datetime(2026, 12, 22, tzinfo=timezone.utc),
            token="t",
            account="a",
            site_tag="old_tag",
            site_host="https://vitrineachadinhos.pages.dev",
        )
    assert v["ok"] and v["visits"] == 18 and v["pageviews"] == 25


def test_voice_script_and_ab():
    import voice_script as vs
    from scraper import Deal
    d = Deal(deal_id="queue_abc_296", source="Mercado Livre", title="Lavadora de Alta Pressão Kärcher Compacta 1500 PSI 1400W",
             price=299.0, original_price=550.0, discount_percent=45, url="u")
    txt = vs.build_script(d)
    assert "De 550 por 299 reais no Mercado Livre!" in txt
    assert "Procure o 297 no link na bio" in txt and "Lava carro" in txt
    assert vs.spoken_name("Stanley Copo Quencher Rose Quartz 1,18L Original") == "Stanley Copo Quencher Rose Quartz"
    assert vs.store_phrase("Amazon") == "na Amazon"
    assert vs.voice_for("queue_abc_296") in vs.VOICES.values()
    vids = [{"title": "Lavadora de Alta Pressão Kärcher Compacta 1500 PSI por R$ 299", "published_at": "2026-12-13T10:00:00Z", "views": 40},
            {"title": "Velho", "published_at": "2026-12-01T10:00:00Z", "views": 999}]
    ab = mc.voice_ab_summary(vids, {"Lavadora de Alta Pressão Kärcher Compacta 1500 PSI 1400W": "queue_abc_296"})
    assert sum(len(x) for x in ab.values()) == 1
