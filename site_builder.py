"""Gerador de SEO Programático (home + páginas de categorias + páginas individuais + sitemap.xml)."""

from __future__ import annotations

import html
import json
import re
import shutil
import unicodedata
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from scraper import achadinho_num

BRT = ZoneInfo("America/Sao_Paulo")

from affiliate import AffiliateConverter
from config import Settings
from copywriter import format_brl

CATEGORY_RULES: list[tuple[str, str, tuple[str, ...]]] = [
    (
        "games",
        "Games e Consoles",
        ("ps5", "playstation", "dualsense", "xbox", "nintendo", "controle", "gamer", "jogo", "headset"),
    ),
    (
        "eletronicos",
        "Eletrônicos e Tecnologia",
        (
            "celular",
            "smartphone",
            "motorola",
            "samsung",
            "iphone",
            "fone",
            "bluetooth",
            "smartwatch",
            "relogio",
            "garmin",
            "notebook",
            "ssd",
            "monitor",
            "echo",
            "alexa",
            "kindle",
            "tv",
            "tablet",
            "pen drive",
            "pendrive",
            "carregador",
            "cabo",
            "power bank",
            "caixa de som",
        ),
    ),
    (
        "casa",
        "Casa, Cozinha e Ferramentas",
        (
            "airfryer",
            "air fryer",
            "fritadeira",
            "ventilador",
            "cafeteira",
            "ferramenta",
            "sparta",
            "furadeira",
            "parafusadeira",
            "aspirador",
            "panela",
            "cozinha",
            "liquidificador",
            "pote",
            "marmita",
            "garrafa",
            "luminaria",
            "organizador",
            "escova eletrica",
            "balanca",
            "chaves",
        ),
    ),
]


def slugify(text: str, max_len: int = 64) -> str:
    normalized = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    cleaned = re.sub(r"[^a-zA-Z0-9]+", "-", normalized.lower()).strip("-")
    return (cleaned[:max_len].strip("-")) or "oferta"


def classify_category(title: str) -> tuple[str, str]:
    norm = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode("ascii").lower()
    for slug, label, keywords in CATEGORY_RULES:
        if any(kw in norm for kw in keywords):
            return slug, label
    return "ofertas-gerais", "Ofertas em Destaque"


BASE_CSS = """
:root { --bg:#0f172a; --card:#1e293b; --text:#f8fafc; --muted:#94a3b8; --accent:#22c55e; --tg:#229ed9; --border:#334155; }
* { box-sizing:border-box; margin:0; padding:0; }
body { font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif; background:var(--bg); color:var(--text); line-height:1.55; }
a { color:inherit; }
header { text-align:center; padding:2.2rem 1rem 1.25rem; max-width:1040px; margin:0 auto; }
header h1, .brand-title { font-size:2rem; font-weight:800; margin-bottom:.45rem; }
header p { color:var(--muted); margin-bottom:1.1rem; }
.cta-bar { display:flex; gap:.75rem; justify-content:center; flex-wrap:wrap; margin-bottom:1.25rem; }
.tg-btn { background:var(--tg); color:#fff; text-decoration:none; padding:.75rem 1.3rem; border-radius:999px; font-weight:700; display:inline-block; }
.nav-cats { display:flex; gap:.5rem; justify-content:center; flex-wrap:wrap; margin:0 auto 1.25rem; max-width:960px; padding:0 1rem; }
.cat-pill { background:var(--card); border:1px solid var(--border); color:var(--text); text-decoration:none; padding:.45rem .9rem; border-radius:999px; font-size:.9rem; font-weight:600; cursor:pointer; }
.cat-pill:hover, .cat-pill.active { border-color:var(--accent); color:var(--accent); }
.cat-banner { max-width:960px; margin:0 auto 1.25rem; background:linear-gradient(90deg,#1e293b,#0f172a); border:1px solid #22c55e; border-radius:14px; padding:.85rem 1.1rem; text-align:center; font-size:.95rem; }
.cat-banner a { color:#38bdf8; font-weight:700; text-decoration:none; }
.cat-banner a:hover { text-decoration:underline; }
.search-box { max-width:520px; margin:0 auto 1rem; }
.search-box input { width:100%; padding:.8rem 1rem; border-radius:12px; border:1px solid var(--border); background:#0b1220; color:#fff; font-size:1rem; }
.controls-bar { max-width:960px; margin:0 auto 1.25rem; padding:0 1rem; display:flex; gap:.6rem; justify-content:center; align-items:center; flex-wrap:wrap; }
.controls-bar select { background:var(--card); color:var(--text); border:1px solid var(--border); border-radius:999px; padding:.45rem .95rem; font-size:.9rem; font-weight:600; }
main { max-width:1080px; margin:1.5rem auto 4.5rem; padding:0 1rem; }
.grid { display:grid; grid-template-columns:repeat(auto-fill,minmax(270px,1fr)); gap:1rem; }
.card { background:var(--card); border:1px solid var(--border); border-radius:16px; padding:1.25rem; display:flex; flex-direction:column; gap:.75rem; }
.card-top { display:flex; justify-content:space-between; align-items:center; font-size:.85rem; }
.thumb { width:100%; height:180px; object-fit:contain; background:#fff; border-radius:10px; padding:.5rem; }
.detail-thumb { width:100%; max-height:300px; object-fit:contain; background:#fff; border-radius:12px; padding:.75rem; margin-bottom:1rem; }
.store { color:var(--muted); font-weight:600; }
.badge { background:#dc2626; color:#fff; padding:.2rem .55rem; border-radius:999px; font-weight:700; font-size:.78rem; }
.badge-video { background:#7c3aed; }
.num { background:#facc15; color:#0f172a; font-weight:800; border-radius:6px; padding:.05rem .35rem; margin-right:.35rem; }
.badges { display:flex; gap:.35rem; align-items:center; flex-wrap:wrap; justify-content:flex-end; }
.video-spotlight { margin-bottom:2rem; padding:1.15rem; border-radius:18px; background:linear-gradient(135deg,rgba(124,58,237,.16),rgba(34,197,94,.08)); border:1px solid #7c3aed; }
.video-spotlight h2.spotlight-title { font-size:1.2rem; margin-bottom:.85rem; color:#f8fafc; }
.amazon-spotlight { margin-bottom:2rem; padding:1.15rem; border-radius:18px; background:linear-gradient(135deg,rgba(245,158,11,.14),rgba(15,23,42,.4)); border:1px solid #f59e0b; }
.amazon-spotlight h2.spotlight-title { font-size:1.2rem; margin-bottom:.85rem; color:#fde68a; }
.christmas-spotlight { margin-bottom:2rem; padding:1.15rem; border-radius:18px; background:linear-gradient(135deg,rgba(220,38,38,.16),rgba(22,163,74,.14)); border:1px solid #ef4444; }
.christmas-spotlight h2.spotlight-title { font-size:1.2rem; margin-bottom:.85rem; color:#fecaca; }
.card h2 { font-size:1.05rem; flex:1; }
.card h2 a { text-decoration:none; }
.card h2 a:hover { text-decoration:underline; }
.old-price { color:var(--muted); text-decoration:line-through; font-size:.9rem; display:block; }
.price { color:var(--accent); font-size:1.4rem; font-weight:800; }
.btn { background:var(--accent); color:#052e16; text-align:center; text-decoration:none; padding:.75rem 1rem; border-radius:10px; font-weight:800; display:block; }
.btn-sec { background:#334155; color:#fff; text-align:center; text-decoration:none; padding:.6rem .9rem; border-radius:10px; font-weight:600; font-size:.9rem; display:block; }
.detail-box { background:var(--card); border:1px solid var(--border); border-radius:18px; padding:1.75rem; max-width:760px; margin:0 auto 2rem; }
.detail-box h1 { font-size:1.55rem; margin-bottom:1rem; line-height:1.3; }
.breadcrumb { font-size:.88rem; color:var(--muted); margin-bottom:1rem; }
.breadcrumb a { color:var(--muted); text-decoration:none; }
.breadcrumb a:hover { text-decoration:underline; }
.section-title { font-size:1.25rem; margin:2rem 0 1rem; }
.empty { text-align:center; padding:2rem; background:var(--card); border-radius:16px; }
footer { text-align:center; color:var(--muted); font-size:.85rem; padding:1.5rem 1rem 5.5rem; border-top:1px solid #1e293b; }
.sticky-cta { position:fixed; left:0; right:0; bottom:0; background:rgba(15,23,42,.96); border-top:1px solid var(--border); padding:.7rem 1rem; display:none; align-items:center; justify-content:space-between; gap:.75rem; z-index:99; backdrop-filter:blur(8px); }
.sticky-cta .sticky-price { color:var(--accent); font-weight:800; font-size:1.15rem; white-space:nowrap; }
.sticky-cta .btn { flex:1; padding:.7rem 1rem; }
@media (max-width: 768px) { .sticky-cta { display:flex; } }
.head-note { font-size:.8rem; }
.main-top { margin-top:0; margin-bottom:0; }
.follow-box { max-width:960px; margin:0 auto 2rem; padding:0 1rem; text-align:center; }
@media (max-width: 600px) {
  header.home-head { padding:1rem .8rem .4rem; }
  header.home-head h1 { font-size:1.3rem; margin-bottom:.2rem; }
  .head-note { margin-bottom:.6rem; font-size:.72rem; }
  .search-box { margin-bottom:.4rem; }
  .nav-cats, .controls-bar { flex-wrap:nowrap; overflow-x:auto; justify-content:flex-start; -webkit-overflow-scrolling:touch; scrollbar-width:none; }
  .nav-cats .cat-pill, .controls-bar .cat-pill, .controls-bar select { flex:0 0 auto; }
  main { padding:0 .6rem; margin-top:.8rem; }
  .video-spotlight, .amazon-spotlight, .christmas-spotlight { padding:.7rem; margin-bottom:1.2rem; }
  .grid { grid-template-columns:1fr 1fr; gap:.55rem; }
  .card { padding:.55rem; gap:.35rem; border-radius:12px; }
  .card-top { font-size:.68rem; flex-wrap:wrap; gap:.2rem; }
  .badge { font-size:.66rem; padding:.12rem .4rem; }
  .badge-video { display:none; }
  .thumb { height:120px; padding:.25rem; }
  .card h2 { font-size:.82rem; line-height:1.25; display:-webkit-box; -webkit-line-clamp:3; -webkit-box-orient:vertical; overflow:hidden; }
  .old-price { font-size:.72rem; }
  .price { font-size:1.08rem; }
  .btn { padding:.5rem .3rem; font-size:.8rem; border-radius:8px; }
  .btn-sec { display:none; }
}
"""


class SiteBuilder:
    # Links por rede: /tk = perfil do TikTok, /tg = canal do Telegram, /wa = grupo do WhatsApp.
    ORIGIN_PATHS = ("tk", "tg", "wa")

    def __init__(self, settings: Settings, site_dir: Path | None = None) -> None:
        self.settings = settings
        self.site_dir = site_dir or (settings.db_path.parent / "site")
        self.base_url = settings.site_url.rstrip("/")
        self.converter = AffiliateConverter(settings)
        self.default_og_image = f"{self.base_url}/logo_canal.jpg"

    def _verification_meta(self) -> str:
        # Aceita vários códigos separados por vírgula (uma meta por conta Google).
        codes = [c.strip() for c in self.settings.google_site_verification.split(",") if c.strip()]
        return "".join(
            f'  <meta name="google-site-verification" content="{html.escape(code)}">\n' for code in codes
        )

    def _analytics_head_html(self) -> str:
        mid = (self.settings.ga4_measurement_id or "").strip()
        if not mid:
            return ""
        mid_safe = html.escape(mid)
        return (
            f'  <script async src="https://www.googletagmanager.com/gtag/js?id={mid_safe}"></script>\n'
            "  <script>\n"
            "    window.dataLayer = window.dataLayer || [];\n"
            "    function gtag(){dataLayer.push(arguments);}\n"
            "    gtag('js', new Date());\n"
            f"    gtag('config', {json.dumps(mid)});\n"
            "  </script>\n"
        )

    def _click_tracker_script(self) -> str:
        endpoint = (self.settings.click_tracker_url or "").strip()
        track_url = f"{endpoint}/track" if endpoint and not endpoint.endswith("/track") else endpoint
        return (
            "  <script>\n"
            "  (function() {\n"
            f"    var TRACK_URL = {json.dumps(track_url)};\n"
            "    // Rede de origem da visita, lembrada só enquanto a aba está aberta.\n"
            "    function origemVisita() {\n"
            "      var redes = {tk: 'tiktok', tg: 'telegram', wa: 'whatsapp'};\n"
            "      var m = window.location.pathname.match(/^\\/(tk|tg|wa)\\/?$/);\n"
            "      var o = m ? redes[m[1]] : '';\n"
            "      try { if (!o) o = sessionStorage.getItem('origem') || ''; } catch (e) {}\n"
            "      if (!o && document.referrer) {\n"
            "        try {\n"
            "          var h = new URL(document.referrer).hostname.replace(/^www\\./, '');\n"
            "          if (h && h !== window.location.hostname) {\n"
            "            var c = h.match(/(tiktok|telegram|whatsapp|youtube|google|instagram|facebook)/);\n"
            "            o = c ? c[1] : h.slice(0, 40);\n"
            "          }\n"
            "        } catch (e) {}\n"
            "      }\n"
            "      try { if (o) sessionStorage.setItem('origem', o); } catch (e) {}\n"
            "      return o || 'direto';\n"
            "    }\n"
            "    var ORIGEM = origemVisita();\n"
            "    document.addEventListener('click', function(ev) {\n"
            "      var el = ev.target && ev.target.closest ? ev.target.closest('[data-track-click]') : null;\n"
            "      if (!el) return;\n"
            "      var payload = {\n"
            "        deal_id: el.getAttribute('data-deal-id') || '',\n"
            "        slug: el.getAttribute('data-deal-slug') || '',\n"
            "        title: el.getAttribute('data-deal-title') || '',\n"
            "        store: el.getAttribute('data-deal-store') || '',\n"
            "        category: el.getAttribute('data-deal-cat') || '',\n"
            "        price: Number(el.getAttribute('data-deal-price') || 0),\n"
            "        location: el.getAttribute('data-cta-loc') || 'card',\n"
            "        page_path: window.location.pathname || '/',\n"
            "        origem: ORIGEM,\n"
            "        ts: new Date().toISOString()\n"
            "      };\n"
            "      if (typeof window.gtag === 'function') {\n"
            "        try {\n"
            "          window.gtag('event', 'deal_click', {\n"
            "            deal_id: payload.deal_id,\n"
            "            deal_slug: payload.slug,\n"
            "            deal_title: payload.title,\n"
            "            store: payload.store,\n"
            "            category: payload.category,\n"
            "            value: payload.price,\n"
            "            currency: 'BRL',\n"
            "            cta_location: payload.location\n"
            "          });\n"
            "        } catch (e) {}\n"
            "      }\n"
            "      if (TRACK_URL) {\n"
            "        var body = JSON.stringify(payload);\n"
            "        try {\n"
            "          if (navigator.sendBeacon) {\n"
            "            navigator.sendBeacon(TRACK_URL, new Blob([body], {type: 'text/plain'}));\n"
            "          } else {\n"
            "            fetch(TRACK_URL, {method: 'POST', headers: {'Content-Type': 'text/plain'}, body: body, keepalive: true, mode: 'cors'}).catch(function(){});\n"
            "          }\n"
            "        } catch (e) {}\n"
            "      }\n"
            "    }, {passive: true});\n"
            "  })();\n"
            "  </script>"
        )

    @staticmethod
    def _track_attrs(deal: dict, cta_loc: str) -> str:
        deal_id = html.escape(str(deal.get("deal_id") or deal.get("slug") or ""))
        slug = html.escape(str(deal.get("slug") or ""))
        title = html.escape(str(deal.get("title") or "")[:140])
        store = html.escape(str(deal.get("source") or "Loja"))
        cat = html.escape(str(deal.get("cat_label") or deal.get("cat_slug") or "Ofertas em Destaque"))
        price = float(deal.get("price") or 0)
        return (
            f'data-track-click="1" data-deal-id="{deal_id}" data-deal-slug="{slug}" '
            f'data-deal-title="{title}" data-deal-store="{store}" data-deal-cat="{cat}" '
            f'data-deal-price="{price:.2f}" data-cta-loc="{html.escape(cta_loc)}"'
        )

    def _resolve_site_image(self, image_url: str) -> str:
        raw = str(image_url or "").strip()
        if not raw:
            return ""
        if raw.startswith("http"):
            return raw
        norm = raw.replace("\\", "/")
        if norm.startswith("/img/produtos/"):
            return norm
        if norm.startswith("img/produtos/"):
            return f"/{norm}"
        if "assets/produtos/" in norm:
            return f"/img/produtos/{Path(norm).name}"
        if Path(raw).is_file():
            return f"/img/produtos/{Path(raw).name}"
        return ""

    def _copy_product_images(self) -> None:
        src_dir = Path(__file__).resolve().parent / "assets" / "produtos"
        if not src_dir.is_dir():
            return
        dst_dir = self.site_dir / "img" / "produtos"
        dst_dir.mkdir(parents=True, exist_ok=True)
        for item in src_dir.iterdir():
            if item.is_file():
                shutil.copy2(item, dst_dir / item.name)

    def _social_meta(self, title: str, description: str, url: str, image_url: str = "", og_type: str = "website") -> str:
        raw_img = image_url.strip() if image_url else ""
        if raw_img.startswith("http"):
            img = raw_img
        elif raw_img.startswith("/"):
            img = f"{self.base_url}{raw_img}"
        else:
            img = self.default_og_image
        t_safe = html.escape(title)
        d_safe = html.escape(description)
        u_safe = html.escape(url)
        i_safe = html.escape(img)
        return (
            f'  <meta property="og:type" content="{og_type}">\n'
            f'  <meta property="og:title" content="{t_safe}">\n'
            f'  <meta property="og:description" content="{d_safe}">\n'
            f'  <meta property="og:url" content="{u_safe}">\n'
            f'  <meta property="og:image" content="{i_safe}">\n'
            f'  <meta name="twitter:card" content="summary_large_image">\n'
            f'  <meta name="twitter:title" content="{t_safe}">\n'
            f'  <meta name="twitter:description" content="{d_safe}">\n'
            f'  <meta name="twitter:image" content="{i_safe}">\n'
        )

    def _amazon_coupons_button_html(self) -> str:
        conv = self.converter.convert("https://www.amazon.com.br/cupons", channel="site")
        if not conv.monetized:
            return ""
        url = html.escape(conv.affiliate_url)
        return (
            f'<a class="tg-btn" style="background:#f59e0b;color:#0f172a" href="{url}" '
            'target="_blank" rel="nofollow sponsored noopener">🎟️ Cupons Ativos na Amazon</a>'
        )

    def _whatsapp_buttons_html(self) -> str:
        btns: list[str] = []
        if self.settings.whatsapp_channel_link:
            wa_ch = html.escape(self.settings.whatsapp_channel_link)
            btns.append(
                f'<a class="tg-btn" style="background:#16a34a" href="{wa_ch}" target="_blank" rel="noopener">'
                "💬 Canal no WhatsApp</a>"
            )
        if self.settings.whatsapp_group_link:
            wa_gr = html.escape(self.settings.whatsapp_group_link)
            btns.append(
                f'<a class="tg-btn" style="background:#15803d" href="{wa_gr}" target="_blank" rel="noopener">'
                "👥 Grupo no WhatsApp</a>"
            )
        return "\n      ".join(btns)

    def _top_community_buttons_html(self) -> str:
        """Renderiza os 2 botões principais no topo da vitrine: Grupo do WhatsApp e Telegram."""
        btns: list[str] = []
        wa_link = (self.settings.whatsapp_group_link or self.settings.whatsapp_channel_link or "").strip()
        if wa_link:
            btns.append(
                f'<a class="tg-btn" style="background:#16a34a" href="{html.escape(wa_link)}" target="_blank" rel="noopener">'
                "👥 Entrar no Grupo do WhatsApp</a>"
            )
        tg_link = (self.settings.channel_invite_link or "").strip()
        if tg_link:
            btns.append(
                f'<a class="tg-btn" href="{html.escape(tg_link)}" target="_blank" rel="noopener">'
                "📢 Entrar no Telegram</a>"
            )
        if not btns:
            return ""
        return '<div class="cta-bar" aria-label="Entrar nas comunidades">\n      ' + "\n      ".join(btns) + "\n    </div>"

    def _enrich_deals(self, deals: list[dict]) -> list[dict]:
        enriched: list[dict] = []
        used_slugs: set[str] = set()
        for idx, d in enumerate(deals):
            title = str(d.get("title", "Oferta")).strip()
            base_slug = slugify(title)
            slug = base_slug
            if slug in used_slugs:
                slug = f"{base_slug}-{idx + 1}"
            used_slugs.add(slug)
            cat_slug, cat_label = classify_category(title)

            raw_url = str(d.get("url") or d.get("affiliate_url") or "#")
            aff_url = str(d.get("affiliate_url") or raw_url)
            if raw_url.startswith("http"):
                conv = self.converter.convert(raw_url, channel="site")
                if conv.monetized:
                    aff_url = conv.affiliate_url

            enriched.append(
                {
                    **d,
                    "title": title,
                    "slug": slug,
                    "page_path": f"/ofertas/{slug}/",
                    "cat_slug": cat_slug,
                    "cat_label": cat_label,
                    "affiliate_url": aff_url,
                    "image_url": self._resolve_site_image(str(d.get("image_url") or "")),
                    "order_idx": idx,
                }
            )
        return enriched

    @staticmethod
    def _store_cta(source: str) -> str:
        s = (source or "").lower()
        if "amazon" in s:
            return "Ver na Amazon"
        if "mercado" in s:
            return "Ver no Mercado Livre"
        if "shopee" in s:
            return "Ver na Shopee"
        if "magazine" in s or "magalu" in s:
            return "Ver na Magalu"
        if "netshoes" in s:
            return "Ver na Netshoes"
        return "Ver oferta na loja"

    @staticmethod
    def _render_card(d: dict) -> str:
        title = html.escape(d["title"])
        source_raw = str(d.get("source", "Loja"))
        source = html.escape(source_raw)
        aff_url = html.escape(str(d.get("affiliate_url", "#")))
        page_path = html.escape(d["page_path"])
        price = float(d.get("price") or 0)
        orig = d.get("original_price")
        discount = int(d.get("discount_percent") or 0)
        order_idx = int(d.get("order_idx") or 0)

        badge = f'<span class="badge">-{discount}% OFF</span>' if discount > 0 else ""
        num = achadinho_num(str(d.get("deal_id") or ""))
        num_html = f'<span class="num">nº {num}</span>' if num else ""
        search_key = f"{title.lower()} nº {num} n{num} #{num} {num}" if num else title.lower()
        video_badge = '<span class="badge badge-video">🎬 Visto no Vídeo</span>' if d.get("featured_video") else ""
        badges_html = f'<div class="badges">{video_badge}{badge}</div>' if (video_badge or badge) else ""
        old_price_html = (
            f'<span class="old-price">{format_brl(float(orig))}</span>'
            if orig and float(orig) > price > 0
            else ""
        )
        price_html = format_brl(price) if price > 0 else "Ver preço atualizado"
        img_url = str(d.get("image_url") or "").strip()
        img_html = (
            f'<a href="{page_path}"><img class="thumb" src="{html.escape(img_url)}" alt="{title}" loading="lazy" referrerpolicy="no-referrer"></a>'
            if img_url.startswith(("http", "/"))
            else ""
        )

        return f"""
        <article class="card" data-title="{search_key}" data-store="{html.escape(source_raw.lower())}" data-discount="{discount}" data-price="{price:.2f}" data-order="{order_idx}">
          <div class="card-top">
            <span class="store">{num_html}{source}</span>
            {badges_html}
          </div>
          {img_html}
          <h2><a href="{page_path}">{title}</a></h2>
          <div class="pricing">
            {old_price_html}
            <div class="price">{price_html}</div>
          </div>
          <a class="btn" href="{aff_url}" target="_blank" rel="nofollow sponsored noopener" {SiteBuilder._track_attrs(d, "card")}>
            🛒 {SiteBuilder._store_cta(source_raw)}
          </a>
          <a class="btn-sec" href="{page_path}">Ver detalhes do desconto</a>
        </article>
        """

    def _render_category_nav(self, categories: dict[str, tuple[str, list[dict]]]) -> str:
        pills = ['<a class="cat-pill" href="/">🔥 Todas as Ofertas</a>']
        for slug, (label, items) in categories.items():
            pills.append(
                f'<a class="cat-pill" href="/categoria/{slug}/">{html.escape(label)} ({len(items)})</a>'
            )
        return '<nav class="nav-cats" aria-label="Categorias">' + "".join(pills) + "</nav>"

    def _write_offer_page(self, deal: dict, all_deals: list[dict], updated_at: str) -> str:
        title = html.escape(deal["title"])
        source = html.escape(str(deal.get("source", "Loja")))
        aff_url = html.escape(str(deal.get("affiliate_url", "#")))
        invite = html.escape(self.settings.channel_invite_link)
        canonical = f"{self.base_url}{deal['page_path']}"
        price = float(deal.get("price") or 0)
        orig = deal.get("original_price")
        discount = int(deal.get("discount_percent") or 0)

        price_str = format_brl(price) if price > 0 else "preço promocional"
        desc_text = (
            f"{deal['title']} em promoção por {price_str}"
            + (f" (-{discount}% OFF)" if discount > 0 else "")
            + f" na {deal.get('source', 'loja oficial')}. Oferta verificada na Amazon, Mercado Livre e Shopee."
        )
        desc_safe = html.escape(desc_text)

        schema_data: list[dict] = [
            {
                "@context": "https://schema.org",
                "@type": "BreadcrumbList",
                "itemListElement": [
                    {"@type": "ListItem", "position": 1, "name": "Ofertas", "item": f"{self.base_url}/"},
                    {
                        "@type": "ListItem",
                        "position": 2,
                        "name": deal["cat_label"],
                        "item": f"{self.base_url}/categoria/{deal['cat_slug']}/",
                    },
                    {"@type": "ListItem", "position": 3, "name": deal["title"], "item": canonical},
                ],
            }
        ]
        if price > 0:
            product_schema: dict = {
                "@context": "https://schema.org",
                "@type": "Product",
                "name": deal["title"],
                "category": deal["cat_label"],
                "offers": {
                    "@type": "Offer",
                    "priceCurrency": "BRL",
                    "price": f"{price:.2f}",
                    "url": canonical,
                    "availability": "https://schema.org/InStock",
                    "seller": {"@type": "Organization", "name": deal.get("source", "Parceiro")},
                },
            }
            img_schema = str(deal.get("image_url") or "").strip()
            if img_schema.startswith("http"):
                product_schema["image"] = img_schema
            elif img_schema.startswith("/"):
                product_schema["image"] = f"{self.base_url}{img_schema}"
            schema_data.append(product_schema)

        img_url = str(deal.get("image_url") or "").strip()
        detail_img_html = (
            f'<img class="detail-thumb" src="{html.escape(img_url)}" alt="{title}" referrerpolicy="no-referrer">'
            if img_url.startswith(("http", "/"))
            else ""
        )

        # Prioriza ofertas relacionadas da mesma categoria antes de completar com outras
        same_cat = [d for d in all_deals if d["slug"] != deal["slug"] and d["cat_slug"] == deal["cat_slug"]]
        other_cat = [d for d in all_deals if d["slug"] != deal["slug"] and d["cat_slug"] != deal["cat_slug"]]
        related = (same_cat + other_cat)[:3]
        related_html = (
            '<h2 class="section-title">Outras ofertas em alta hoje</h2><div class="grid">'
            + "".join(self._render_card(r) for r in related)
            + "</div>"
            if related
            else ""
        )

        old_html = (
            f'<span class="old-price">De: {format_brl(float(orig))}</span>'
            if orig and float(orig) > price > 0
            else ""
        )
        savings_html = (
            f"<p style='color:#94a3b8;margin:.4rem 0 1rem'>Economia estimada de <strong>{format_brl(float(orig) - price)}</strong> (-{discount}% OFF).</p>"
            if orig and float(orig) > price > 0
            else ""
        )

        social_meta = self._social_meta(
            title=f"{deal['title']} — {price_str}",
            description=desc_text,
            url=canonical,
            image_url=img_url,
            og_type="product",
        )

        page_html = f"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{title} em Promoção{f' (-{discount}% OFF)' if discount > 0 else ''} — Achadinhos e Ofertas</title>
  <meta name="description" content="{desc_safe}">
  <link rel="canonical" href="{html.escape(canonical)}">
{social_meta}{self._verification_meta()}{self._analytics_head_html()}  <script type="application/ld+json">{json.dumps(schema_data, ensure_ascii=False)}</script>
  <style>{BASE_CSS}</style>
</head>
<body>
  <header>
    <p class="brand-title">🔥 Achadinhos e Ofertas Relâmpago</p>
    <div class="cta-bar">
      <a class="tg-btn" href="{invite}" target="_blank" rel="noopener">📢 Canal no Telegram</a>
      {self._whatsapp_buttons_html()}
      <a class="tg-btn" style="background:#334155" href="/">⬅ Ver Todas as Ofertas</a>
    </div>
  </header>
  <main>
    <article class="detail-box">
      <div class="breadcrumb">
        <a href="/">Início</a> ›
        <a href="/categoria/{deal['cat_slug']}/">{html.escape(deal['cat_label'])}</a> ›
        <span>{title}</span>
      </div>
      <div class="card-top" style="margin-bottom:.75rem">
        <span class="store">🏬 Loja: {source}</span>
        {f'<span class="badge">-{discount}% OFF</span>' if discount > 0 else ''}
      </div>
      <h1>{title}</h1>
      {detail_img_html}
      {old_html}
      <div class="price" style="font-size:2rem;margin:.25rem 0">{price_str}</div>
      {savings_html}
      <a class="btn" style="font-size:1.1rem;padding:1rem" href="{aff_url}" target="_blank" rel="nofollow sponsored noopener" {self._track_attrs(deal, "detail")}>
        🛒 Ir para a Oferta na {source}
      </a>
      <p style="color:#94a3b8;font-size:.9rem;margin-top:1rem">
        ⚡ Oferta monitorada em {updated_at}. Preços e estoques podem mudar a qualquer momento na loja parceira.
        Quer receber alertas parecidos assim que o preço cair?
        <a href="{invite}" style="color:#38bdf8;font-weight:700" target="_blank" rel="noopener">Entre grátis no nosso canal do Telegram</a>.
      </p>
    </article>
    {related_html}
  </main>
  <div class="sticky-cta" aria-label="Compra rápida">
    <span class="sticky-price">{price_str}</span>
    <a class="btn" href="{aff_url}" target="_blank" rel="nofollow sponsored noopener" {self._track_attrs(deal, "sticky")}>🛒 Comprar na {source}</a>
  </div>
  <footer>
    Links de afiliado: ao comprar pelos links acima, o canal pode receber uma comissão sem custo extra para você.{self.LEGAL_FOOTER}
  </footer>
{self._click_tracker_script()}
</body>
</html>
"""
        out_dir = self.site_dir / "ofertas" / deal["slug"]
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "index.html").write_text(page_html, encoding="utf-8")
        return canonical

    def _write_category_page(
        self,
        cat_slug: str,
        cat_label: str,
        cat_deals: list[dict],
        categories: dict[str, tuple[str, list[dict]]],
        updated_at: str,
    ) -> str:
        invite = html.escape(self.settings.channel_invite_link)
        canonical = f"{self.base_url}/categoria/{cat_slug}/"
        label_safe = html.escape(cat_label)
        cards = "".join(self._render_card(d) for d in cat_deals)
        cat_title = f"Ofertas de {cat_label} em Promoção — Amazon, Mercado Livre e Shopee"
        cat_desc = f"Melhores promoções e descontos reais em {cat_label} na Amazon, Mercado Livre e Shopee. Atualizado em {updated_at}."
        social_meta = self._social_meta(cat_title, cat_desc, canonical, og_type="website")

        page_html = f"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{html.escape(cat_title)}</title>
  <meta name="description" content="{html.escape(cat_desc)}">
  <link rel="canonical" href="{html.escape(canonical)}">
{social_meta}{self._verification_meta()}{self._analytics_head_html()}  <style>{BASE_CSS}</style>
</head>
<body>
  <header>
    <h1>🔥 Ofertas de {label_safe}</h1>
    <p>Descontos verificados na Amazon, Mercado Livre e Shopee • Atualizado em {updated_at}</p>
    <div class="cta-bar">
      <a class="tg-btn" href="{invite}" target="_blank" rel="noopener">📢 Receber no Telegram (Grátis)</a>
      {self._whatsapp_buttons_html()}
      <a class="tg-btn" style="background:#334155" href="https://t.me/agente_ofertas_br_bot" target="_blank" rel="noopener">🔎 Pedir Oferta ao Bot</a>
    </div>
  </header>
  {self._render_category_nav(categories)}
  <main>
    <div class="grid">{cards}</div>
  </main>
  <footer>
    Links de afiliado: ao comprar pelos links acima, o canal pode receber uma comissão sem custo extra para você.{self.LEGAL_FOOTER}
  </footer>
{self._click_tracker_script()}
</body>
</html>
"""
        out_dir = self.site_dir / "categoria" / cat_slug
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "index.html").write_text(page_html, encoding="utf-8")
        return canonical

    LEGAL_FOOTER = (
        '<br><a href="/termos/" style="color:inherit">Termos de Uso</a> · '
        '<a href="/privacidade/" style="color:inherit">Política de Privacidade</a>'
    )

    def write_legal_pages(self) -> list[str]:
        """Gera /termos/ e /privacidade/ (exigidas pelo TikTok for Developers). Retorna as URLs."""
        invite = html.escape(self.settings.channel_invite_link)
        updated = datetime.now(BRT).strftime("%d/%m/%Y")
        pages = {
            "termos": (
                "Termos de Uso",
                f"""
<p>Última atualização: {updated}.</p>
<h2>1. O que é este site</h2>
<p>O <b>Achadinhos e Ofertas Relâmpago</b> é uma vitrine de ofertas de lojas como Amazon, Mercado Livre e Shopee.
Não vendemos produtos: cada oferta leva à página da própria loja, onde a compra acontece.</p>
<h2>2. Links de afiliado</h2>
<p>Os links das ofertas são links de afiliado. Ao comprar por eles, o canal pode receber uma comissão da loja,
sem custo extra para você.</p>
<h2>3. Preços e disponibilidade</h2>
<p>Preços, descontos e estoque são definidos pelas lojas e podem mudar a qualquer momento.
Sempre confira o valor final na página da loja antes de comprar. Não nos responsabilizamos por diferenças de preço,
entrega, garantia ou atendimento, que são de responsabilidade da loja.</p>
<h2>4. Vídeos e redes sociais</h2>
<p>Publicamos vídeos sobre as ofertas no YouTube, TikTok, Instagram e outras redes, sempre na conta do próprio canal.
O aplicativo "Achadinhos e Ofertas Publicador" usa a API oficial do TikTok apenas para enviar esses vídeos,
como rascunho, para a conta do canal.</p>
<h2>5. Contato</h2>
<p>Fale com a gente pelo canal do Telegram: <a href="{invite}">{invite}</a>.</p>
""",
            ),
            "privacidade": (
                "Política de Privacidade",
                f"""
<p>Última atualização: {updated}.</p>
<h2>1. Dados de visitantes</h2>
<p>Este site não tem cadastro, login nem formulários, e não coleta nome, e-mail ou outros dados pessoais dos visitantes.
A hospedagem (Netlify) pode registrar dados técnicos de acesso, como endereço IP e navegador, para segurança e
funcionamento do serviço, conforme a política da própria Netlify.</p>
<p>Contamos as visitas e os cliques nas ofertas (produto, loja, horário e rede de origem, como TikTok ou WhatsApp),
sem gravar nada que identifique a pessoa.</p>
<h2>2. Lojas parceiras</h2>
<p>Ao clicar em uma oferta, você vai para o site da loja (Amazon, Mercado Livre, Shopee etc.), que segue a sua própria
política de privacidade e pode usar cookies para registrar a indicação do afiliado.</p>
<h2>3. Aplicativo do TikTok</h2>
<p>O aplicativo "Achadinhos e Ofertas Publicador" é usado somente pelo dono do canal, na própria conta do canal.
Ele recebe da API do TikTok apenas o identificador da conta e as permissões autorizadas
(<code>user.info.basic</code> e <code>video.upload</code>), usadas só para enviar os vídeos do canal como rascunho.
O token de acesso fica guardado no computador do canal e não é compartilhado com terceiros.
Não coletamos dados de outros usuários do TikTok. O acesso pode ser revogado a qualquer momento nas configurações
do TikTok, em "Segurança" > "Gerenciar permissões de apps".</p>
<h2>4. Contato</h2>
<p>Dúvidas ou pedidos sobre privacidade: canal do Telegram <a href="{invite}">{invite}</a>.</p>
""",
            ),
        }
        urls = []
        for slug, (title, body) in pages.items():
            canonical = f"{self.base_url}/{slug}/"
            page_html = f"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{title} — Achadinhos e Ofertas Relâmpago</title>
  <link rel="canonical" href="{html.escape(canonical)}">
  <style>{BASE_CSS}
  .legal {{ max-width:760px; margin:0 auto; padding:1rem 1.25rem 2rem; line-height:1.6; }}
  .legal h2 {{ font-size:1.1rem; margin-top:1.5rem; }}
  .legal a {{ color:#38bdf8; }}</style>
</head>
<body>
  <header>
    <h1>{title}</h1>
    <p><a href="/" style="color:inherit">← Voltar para as ofertas</a></p>
  </header>
  <main class="legal">{body}</main>
  <footer>
    Achadinhos e Ofertas Relâmpago{self.LEGAL_FOOTER}
  </footer>
</body>
</html>
"""
            out_dir = self.site_dir / slug
            out_dir.mkdir(parents=True, exist_ok=True)
            (out_dir / "index.html").write_text(page_html, encoding="utf-8")
            urls.append(canonical)
        return urls

    def build(self, deals: list[dict]) -> Path:
        self.site_dir.mkdir(parents=True, exist_ok=True)
        self._copy_product_images()
        invite = html.escape(self.settings.channel_invite_link)
        updated_at = datetime.now(BRT).strftime("%d/%m/%Y às %H:%M")
        iso_today = datetime.now(timezone.utc).strftime("%Y-%m-%d")

        enriched = self._enrich_deals(deals)
        categories: dict[str, tuple[str, list[dict]]] = {}
        for d in enriched:
            c_slug = d["cat_slug"]
            if c_slug not in categories:
                categories[c_slug] = (d["cat_label"], [])
            categories[c_slug][1].append(d)

        sitemap_urls: list[tuple[str, str, str]] = [(f"{self.base_url}/", "hourly", "1.0")]
        for legal_url in self.write_legal_pages():
            sitemap_urls.append((legal_url, "monthly", "0.2"))

        for c_slug, (c_label, c_deals) in categories.items():
            cat_url = self._write_category_page(c_slug, c_label, c_deals, categories, updated_at)
            sitemap_urls.append((cat_url, "daily", "0.8"))

        for d in enriched:
            offer_url = self._write_offer_page(d, enriched, updated_at)
            sitemap_urls.append((offer_url, "daily", "0.9"))

        video_deals = [d for d in enriched if d.get("featured_video")][:6]
        video_spotlight_html = ""
        if video_deals:
            video_cards = "".join(self._render_card(d) for d in video_deals)
            video_spotlight_html = (
                '<section class="video-spotlight" aria-label="Ofertas vistas nos vídeos">'
                '<h2 class="spotlight-title">🎬 Dos vídeos de hoje — toque e confira</h2>'
                f'<div class="grid">{video_cards}</div>'
                "</section>"
            )

        amazon_deals = [d for d in enriched if "amazon" in str(d.get("source") or "").lower()]
        amazon_deals.sort(
            key=lambda d: (
                1 if int(d.get("discount_percent") or 0) > 0 else 0,
                int(d.get("discount_percent") or 0),
                1 if "mais vendido" in str(d.get("title") or "").lower() else 0,
                -int(d.get("order_idx") or 0),
            ),
            reverse=True,
        )
        amazon_spotlight_html = ""
        if amazon_deals:
            amz_cards = "".join(self._render_card(d) for d in amazon_deals[:6])
            coupons_btn = self._amazon_coupons_button_html()
            coupons_row = f'<div style="margin-bottom:.9rem">{coupons_btn}</div>' if coupons_btn else ""
            amazon_spotlight_html = (
                '<section class="amazon-spotlight" aria-label="Mais vendidos da Amazon">'
                '<h2 class="spotlight-title">⭐ Mais Vendidos da Amazon (Entrega Prime)</h2>'
                f"{coupons_row}"
                f'<div class="grid">{amz_cards}</div>'
                "</section>"
            )

        gift_keywords = (
            "patinete", "boneca", "brinquedo", "carro eletrico", "perfume", "fone",
            "smartwatch", "relogio", "headset", "caixa de som", "copo termico",
            "garrafa", "kit ", "escova secadora", "cafeteira", "air fryer", "airfryer",
            "sanduicheira", "mouse", "controle", "ps5", "jogo",
        )
        gift_deals = [
            d for d in enriched
            if 40.0 <= float(d.get("price") or 0) <= 350.0
            and any(
                kw in unicodedata.normalize("NFKD", str(d.get("title") or "")).encode("ascii", "ignore").decode("ascii").lower()
                for kw in gift_keywords
            )
        ]
        gift_deals.sort(
            key=lambda d: (
                1 if 80.0 <= float(d.get("price") or 0) <= 350.0 else 0,
                int(d.get("discount_percent") or 0),
                -int(d.get("order_idx") or 0),
            ),
            reverse=True,
        )
        christmas_spotlight_html = ""
        if gift_deals:
            gift_cards = "".join(self._render_card(d) for d in gift_deals[:6])
            christmas_spotlight_html = (
                '<section class="christmas-spotlight" aria-label="Presentes de Natal em Oferta">'
                '<h2 class="spotlight-title">🎄 Presentes de Natal em Oferta (R$ 40 a R$ 350)</h2>'
                f'<div class="grid">{gift_cards}</div>'
                "</section>"
            )

        cards_html = [self._render_card(d) for d in enriched]
        schema_items = [
            {
                "@type": "ListItem",
                "position": idx,
                "url": f"{self.base_url}{d['page_path']}",
                "item": {
                    "@type": "Product",
                    "name": d["title"],
                    "offers": {
                        "@type": "Offer",
                        "priceCurrency": "BRL",
                        "price": f"{float(d.get('price') or 0):.2f}",
                        "url": f"{self.base_url}{d['page_path']}",
                        "availability": "https://schema.org/InStock",
                    },
                },
            }
            for idx, d in enumerate(enriched, start=1)
            if float(d.get("price") or 0) > 0
        ]

        if not cards_html:
            cards_html.append(
                f"""
                <div class="empty">
                  <p>Novas ofertas relâmpago chegam a cada hora no nosso canal do Telegram!</p>
                  <a class="btn" href="{invite}" target="_blank" rel="noopener">
                    🔔 Entrar no Canal Gratuito
                  </a>
                </div>
                """
            )

        json_ld = json.dumps(
            {
                "@context": "https://schema.org",
                "@type": "ItemList",
                "name": "Achadinhos e Ofertas Relâmpago",
                "itemListElement": schema_items,
            },
            ensure_ascii=False,
        )

        home_title = "Achadinhos e Ofertas Relâmpago — Promoções Amazon, Mercado Livre e Shopee"
        home_desc = "Melhores ofertas, descontos reais e achadinhos da Amazon, Mercado Livre e Shopee atualizados automaticamente. Entre no canal gratuito do Telegram e WhatsApp!"
        home_social = self._social_meta(home_title, home_desc, f"{self.base_url}/", og_type="website")

        page_html = f"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{html.escape(home_title)}</title>
  <meta name="description" content="{html.escape(home_desc)}">
  <link rel="canonical" href="{html.escape(self.base_url)}/">
{home_social}{self._verification_meta()}{self._analytics_head_html()}  <script type="application/ld+json">{json_ld}</script>
  <style>{BASE_CSS}</style>
</head>
<body>
  <header class="home-head">
    <h1>🔥 Achadinhos e Ofertas Relâmpago</h1>
    <p class="head-note">Links de afiliado (#publi) • Promoção por tempo limitado — o preço pode mudar a qualquer momento • Atualizado {updated_at}</p>
    {self._top_community_buttons_html()}
    <div class="search-box">
      <input id="q" type="search" placeholder="🔎 Nº do vídeo ou nome do produto" oninput="applyFilters()">
    </div>
  </header>
  <main class="main-top">
    {video_spotlight_html}
  </main>
  {self._render_category_nav(categories)}
  <div class="controls-bar" aria-label="Filtros e ordenação">
    <button type="button" class="cat-pill active" data-store-filter="all" onclick="setStoreFilter('all', this)">Todas</button>
    <button type="button" class="cat-pill" data-store-filter="amazon" onclick="setStoreFilter('amazon', this)">Amazon</button>
    <button type="button" class="cat-pill" data-store-filter="mercado livre" onclick="setStoreFilter('mercado livre', this)">Mercado Livre</button>
    <button type="button" class="cat-pill" data-store-filter="magazine luiza" onclick="setStoreFilter('magazine luiza', this)">Magalu</button>
    <button type="button" class="cat-pill" data-store-filter="netshoes" onclick="setStoreFilter('netshoes', this)">Netshoes</button>
    <button type="button" class="cat-pill" data-store-filter="shopee" onclick="setStoreFilter('shopee', this)">Shopee</button>
    <select id="sortSelect" aria-label="Ordenar ofertas" onchange="applyFilters()">
      <option value="recent">Mais Recentes</option>
      <option value="discount">Maior Desconto</option>
      <option value="price">Menor Preço</option>
    </select>
  </div>
  <main>
    {christmas_spotlight_html}
    {amazon_spotlight_html}
    <div class="grid" id="grid">
      {"".join(cards_html)}
    </div>
  </main>
  <section class="follow-box">
    <div class="cat-banner">
      📲 Quer receber as próximas ofertas? <a href="{invite}" target="_blank" rel="noopener">Entre grátis no Telegram</a>.
    </div>
    <div class="cta-bar">
      <a class="tg-btn" href="{invite}" target="_blank" rel="noopener">📢 Canal do Telegram (Grátis)</a>
      {self._whatsapp_buttons_html()}
      <a class="tg-btn" style="background:#334155" href="https://t.me/agente_ofertas_br_bot" target="_blank" rel="noopener">🔎 Pedir Oferta ao Bot</a>
    </div>
  </section>
  <footer>
    Links de afiliado: ao comprar pelos links acima, o canal pode receber uma comissão sem custo extra para você.{self.LEGAL_FOOTER}
  </footer>
  <script>
    let currentStore = 'all';
    function setStoreFilter(store, btn) {{
      currentStore = store;
      document.querySelectorAll('[data-store-filter]').forEach(b => b.classList.remove('active'));
      if (btn) btn.classList.add('active');
      applyFilters();
    }}
    function applyFilters() {{
      const term = document.getElementById('q').value.toLowerCase().trim();
      document.querySelectorAll('.video-spotlight,.christmas-spotlight,.amazon-spotlight').forEach(sec => sec.style.display = term ? 'none' : '');
      const sortBy = document.getElementById('sortSelect').value;
      const grid = document.getElementById('grid');
      const cards = Array.from(grid.querySelectorAll('.card'));
      cards.sort((a, b) => {{
        if (sortBy === 'discount') return Number(b.dataset.discount) - Number(a.dataset.discount);
        if (sortBy === 'price') return Number(a.dataset.price) - Number(b.dataset.price);
        return Number(a.dataset.order) - Number(b.dataset.order);
      }});
      cards.forEach(c => {{
        const num = term.replace(/^(n[ºo°]?\\s*|#)/, '');
        const matchTerm = !term || (/^\\d+$/.test(num) ? c.dataset.title.split(' ').includes(num) : c.dataset.title.includes(term));
        const matchStore = currentStore === 'all' || c.dataset.store === currentStore;
        c.style.display = (matchTerm && matchStore) ? 'flex' : 'none';
        grid.appendChild(c);
      }});
    }}
    (function initFromQuery() {{
      const params = new URLSearchParams(window.location.search);
      const q = (params.get('q') || '').trim();
      const loja = (params.get('loja') || '').toLowerCase().trim();
      if (q) document.getElementById('q').value = q;
      if (loja) {{
        const btn = document.querySelector('[data-store-filter="' + loja + '"]');
        if (btn) setStoreFilter(loja, btn);
      }} else if (q) {{
        applyFilters();
      }}
    }})();
  </script>
{self._click_tracker_script()}
</body>
</html>
"""
        index_path = self.site_dir / "index.html"
        index_path.write_text(page_html, encoding="utf-8")
        # Cópias da home para saber de qual rede veio a visita (o canonical continua sendo a home; ficam fora do sitemap).
        for origem in self.ORIGIN_PATHS:
            origem_dir = self.site_dir / origem
            origem_dir.mkdir(parents=True, exist_ok=True)
            (origem_dir / "index.html").write_text(page_html, encoding="utf-8")

        url_entries = "\n".join(
            f"  <url>\n    <loc>{html.escape(u)}</loc>\n    <lastmod>{iso_today}</lastmod>\n"
            f"    <changefreq>{freq}</changefreq>\n    <priority>{prio}</priority>\n  </url>"
            for u, freq, prio in sitemap_urls
        )
        sitemap_xml = (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            f"{url_entries}\n"
            "</urlset>\n"
        )
        (self.site_dir / "sitemap.xml").write_text(sitemap_xml, encoding="utf-8")
        (self.site_dir / "robots.txt").write_text(
            f"User-agent: *\nAllow: /\nSitemap: {self.base_url}/sitemap.xml\n",
            encoding="utf-8",
        )
        return index_path
