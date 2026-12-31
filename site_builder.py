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

from affiliate import ML_ETIQUETAS, AffiliateConverter
from config import Settings
from copywriter import format_brl

CATEGORY_RULES: list[tuple[str, str, tuple[str, ...]]] = [
    (
        "verao-lazer",
        "Verão, Praia e Lazer",
        (
            "ventilador",
            "climatizador",
            "circulador",
            "ar condicionado",
            "ar-condicionado",
            "guarda sol",
            "guarda-sol",
            "cadeira de praia",
            "cooler",
            "camping",
            "barraca",
            "bicicleta",
            "patinete",
            "piscina",
            "vara de pesca",
            "molinete",
        ),
    ),
    (
        "ferramentas",
        "Ferramentas e Automotivo",
        (
            "parafusadeira",
            "furadeira",
            "lavadora de alta",
            "lavadora alta",
            "lava jato",
            "karcher",
            "wap",
            "ferramenta",
            "sparta",
            "trena",
            "serra",
            "jogo de chaves",
            "maleta de ferramentas",
            "calibrador",
            "compressor",
            "auxiliar de partida",
            "soprador",
        ),
    ),
    (
        "beleza",
        "Beleza e Cuidados",
        (
            "cerave",
            "hidratante",
            "protetor solar",
            "serum",
            "perfume",
            "colonia",
            "desodorante",
            "body splash",
            "shampoo",
            "condicionador",
            "oleo capilar",
            "elseve",
            "chapinha",
            "prancha",
            "secador",
            "escova secadora",
            "modelador",
            "babyliss",
            "barbeador",
            "aparador",
            "oneblade",
            "depilador",
            "maquiagem",
            "creme",
            "escova eletrica",
        ),
    ),
    (
        "moda-esporte",
        "Moda, Tênis e Esporte",
        (
            "nike",
            "adidas",
            "puma",
            "tenis",
            "sneaker",
            "camisa",
            "camiseta",
            "dry-fit",
            "dry fit",
            "bermuda",
            "calca",
            "mochila",
            "bolsa",
            "chinelo",
            "meia",
            "cueca",
            "barra fixa",
            "halter",
            "anilha",
            "esteira",
            "massageador",
            "pistola",
            "tapete de yoga",
        ),
    ),
    (
        "casa",
        "Casa, Cozinha e Utilidades",
        (
            "airfryer",
            "air fryer",
            "fritadeira",
            "cafeteira",
            "espresso",
            "dolce gusto",
            "nespresso",
            "aspirador",
            "extratora",
            "mop",
            "panela",
            "frigideira",
            "cozinha",
            "jogo de jantar",
            "aparelho de jantar",
            "talheres",
            "liquidificador",
            "mixer",
            "processador",
            "batedeira",
            "purificador",
            "filtro de agua",
            "bebedouro",
            "pote",
            "marmita",
            "garrafa",
            "copo termico",
            "stanley",
            "luminaria",
            "organizador",
            "balanca",
            "colchao",
            "travesseiro",
            "lencol",
            "edredom",
            "cobertor",
            "toalha",
        ),
    ),
    (
        "games",
        "Games e Consoles",
        (
            "ps5",
            "ps4",
            "playstation",
            "dualsense",
            "xbox",
            "nintendo",
            "switch",
            "console",
            "gamer",
            "headset gamer",
            "controle sem fio",
            "jogo ps5",
            "jogo ps4",
            "jogo xbox",
            "jogo switch",
            "jogo nintendo",
            "brinquedo",
            "lego",
            "boneca",
            "pista",
        ),
    ),
    (
        "eletronicos",
        "Eletrônicos e Tecnologia",
        (
            "celular",
            "smartphone",
            "motorola",
            "samsung",
            "galaxy",
            "iphone",
            "redmi",
            "xiaomi",
            "fone",
            "bluetooth",
            "headset",
            "smartwatch",
            "relogio",
            "garmin",
            "notebook",
            "ssd",
            "monitor",
            "echo",
            "alexa",
            "kindle",
            "fire tv",
            "tv",
            "tablet",
            "pen drive",
            "pendrive",
            "carregador",
            "cabo",
            "power bank",
            "caixa de som",
            "jbl",
            "soundbar",
            "camera",
            "impressora",
            "mouse",
            "teclado",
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
@font-face { font-family:Barlow; font-weight:400; font-display:swap; src:url(/fontes/barlow-latin-400-normal.woff2) format("woff2"); }
@font-face { font-family:Barlow; font-weight:600; font-display:swap; src:url(/fontes/barlow-latin-600-normal.woff2) format("woff2"); }
@font-face { font-family:Barlow; font-weight:700; font-display:swap; src:url(/fontes/barlow-latin-700-normal.woff2) format("woff2"); }
@font-face { font-family:"Barlow Condensed"; font-weight:700; font-display:swap; src:url(/fontes/barlow-condensed-latin-700-normal.woff2) format("woff2"); }
:root { --marinho:#0a1733; --verde:#19d27c; --verde-esc:#08703f; --laranja:#ff8a2b; --fundo:#f2f5fa; --papel:#fff; --texto:#0a1733; --suave:#55607a; --linha:#dbe2ec; }
* { box-sizing:border-box; margin:0; padding:0; }
[hidden] { display:none !important; }
body { font:400 1rem/1.5 Barlow,system-ui,-apple-system,Segoe UI,Roboto,sans-serif; background:var(--fundo); color:var(--texto); }
a { color:inherit; }
a:focus-visible, button:focus-visible, input:focus-visible { outline:3px solid var(--laranja); outline-offset:2px; }
.zap { background:var(--verde); color:var(--marinho); }
.zap-in { max-width:1120px; margin:0 auto; padding:1.4rem 1rem; display:flex; align-items:center; justify-content:space-between; gap:1.5rem 2.5rem; }
.zap-tit { font-family:"Barlow Condensed",Barlow,sans-serif; font-weight:700; font-size:2.7rem; line-height:1; text-wrap:balance; }
.zap-sub { font-size:1.1rem; font-weight:600; margin-top:.45rem; }
.zap-acao { flex:0 0 auto; display:grid; gap:.5rem; justify-items:center; }
.zap-btn { display:inline-flex; align-items:center; justify-content:center; gap:.6rem; min-height:60px; padding:.6rem 1.8rem; border-radius:14px; background:var(--marinho); color:#fff; font-weight:700; font-size:1.3rem; line-height:1.1; text-decoration:none; }
.zap-btn svg { flex:0 0 auto; color:var(--verde); }
.zap-btn:hover { background:#17284f; }
.zap-tg { display:inline-flex; align-items:center; min-height:36px; font-weight:600; text-underline-offset:3px; }
.convite { background:var(--verde); color:var(--marinho); border-radius:12px; padding:1.1rem 1.2rem; display:flex; align-items:center; justify-content:space-between; gap:.9rem 1.5rem; }
.convite p { font-family:"Barlow Condensed",Barlow,sans-serif; font-weight:700; font-size:1.7rem; line-height:1.05; text-wrap:balance; }
.convite .zap-btn { flex:0 0 auto; min-height:52px; font-size:1.1rem; padding:.5rem 1.3rem; }
.zap-fixo { display:none; }
.topo { background:var(--marinho); color:#fff; }
.topo-in { max-width:1120px; margin:0 auto; padding:.75rem 1rem 1rem; display:grid; grid-template-columns:auto 1fr; gap:.75rem 1.5rem; align-items:center; }
.marca { display:flex; align-items:center; gap:.6rem; text-decoration:none; }
.marca img { width:48px; height:48px; display:block; }
.marca h1, .brand-title { font-size:1.15rem; line-height:1.15; font-weight:700; max-width:11rem; }
.busca { display:flex; background:#fff; border-radius:10px; overflow:hidden; border:2px solid #fff; }
.busca:focus-within { border-color:var(--laranja); }
.busca input { flex:1; min-width:0; border:0; padding:.7rem .9rem; font:inherit; font-size:1.05rem; color:var(--texto); background:none; outline:0; }
.busca input::placeholder { color:var(--suave); }
.busca button { border:0; background:var(--laranja); color:var(--marinho); font:inherit; font-weight:700; padding:0 1.1rem; cursor:pointer; }
.corpo { max-width:1120px; margin:0 auto; padding:0 1rem 3rem; }
.head-note { font-size:.85rem; color:var(--suave); padding:.7rem 0 .2rem; }
.titulo-pag { font-size:1.6rem; line-height:1.2; margin:1rem 0 .25rem; }
.colunas { display:grid; grid-template-columns:minmax(0,1fr) 270px; gap:1.5rem; align-items:start; }
.spotlight { margin:1rem 0 1.5rem; }
.spotlight-title, .section-title { font-size:1.2rem; line-height:1.25; margin:0 0 .6rem; }
.section-title { margin-top:2rem; }
.nav-cats, .controls-bar { display:flex; gap:.5rem; overflow-x:auto; scrollbar-width:none; }
.nav-cats { padding:.25rem 0 .75rem; }
.cat-pill { flex:0 0 auto; display:inline-flex; align-items:center; min-height:40px; background:var(--papel); border:1px solid var(--linha); color:var(--texto); text-decoration:none; padding:.35rem .95rem; border-radius:999px; font:inherit; font-size:.95rem; font-weight:600; cursor:pointer; }
.cat-pill:hover { border-color:var(--marinho); }
.cat-pill.active { background:var(--marinho); border-color:var(--marinho); color:#fff; }
.abas { display:flex; gap:1.4rem; border-bottom:1px solid var(--linha); margin:.9rem 0 .8rem; overflow-x:auto; scrollbar-width:none; }
.aba { flex:0 0 auto; background:none; border:0; border-bottom:3px solid transparent; font:inherit; color:var(--suave); min-height:44px; cursor:pointer; }
.aba.active { color:var(--texto); font-weight:700; border-color:var(--laranja); }
.grid { display:grid; gap:.7rem; }
.card { position:relative; display:grid; grid-template-columns:148px minmax(0,1fr) auto; column-gap:1.1rem; align-items:center; background:var(--papel); border:1px solid var(--linha); border-radius:12px; padding:.8rem; }
.card > .foto { grid-row:1 / span 3; display:block; }
.thumb { width:100%; height:132px; object-fit:contain; display:block; }
.sem-foto { height:132px; border-radius:8px; background:var(--fundo); }
.card-top { grid-column:2 / -1; display:flex; flex-wrap:wrap; align-items:center; gap:.3rem .7rem; font-size:.9rem; color:var(--suave); }
.card .quando { margin-left:auto; }
.num { display:inline-flex; align-items:center; background:var(--laranja); color:var(--marinho); font-weight:700; font-size:.9rem; line-height:1; padding:.32rem .55rem .32rem 1.15rem; clip-path:polygon(.6rem 0,100% 0,100% 100%,.6rem 100%,0 50%); position:relative; white-space:nowrap; }
.num::before { content:""; position:absolute; left:.55rem; top:50%; width:5px; height:5px; margin-top:-2.5px; border-radius:50%; background:var(--papel); }
.badge-video { color:var(--texto); font-weight:600; }
.card h2 { grid-column:2 / -1; font-size:1.08rem; line-height:1.3; font-weight:600; }
.card h2 a { text-decoration:none; }
.card h2 a:hover { text-decoration:underline; }
.pricing { grid-column:2; display:flex; flex-wrap:wrap; align-items:baseline; gap:0 .6rem; }
.price { font-family:"Barlow Condensed",Barlow,sans-serif; font-size:1.95rem; line-height:1.1; font-weight:700; }
.old-price { color:var(--suave); text-decoration:line-through; font-size:.95rem; }
.badge { color:var(--verde-esc); font-weight:700; }
.cupom-row { flex-basis:100%; display:flex; flex-wrap:wrap; align-items:center; gap:.4rem; margin-top:.3rem; }
.cupom-pill { display:inline-flex; align-items:center; gap:.35rem; background:#fff6ec; border:1.5px dashed var(--laranja); color:var(--marinho); border-radius:8px; padding:.22rem .55rem; font-size:.88rem; font-weight:700; }
.cupom-pill code { font-family:ui-monospace,SFMono-Regular,Consolas,monospace; font-size:.92rem; letter-spacing:.03em; }
.cupom-copy { border:0; background:var(--marinho); color:#fff; border-radius:6px; padding:.18rem .5rem; font:inherit; font-size:.78rem; font-weight:700; cursor:pointer; }
.cupom-copy:hover { background:#17284f; }
.cupom-obs { font-size:.82rem; color:var(--suave); }
.cupom-detail { display:flex; flex-wrap:wrap; align-items:center; gap:.5rem .7rem; background:#fff6ec; border:2px dashed var(--laranja); border-radius:10px; padding:.7rem .9rem; margin:.75rem 0 .25rem; color:var(--marinho); }
.cupom-detail code { font-family:ui-monospace,SFMono-Regular,Consolas,monospace; font-size:1.1rem; font-weight:700; letter-spacing:.04em; }
.cupom-detail .cupom-copy { padding:.35rem .8rem; font-size:.88rem; }
.cupom-detail .cupom-obs { flex-basis:100%; font-size:.88rem; color:var(--suave); }
.btn { display:inline-flex; align-items:center; justify-content:center; min-height:44px; background:var(--verde); color:var(--marinho); text-align:center; text-decoration:none; padding:.5rem 1.2rem; border-radius:10px; font-weight:700; border:0; font-family:inherit; font-size:1rem; cursor:pointer; }
.btn:hover { background:#0fbf6d; }
.mais { display:flex; margin:1rem auto 0; background:var(--marinho); color:#fff; }
.mais:hover { background:#17284f; }
.tira { display:flex; gap:.7rem; overflow-x:auto; padding-bottom:.5rem; scroll-snap-type:x proximity; }
.tira .card { flex:0 0 196px; scroll-snap-align:start; display:flex; flex-direction:column; align-items:stretch; gap:.35rem; }
.tira .card-top { order:-1; }
.tira .quando, .tira .badge-video { display:none; }
.tira .card h2 { font-size:.95rem; display:-webkit-box; -webkit-line-clamp:2; -webkit-box-orient:vertical; overflow:hidden; min-height:2.6em; }
.tira .pricing { margin-top:auto; }
.tira .price { font-size:1.6rem; }
.tira .btn { padding:.4rem .5rem; font-size:.92rem; }
.lado { position:sticky; top:1rem; background:var(--marinho); color:#fff; border-radius:12px; padding:1.1rem; display:grid; gap:.6rem; margin-top:1rem; }
.lado h2 { font-size:1.1rem; line-height:1.25; }
.lado p { font-size:.95rem; color:#c8d2e6; }
.tg-btn { display:flex; align-items:center; justify-content:center; min-height:44px; padding:.45rem 1rem; border-radius:10px; font-weight:600; text-decoration:none; text-align:center; color:#fff; border:1px solid #4a5c86; }
.tg-btn:hover { background:#17284f; }
.tg-btn.zap { background:var(--verde); border-color:var(--verde); color:var(--marinho); }
.cupons { display:inline-flex; margin:0 0 .7rem; color:var(--texto); border-color:var(--marinho); background:var(--papel); }
.cupons:hover { color:#fff; }
.breadcrumb { font-size:.92rem; color:var(--suave); margin:1rem 0 .75rem; }
.detail-box { background:var(--papel); border:1px solid var(--linha); border-radius:12px; padding:1.5rem; display:grid; grid-template-columns:minmax(0,2fr) minmax(0,3fr); gap:1.75rem; align-items:center; }
.detail-box h1 { font-size:1.55rem; line-height:1.25; margin:.5rem 0 .75rem; }
.detail-box .price { font-size:3rem; }
.detail-box .btn { width:100%; font-size:1.1rem; min-height:52px; margin:1rem 0; }
.detail-box .card-top { grid-column:auto; }
.detail-box p { color:var(--suave); }
.detail-thumb { width:100%; max-height:360px; object-fit:contain; display:block; }
.empty { text-align:center; padding:2rem 1rem; background:var(--papel); border:1px solid var(--linha); border-radius:12px; }
footer { background:var(--papel); border-top:1px solid var(--linha); text-align:center; color:var(--suave); font-size:.9rem; padding:1.5rem 1rem 6rem; }
.sticky-cta { position:fixed; inset:auto 0 0; background:var(--papel); border-top:1px solid var(--linha); padding:.6rem 1rem; display:none; align-items:center; gap:.9rem; z-index:9; }
.sticky-price { font-family:"Barlow Condensed",Barlow,sans-serif; font-weight:700; font-size:1.5rem; white-space:nowrap; }
.sticky-cta .btn { flex:1; }
@media (max-width:860px) { .colunas { grid-template-columns:minmax(0,1fr); } .lado { position:static; } }
@media (max-width:640px) {
  .sticky-cta { display:flex; }
  .zap-in { flex-direction:column; align-items:stretch; text-align:center; padding:1.1rem .9rem .7rem; gap:.9rem; }
  .zap-tit { font-size:2.35rem; }
  .zap-sub { font-size:1rem; }
  .zap-acao { justify-items:stretch; gap:.2rem; }
  .zap-tg { justify-content:center; min-height:44px; }
  .convite { flex-direction:column; align-items:stretch; text-align:center; }
  .zap-fixo { position:fixed; inset:auto 0 0; z-index:9; display:flex; align-items:center; justify-content:center; gap:.6rem; min-height:58px; padding:.5rem 1rem; background:var(--verde); color:var(--marinho); border-top:3px solid var(--marinho); font-weight:700; font-size:1.15rem; text-decoration:none; }
  .topo-in { grid-template-columns:1fr; padding:.6rem .8rem .8rem; }
  .marca img { width:40px; height:40px; }
  .marca h1, .brand-title { max-width:none; font-size:1.1rem; }
  .corpo { padding:0 .8rem 2rem; }
  .card { grid-template-columns:104px minmax(0,1fr); column-gap:.8rem; padding:.7rem; row-gap:.3rem; }
  .card > .foto { grid-row:1 / span 4; }
  .thumb, .sem-foto { height:112px; }
  .card > .btn { grid-column:2; }
  .card h2 { font-size:1rem; display:-webkit-box; -webkit-line-clamp:2; -webkit-box-orient:vertical; overflow:hidden; }
  .price { font-size:1.7rem; }
  .tira .card { flex-basis:164px; }
  .tira .btn { font-size:.84rem; padding:.4rem .2rem; }
  .grid .badge-video { display:none; }
  .detail-box { grid-template-columns:minmax(0,1fr); padding:1rem; gap:1rem; }
  .detail-thumb { max-height:240px; }
}
"""


class SiteBuilder:
    # Links por rede: /tk = perfil do TikTok, /tg = canal do Telegram, /wa = grupo do WhatsApp.
    ORIGIN_PATHS = ("tk", "tg", "yt", "ig", "fb")
    # Entradas leves: o WhatsApp não monta o cartão do link com a home inteira (mais de 800 KB).
    WHATSAPP_PATHS = ("wa", "zap")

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
        parts: list[str] = []
        mid = (self.settings.ga4_measurement_id or "").strip()
        if mid:
            mid_safe = html.escape(mid)
            parts.append(
                f'  <script async src="https://www.googletagmanager.com/gtag/js?id={mid_safe}"></script>\n'
                "  <script>\n"
                "    window.dataLayer = window.dataLayer || [];\n"
                "    function gtag(){dataLayer.push(arguments);}\n"
                "    gtag('js', new Date());\n"
                f"    gtag('config', {json.dumps(mid)});\n"
                "  </script>\n"
            )
        pixel_id = re.sub(r"[^0-9]", "", getattr(self.settings, "meta_pixel_id", "") or "")
        if pixel_id:
            parts.append(
                "  <script>\n"
                "    !function(f,b,e,v,n,t,s){if(f.fbq)return;n=f.fbq=function(){n.callMethod?"
                "n.callMethod.apply(n,arguments):n.queue.push(arguments)};if(!f._fbq)f._fbq=n;"
                "n.push=n;n.loaded=!0;n.version='2.0';n.queue=[];t=b.createElement(e);t.async=!0;"
                "t.src=v;s=b.getElementsByTagName(e)[0];s.parentNode.insertBefore(t,s)}"
                "(window,document,'script','https://connect.facebook.net/en_US/fbevents.js');\n"
                f"    fbq('init', {json.dumps(pixel_id)});\n"
                "    fbq('track', 'PageView');\n"
                "  </script>\n"
            )
        return "".join(parts)

    def _click_tracker_script(self) -> str:
        endpoint = (self.settings.click_tracker_url or "").strip()
        track_url = f"{endpoint}/track" if endpoint and not endpoint.endswith("/track") else endpoint
        return (
            "  <script>\n"
            "  (function() {\n"
            f"    var TRACK_URL = {json.dumps(track_url)};\n"
            "    // Rede de origem da visita, lembrada só enquanto a aba está aberta.\n"
            "    function origemVisita() {\n"
            "      var redes = {tk: 'tiktok', tg: 'telegram', yt: 'youtube', ig: 'instagram', fb: 'facebook', wa: 'whatsapp'};\n"
            "      var o = '';\n"
            "      try {\n"
            "        var qs = new URLSearchParams(window.location.search);\n"
            "        var raw = (qs.get('origem') || qs.get('utm_source') || '').toLowerCase().trim();\n"
            "        if (raw) {\n"
            "          var clean = raw.replace(/[^a-z0-9_-]/g, '').slice(0, 30);\n"
            "          o = redes[clean] || clean;\n"
            "        }\n"
            "      } catch (e) {}\n"
            "      var m = !o ? window.location.pathname.match(/^\\/(tk|tg|yt|ig|fb|wa)\\/?$/) : null;\n"
            "      if (m) o = redes[m[1]];\n"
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
            f"    var ETIQUETAS = {json.dumps({k: v for k, v in ML_ETIQUETAS.items() if k != 'site'})};\n"
            "    // Aparelho do dono: /?eu=nao-contar para de contar aqui; /?eu=contar volta. Fica só neste navegador.\n"
            "    var IGNORAR = false;\n"
            "    (function() {\n"
            "      var m = window.location.search.match(/[?&]eu=(nao-contar|contar)(?:&|$)/), ok = true;\n"
            "      try {\n"
            "        if (m && m[1] === 'nao-contar') localStorage.setItem('nao_contar', '1');\n"
            "        if (m && m[1] === 'contar') localStorage.removeItem('nao_contar');\n"
            "        IGNORAR = localStorage.getItem('nao_contar') === '1';\n"
            "        // O cookie leva a mesma escolha para os links dos posts (/o/...), que rodam no servidor.\n"
            "        if (IGNORAR || m) document.cookie = 'nao_contar=1; path=/; max-age=' + (IGNORAR ? 31536000 : 0) + '; SameSite=Lax; Secure';\n"
            "      } catch (e) { ok = false; }\n"
            "      if (!m) return;\n"
            "      history.replaceState(null, '', window.location.pathname);\n"
            "      var aviso = document.createElement('div');\n"
            "      aviso.setAttribute('role', 'status');\n"
            "      aviso.style.cssText = 'position:fixed;left:16px;right:16px;top:16px;z-index:9999;max-width:520px;margin:auto;padding:16px 20px;border-radius:12px;background:#0a1833;color:#fff;font-weight:700;text-align:center;box-shadow:0 4px 24px rgba(0,0,0,.4)';\n"
            "      aviso.textContent = !ok ? 'Este navegador não deixou salvar a escolha.' : IGNORAR ? 'Pronto: suas visitas e cliques neste aparelho não contam mais.' : 'Pronto: este aparelho voltou a ser contado.';\n"
            "      document.body.appendChild(aviso);\n"
            "      setTimeout(function() { aviso.remove(); }, 8000);\n"
            "    })();\n"
            "    function enviar(dados) {\n"
            "      if (!TRACK_URL || IGNORAR) return;\n"
            "      var body = JSON.stringify(dados);\n"
            "      try {\n"
            "        if (navigator.sendBeacon) {\n"
            "          navigator.sendBeacon(TRACK_URL, new Blob([body], {type: 'text/plain'}));\n"
            "        } else {\n"
            "          fetch(TRACK_URL, {method: 'POST', headers: {'Content-Type': 'text/plain'}, body: body, keepalive: true, mode: 'cors'}).catch(function(){});\n"
            "        }\n"
            "      } catch (e) {}\n"
            "    }\n"
            "    // Uma visita por aba: trocar de página dentro da vitrine não conta de novo.\n"
            "    function contarVisita() {\n"
            "      if (document.visibilityState === 'hidden') {\n"
            "        document.addEventListener('visibilitychange', contarVisita, {once: true});\n"
            "        return;\n"
            "      }\n"
            "      try {\n"
            "        if (sessionStorage.getItem('visita')) return;\n"
            "        sessionStorage.setItem('visita', '1');\n"
            "      } catch (e) {}\n"
            "      try { if (document.referrer && new URL(document.referrer).hostname === window.location.hostname) return; } catch (e) {}\n"
            "      enviar({tipo: 'visita', page_path: window.location.pathname || '/', origem: ORIGEM});\n"
            "    }\n"
            "    contarVisita();\n"
            "    document.addEventListener('click', function(ev) {\n"
            "      var el = ev.target && ev.target.closest ? ev.target.closest('[data-track-click]') : null;\n"
            "      if (!el) return;\n"
            "      // Mercado Livre: troca a etiqueta da vitrine pela da rede que trouxe a pessoa.\n"
            "      var et = ETIQUETAS[ORIGEM];\n"
            f"      if (et && el.href) el.href = el.href.replace('matt_word={ML_ETIQUETAS['site']}', 'matt_word=' + et);\n"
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
            "      if (payload.deal_id === 'grupo-whatsapp' && typeof window.fbq === 'function') {\n"
            "        try { window.fbq('track', 'Lead', {content_name: 'Grupo WhatsApp'}); } catch (e) {}\n"
            "      }\n"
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
            "      enviar(payload);\n"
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

    def _copy_visual_files(self) -> None:
        """Logo do topo e fontes (hospedadas no próprio site)."""
        assets = Path(__file__).resolve().parent / "assets"
        destino = self.site_dir / "fontes"
        destino.mkdir(parents=True, exist_ok=True)
        for fonte in (assets / "fontes").glob("*"):
            shutil.copy2(fonte, destino / fonte.name)
        if (assets / "logo_topo.webp").is_file():
            shutil.copy2(assets / "logo_topo.webp", self.site_dir / "logo_topo.webp")
        # Imagem do cartão que aparece ao colar o link da vitrine no WhatsApp.
        if (assets / "capa_vitrine.jpg").is_file():
            shutil.copy2(assets / "capa_vitrine.jpg", self.site_dir / "capa_vitrine.jpg")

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

    def _links_curtos_json(self, deals: list[dict]) -> str:
        """Destino de cada /o/<nº>/<canal>, lido por workers/vitrine/_worker.js."""
        mapa: dict[str, dict] = {}
        for d in deals:
            num = achadinho_num(str(d.get("deal_id") or ""))
            url = str(d.get("url") or "")
            if not num or not url.startswith("http"):
                continue
            links = {}
            for sigla, canal in (("tg", "telegram"), ("wa", "whatsapp"), ("fb", "facebook")):
                conv = self.converter.convert(url, channel=canal)
                if conv.monetized and conv.store != "Amazon":
                    links[sigla] = conv.affiliate_url
            if links:
                mapa[str(num)] = {
                    **links, "id": d["deal_id"], "slug": d["slug"], "titulo": d["title"][:140],
                    "loja": str(d.get("source") or "Outras"), "cat": d["cat_label"], "preco": float(d.get("price") or 0),
                }
        return json.dumps(mapa, ensure_ascii=False, separators=(",", ":"))

    def _painel_json(self, deals: list[dict], data_dir: Path | None = None) -> str:
        """Data de entrada, foto e vídeo de cada nº, lidos pelo painel de cliques. Só dados que já são públicos."""
        pasta = data_dir or Path(__file__).resolve().parent / "data"

        def ler(nome: str, padrao):
            try:
                return json.loads((pasta / nome).read_text(encoding="utf-8"))
            except (OSError, ValueError):
                return padrao

        mapa: dict[str, dict] = {}
        for num, item in enumerate(ler("ofertas_fila.json", []), start=1):
            foto = str(item.get("image_url") or "")
            mapa[str(num)] = {
                "data": str(item.get("added_at") or ""), "preco": float(item.get("price") or 0),
                "foto": foto if foto.startswith("https://") else "",
            }
        for d in deals:  # fotos hospedadas no próprio site
            num, foto = achadinho_num(str(d.get("deal_id") or "")), str(d.get("image_url") or "")
            if num and str(num) in mapa and foto.startswith("/"):
                mapa[str(num)]["foto"] = f"{self.base_url}{foto}"
        for deal_id, redes in ler("social_log.json", {}).items():
            yt, num = (redes or {}).get("youtube") or {}, achadinho_num(str(deal_id))
            if num and str(num) in mapa and str(yt.get("url") or "").startswith("https://"):
                mapa[str(num)]["video"] = {"url": yt["url"], "data": str(yt.get("scheduled_for") or yt.get("uploaded_at") or "")}
        return json.dumps(mapa, ensure_ascii=False, separators=(",", ":"))

    def _entrada_whatsapp_html(self, nome: str) -> str:
        """Página mínima com a capa do link; quem toca cai na home com a origem WhatsApp."""
        meta = self._social_meta(
            "Ofertas de 5 lojas num lugar só",
            "Mercado Livre, Amazon, Magalu, Shopee e Netshoes. Grátis e sem cadastro.",
            f"{self.base_url}/{nome}",
            "/capa_vitrine.jpg",
        )
        # no-referrer: a home conta esta entrada como visita nova.
        return f"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>Ofertas de 5 lojas num lugar só</title>
{meta}  <meta property="og:image:type" content="image/jpeg">
  <meta property="og:image:width" content="1200">
  <meta property="og:image:height" content="630">
  <meta name="robots" content="noindex">
  <meta name="referrer" content="no-referrer">
  <script>try {{ sessionStorage.setItem('origem', 'whatsapp'); }} catch (e) {{}} location.replace('/');</script>
</head>
<body><p><a href="/">Ver as ofertas da vitrine</a></p></body>
</html>
"""

    def _pagina_grupo_html(self, enriched: list[dict] | None = None) -> str:
        """Página dedicada de captura para o Grupo VIP de ofertas no WhatsApp (/grupo)."""
        title = "Grupo Grátis de Ofertas no WhatsApp — Achadinhos e Ofertas Relâmpago"
        desc = "Receba os melhores descontos conferidos do Mercado Livre, Shopee, Magalu e Amazon direto no WhatsApp. Grupo fechado, sem spam e grátis."
        meta = self._social_meta(title, desc, f"{self.base_url}/grupo", "/capa_vitrine.jpg")
        btn_zap = self._botao_grupo("pagina-grupo", "Entrar grátis no grupo agora")
        btn_zap_rodape = self._botao_grupo("pagina-grupo", "Quero receber ofertas assim no WhatsApp")
        tg_link = (self.settings.channel_invite_link or "").strip()
        tg_html = (
            f'<a class="sec-link" href="{html.escape(tg_link)}" target="_blank" rel="noopener">Prefere o Telegram? Entrar no canal</a>'
            if tg_link
            else ""
        )

        # Seleciona até 3 ofertas recentes com desconto real para dar prova visual imediata.
        recentes = [
            d for d in (enriched or [])[:25]
            if float(d.get("price") or 0) > 0
        ]
        recentes.sort(
            key=lambda d: (
                1 if str(d.get("image_url") or "").strip() else 0,
                int(d.get("discount_percent") or 0),
            ),
            reverse=True,
        )
        amostras = recentes[:3]
        exemplos_itens: list[str] = []
        for d in amostras:
            t_txt = html.escape(str(d.get("title") or "Oferta")[:72])
            loja_txt = html.escape(str(d.get("source") or ""))
            preco = float(d.get("price") or 0)
            orig = float(d.get("original_price") or 0)
            disc = int(d.get("discount_percent") or 0)
            img_url = str(d.get("image_url") or "").strip()
            img_html = (
                f'<img class="ex-img" src="{html.escape(img_url)}" width="64" height="64" alt="" loading="lazy" referrerpolicy="no-referrer">'
                if img_url
                else '<span class="ex-img ex-ph" aria-hidden="true">🔥</span>'
            )
            old_html = f'<span class="ex-old">{html.escape(format_brl(orig))}</span> ' if orig > preco > 0 else ""
            disc_html = f' <span class="ex-off">-{disc}% OFF</span>' if disc > 0 else ""
            exemplos_itens.append(
                '<li class="ex-item">'
                f"{img_html}"
                '<div class="ex-info">'
                f'<div class="ex-tit">{t_txt}</div>'
                f'<div class="ex-meta">{loja_txt}</div>'
                f'<div class="ex-preco">{old_html}<strong>{html.escape(format_brl(preco))}</strong>{disc_html}</div>'
                "</div>"
                "</li>"
            )
        exemplos_html = (
            '<div class="grupo-exemplos">'
            "<h2>Veja o que acabou de sair hoje no grupo</h2>"
            f'<ul class="ex-lista">{"".join(exemplos_itens)}</ul>'
            f'<div class="grupo-cta" style="margin-top:1.1rem">{btn_zap_rodape}</div>'
            "</div>"
            if exemplos_itens
            else ""
        )

        return f"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
  <meta charset="UTF-8">
  <meta name="viewport" content="width=device-width, initial-scale=1.0">
  <title>{html.escape(title)}</title>
  <meta name="description" content="{html.escape(desc)}">
  <link rel="canonical" href="{html.escape(self.base_url)}/grupo">
{meta}{self._analytics_head_html()}  <style>
    {BASE_CSS}
    .grupo-wrap {{ max-width:640px; margin:1.5rem auto 2.5rem; padding:0 1rem; }}
    .grupo-card {{ background:var(--papel); border:1px solid var(--linha); border-radius:20px; padding:1.8rem 1.35rem; text-align:center; box-shadow:0 8px 28px rgba(10,23,51,.08); }}
    .grupo-logo {{ width:68px; height:68px; border-radius:16px; margin-bottom:.8rem; }}
    .grupo-tag {{ display:inline-block; background:#e7fbf1; color:var(--verde-esc); font-weight:700; font-size:.88rem; padding:.3rem .8rem; border-radius:999px; margin-bottom:.7rem; }}
    .grupo-card h1 {{ font-family:"Barlow Condensed",Barlow,sans-serif; font-size:2.2rem; line-height:1.05; color:var(--marinho); margin-bottom:.6rem; }}
    .grupo-sub {{ color:var(--suave); font-size:1.05rem; margin-bottom:1.2rem; }}
    .grupo-lista {{ list-style:none; text-align:left; max-width:440px; margin:0 auto 1.3rem; display:grid; gap:.55rem; font-weight:600; font-size:.96rem; }}
    .grupo-lista li {{ background:var(--fundo); padding:.65rem .95rem; border-radius:12px; }}
    .grupo-cta {{ display:grid; gap:.75rem; justify-items:center; }}
    .grupo-cta .zap-btn {{ width:100%; max-width:440px; background:var(--verde); color:var(--marinho); }}
    .grupo-cta .zap-btn svg {{ color:var(--marinho); }}
    .grupo-cta .zap-btn:hover {{ background:#14bc6d; }}
    .grupo-exemplos {{ margin-top:1.7rem; padding-top:1.4rem; border-top:1px solid var(--linha); text-align:left; }}
    .grupo-exemplos h2 {{ font-family:"Barlow Condensed",Barlow,sans-serif; font-size:1.5rem; color:var(--marinho); text-align:center; margin-bottom:.9rem; }}
    .ex-lista {{ list-style:none; display:grid; gap:.7rem; }}
    .ex-item {{ display:grid; grid-template-columns:64px minmax(0,1fr); gap:.8rem; align-items:center; background:var(--fundo); padding:.7rem; border-radius:14px; border:1px solid var(--linha); }}
    .ex-img {{ width:64px; height:64px; border-radius:10px; background:#fff; object-fit:contain; border:1px solid var(--linha); display:block; }}
    .ex-ph {{ display:grid; place-items:center; font-size:1.5rem; }}
    .ex-tit {{ font-weight:700; font-size:.95rem; line-height:1.25; color:var(--marinho); }}
    .ex-meta {{ font-size:.82rem; color:var(--suave); margin:.15rem 0; }}
    .ex-preco {{ font-size:1rem; display:flex; flex-wrap:wrap; align-items:baseline; gap:.35rem; }}
    .ex-old {{ text-decoration:line-through; color:var(--suave); font-size:.86rem; }}
    .ex-preco strong {{ color:var(--verde-esc); font-size:1.12rem; }}
    .ex-off {{ background:var(--laranja); color:var(--marinho); font-weight:700; font-size:.78rem; padding:.1rem .45rem; border-radius:6px; }}
    .sec-link {{ color:var(--suave); font-weight:600; text-decoration:underline; font-size:.96rem; }}
    .grupo-aviso {{ margin-top:1.3rem; font-size:.84rem; color:var(--suave); }}
  </style>
</head>
<body>
  <main class="grupo-wrap">
    <section class="grupo-card">
      <img class="grupo-logo" src="/logo_topo.webp" width="68" height="68" alt="Achadinhos e Ofertas Relâmpago">
      <div class="grupo-tag">GRÁTIS · GRUPO FECHADO · SEM SPAM</div>
      <h1>Receba achadinhos e ofertas relâmpago antes de acabar</h1>
      <p class="grupo-sub">Selecionamos os maiores descontos reais do Mercado Livre, Shopee, Magalu, Amazon e Netshoes todos os dias.</p>
      <ul class="grupo-lista">
        <li>✅ Só ofertas conferidas e produtos bem avaliados</li>
        <li>🔕 Grupo silencioso (só administradores enviam ofertas)</li>
        <li>🚪 100% gratuito — entre agora e saia quando quiser</li>
      </ul>
      <div class="grupo-cta">
        {btn_zap}
      </div>
      {exemplos_html}
      <div class="grupo-cta" style="margin-top:1rem">
        <a class="sec-link" href="/">Ver todas as ofertas na vitrine agora</a>
        {tg_html}
      </div>
      <p class="grupo-aviso">Links de afiliado (#publi). Promoções por tempo limitado: o preço pode mudar a qualquer momento.</p>
    </section>
  </main>
{self._click_tracker_script()}
</body>
</html>
"""

    def _amazon_coupons_button_html(self) -> str:
        conv = self.converter.convert("https://www.amazon.com.br/cupons", channel="site")
        if not conv.monetized:
            return ""
        url = html.escape(conv.affiliate_url)
        return (
            f'<a class="tg-btn cupons" href="{url}" '
            'target="_blank" rel="nofollow sponsored noopener">Ver cupons ativos na Amazon</a>'
        )

    def _whatsapp_buttons_html(self) -> str:
        btns: list[str] = []
        for link, texto, extra in (
            (self.settings.whatsapp_group_link, "Entrar no grupo do WhatsApp", " zap"),
            (self.settings.whatsapp_channel_link, "Seguir o canal do WhatsApp", ""),
        ):
            if link:
                btns.append(f'<a class="tg-btn{extra}" href="{html.escape(link)}" target="_blank" rel="noopener">{texto}</a>')
        return "\n      ".join(btns)

    BALAO = (
        '<svg viewBox="0 0 24 24" width="26" height="26" aria-hidden="true"><path fill="currentColor" '
        'd="M4 3h16a2 2 0 0 1 2 2v11a2 2 0 0 1-2 2h-8l-5 4v-4H4a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2zm3 5v2h10V8zm0 4v2h7v-2z"/></svg>'
    )

    def _botao_grupo(self, local: str, texto: str, classe: str = "zap-btn") -> str:
        """Botão do grupo do WhatsApp; o toque é contado no painel (loja "WhatsApp", fora do ranking de produtos)."""
        link = (self.settings.whatsapp_group_link or self.settings.whatsapp_channel_link or "").strip()
        if not link:
            return ""
        return (
            f'<a class="{classe}" href="{html.escape(link)}" target="_blank" rel="noopener" data-track-click="1" '
            f'data-deal-id="grupo-whatsapp" data-deal-slug="grupo-whatsapp" data-deal-title="Grupo do WhatsApp" '
            f'data-deal-store="WhatsApp" data-cta-loc="{local}">{self.BALAO}<span>{texto}</span></a>'
        )

    def _topo_html(self, titulo_tag: str = "p", busca_viva: bool = False) -> str:
        """Faixa do WhatsApp + cabeçalho com a busca pelo número do vídeo (igual em todas as páginas)."""
        wa_link = (self.settings.whatsapp_group_link or self.settings.whatsapp_channel_link or "").strip()
        tg_link = (self.settings.channel_invite_link or "").strip()
        tg_html = (
            f'<a class="zap-tg" href="{html.escape(tg_link)}" target="_blank" rel="noopener">Prefere o Telegram? Entre no canal</a>'
            if tg_link
            else ""
        )
        faixa = (
            '<section class="zap" aria-label="Grupo de ofertas no WhatsApp"><div class="zap-in">'
            '<div><p class="zap-tit">Entre no grupo de ofertas do WhatsApp</p>'
            '<p class="zap-sub">Achadinhos direto no seu celular. É grátis e você sai quando quiser.</p></div>'
            f'<div class="zap-acao">{self._botao_grupo("topo", "Entrar no grupo agora")}{tg_html}</div>'
            "</div></section>\n  "
            if wa_link
            else ""
        )
        classe = ' class="brand-title"' if titulo_tag == "p" else ""
        viva = ' oninput="applyFilters()"' if busca_viva else ""
        envio = ' onsubmit="event.preventDefault();applyFilters();document.getElementById(\'lista\').scrollIntoView()"' if busca_viva else ""
        return f"""{faixa}<header class="topo"><div class="topo-in">
    <a class="marca" href="/"><img src="/logo_topo.webp" width="48" height="48" alt=""><{titulo_tag}{classe}>Achadinhos e Ofertas Relâmpago</{titulo_tag}></a>
    <form class="busca" action="/" role="search"{envio}>
      <input id="q" name="q" type="search" enterkeyhint="search" aria-label="Número do vídeo ou nome do produto" placeholder="Nº do vídeo ou produto"{viva}>
      <button>Buscar</button>
    </form>
  </div></header>"""

    def _lado_html(self) -> str:
        invite = html.escape(self.settings.channel_invite_link)
        return f"""<aside class="lado">
      <h2>Não perca a próxima oferta</h2>
      <p>Avisamos assim que entra um achadinho novo. É grátis.</p>
      {self._whatsapp_buttons_html()}
      <a class="tg-btn" href="{invite}" target="_blank" rel="noopener">Entrar no Telegram</a>
      <a class="tg-btn" href="https://t.me/agente_ofertas_br_bot" target="_blank" rel="noopener">Pedir um produto ao robô</a>
    </aside>"""

    # Mostra "há 3 h" / "há 2 dias" a partir da hora em que a oferta entrou e copia cupons ao clicar.
    TEMPO_SCRIPT = """  <script>
    document.querySelectorAll('[data-ts]').forEach(function (e) {
      var h = Math.floor((Date.now() - Date.parse(e.dataset.ts)) / 36e5);
      if (h >= 0) e.textContent = h < 1 ? 'agora há pouco' : h < 24 ? 'há ' + h + ' h' : h < 48 ? 'há 1 dia' : 'há ' + Math.floor(h / 24) + ' dias';
    });
    document.addEventListener('click', function (ev) {
      var btn = ev.target.closest('[data-copy-coupon]');
      if (!btn) return;
      var code = btn.dataset.copyCoupon || '';
      if (navigator.clipboard && code) navigator.clipboard.writeText(code).catch(function () {});
      var orig = btn.textContent;
      btn.textContent = 'Copiado!';
      setTimeout(function () { btn.textContent = orig; }, 1800);
    });
  </script>"""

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

        badge = f'<span class="badge">{discount}% OFF</span>' if discount > 0 else ""
        num = achadinho_num(str(d.get("deal_id") or ""))
        num_html = f'<span class="num">nº {num}</span>' if num else ""
        coupon = str(d.get("coupon") or d.get("cupom") or "").strip()
        coupon_note = str(d.get("coupon_note") or d.get("cupom_obs") or "").strip()
        coupon_html = ""
        if coupon:
            c_safe = html.escape(coupon)
            obs_html = f'<span class="cupom-obs">{html.escape(coupon_note)}</span>' if coupon_note else ""
            coupon_html = (
                f'<div class="cupom-row">'
                f'<span class="cupom-pill">🎟️ Cupom: <code>{c_safe}</code>'
                f'<button type="button" class="cupom-copy" data-copy-coupon="{c_safe}">Copiar</button></span>'
                f"{obs_html}</div>"
            )
        search_parts = [title.lower()]
        if num:
            search_parts.append(f"nº {num} n{num} #{num} {num}")
        if coupon:
            search_parts.append(f"cupom {html.escape(coupon.lower())}")
        search_key = " ".join(search_parts)
        video_badge = '<span class="badge-video">Visto no Vídeo</span>' if d.get("featured_video") else ""
        ts = str(d.get("added_at") or "").strip()
        quando = f'<span class="quando" data-ts="{html.escape(ts)}"></span>' if ts else ""
        old_price_html = (
            f'<span class="old-price">{format_brl(float(orig))}</span>'
            if orig and float(orig) > price > 0
            else ""
        )
        price_html = format_brl(price) if price > 0 else "Ver preço atualizado"
        img_url = str(d.get("image_url") or "").strip()
        img_html = (
            f'<a class="foto" href="{page_path}"><img class="thumb" src="{html.escape(img_url)}" alt="{title}" loading="lazy" referrerpolicy="no-referrer"></a>'
            if img_url.startswith(("http", "/"))
            else '<span class="foto"><span class="sem-foto" style="display:block"></span></span>'
        )

        return f"""
        <article class="card" data-title="{search_key}" data-store="{html.escape(source_raw.lower())}" data-discount="{discount}" data-price="{price:.2f}" data-order="{order_idx}">
          {img_html}
          <div class="card-top">{num_html}<span class="store">{source}</span>{video_badge}{quando}</div>
          <h2><a href="{page_path}">{title}</a></h2>
          <div class="pricing">
            <span class="price">{price_html}</span>
            {old_price_html}
            {badge}
            {coupon_html}
          </div>
          <a class="btn" href="{aff_url}" target="_blank" rel="nofollow sponsored noopener" {SiteBuilder._track_attrs(d, "card")}>{SiteBuilder._store_cta(source_raw)}</a>
        </article>
        """

    def _render_category_nav(self, categories: dict[str, tuple[str, list[dict]]], atual: str = "") -> str:
        pills = ['<a class="cat-pill" href="/">Todas as ofertas</a>']
        for slug, (label, items) in categories.items():
            pills.append(
                f'<a class="cat-pill{" active" if slug == atual else ""}" href="/categoria/{slug}/">{html.escape(label)} ({len(items)})</a>'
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
            '<h2 class="section-title">Veja também</h2><div class="grid">'
            + "".join(self._render_card(r) for r in related)
            + "</div>"
            if related
            else ""
        )

        old_html = (
            f'<span class="old-price">{format_brl(float(orig))}</span>'
            if orig and float(orig) > price > 0
            else ""
        )
        num = achadinho_num(str(deal.get("deal_id") or ""))
        num_html = f'<span class="num">nº {num}</span>' if num else ""
        savings_html = (
            f"<p>Você economiza <strong>{format_brl(float(orig) - price)}</strong>.</p>"
            if orig and float(orig) > price > 0
            else ""
        )
        coupon = str(deal.get("coupon") or deal.get("cupom") or "").strip()
        coupon_note = str(deal.get("coupon_note") or deal.get("cupom_obs") or "").strip()
        coupon_detail_html = ""
        if coupon:
            c_safe = html.escape(coupon)
            obs_html = f'<span class="cupom-obs">{html.escape(coupon_note)}</span>' if coupon_note else ""
            coupon_detail_html = (
                f'<div class="cupom-detail">'
                f'<span>🎟️ Use o cupom:</span> <code>{c_safe}</code> '
                f'<button type="button" class="cupom-copy" data-copy-coupon="{c_safe}">Copiar cupom</button>'
                f"{obs_html}</div>"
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
  {self._topo_html()}
  <main class="corpo">
    <nav class="breadcrumb" aria-label="Você está em"><a href="/">Início</a> › <a href="/categoria/{deal['cat_slug']}/">{html.escape(deal['cat_label'])}</a></nav>
    <div class="colunas"><div>
    <article class="detail-box">
      {detail_img_html}
      <div>
        <div class="card-top">{num_html}<span class="store">{source}</span></div>
        <h1>{title}</h1>
        <div class="pricing"><span class="price">{price_str}</span>{old_html}{f'<span class="badge">{discount}% OFF</span>' if discount > 0 else ''}</div>
        {savings_html}
        {coupon_detail_html}
        <a class="btn" href="{aff_url}" target="_blank" rel="nofollow sponsored noopener" {self._track_attrs(deal, "detail")}>{self._store_cta(str(deal.get("source", "")))}</a>
        <p>Promoção por tempo limitado. O preço e o estoque são da loja e podem mudar a qualquer momento. Atualizado em {updated_at}.</p>
      </div>
    </article>
    {related_html}
    </div>
    {self._lado_html()}
    </div>
  </main>
  <div class="sticky-cta" aria-label="Compra rápida">
    <span class="sticky-price">{price_str}</span>
    <a class="btn" href="{aff_url}" target="_blank" rel="nofollow sponsored noopener" {self._track_attrs(deal, "sticky")}>{self._store_cta(str(deal.get("source", "")))}</a>
  </div>
  <footer>
    Links de afiliado: ao comprar pelos links acima, o canal pode receber uma comissão sem custo extra para você.{self.LEGAL_FOOTER}
  </footer>
{self.TEMPO_SCRIPT}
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
  {self._topo_html()}
  <main class="corpo">
    <h1 class="titulo-pag">Ofertas de {label_safe}</h1>
    <p class="head-note">Amazon, Mercado Livre e Shopee. Links de afiliado (#publi). Promoção por tempo limitado: o preço pode mudar a qualquer momento. Atualizado {updated_at}.</p>
    {self._render_category_nav(categories, cat_slug)}
    <div class="colunas"><div class="grid">{cards}</div>
    {self._lado_html()}</div>
  </main>
  {self._botao_grupo("fixo", "Entrar no grupo do WhatsApp", "zap-fixo")}
  <footer>
    Links de afiliado: ao comprar pelos links acima, o canal pode receber uma comissão sem custo extra para você.{self.LEGAL_FOOTER}
  </footer>
{self.TEMPO_SCRIPT}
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
<p>Contamos as visitas e os cliques nas ofertas (produto, loja, horário e rede de origem, como TikTok ou WhatsApp).
Nos cliques, guardamos também o país e o nome da operadora de internet, para separar pessoas de robôs.
Não gravamos o endereço IP nem nada que identifique a pessoa.</p>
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
  .legal a {{ color:#1550c0; }}</style>
</head>
<body>
  {self._topo_html()}
  <div class="legal" style="padding-bottom:0"><h1 class="titulo-pag">{title}</h1></div>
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

    def _mais_clicados_html(self, enriched: list[dict], nums: list[int] | None) -> str:
        """Faixa do topo da home com os mais clicados dos últimos 7 dias, na ordem do painel."""
        por_num = {achadinho_num(str(d.get("deal_id") or "")): d for d in enriched}
        escolhidos = [por_num[n] for n in nums or [] if n in por_num][:6]
        if len(escolhidos) < 3:
            return ""
        return (
            '<section class="spotlight clicados-spotlight" aria-label="Ofertas mais clicadas nos últimos 7 dias">'
            '<h2 class="spotlight-title">Mais clicados da semana</h2>'
            f'<div class="tira">{"".join(self._render_card(d) for d in escolhidos)}</div>'
            "</section>"
        )

    def build(self, deals: list[dict], mais_clicados: list[int] | None = None) -> Path:
        self.site_dir.mkdir(parents=True, exist_ok=True)
        self._copy_product_images()
        self._copy_visual_files()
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
                '<section class="spotlight video-spotlight" aria-label="Ofertas vistas nos vídeos">'
                '<h2 class="spotlight-title">Dos vídeos de hoje</h2>'
                f'<div class="tira">{video_cards}</div>'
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
            coupons_row = f'<div>{coupons_btn}</div>' if coupons_btn else ""
            amazon_spotlight_html = (
                '<section class="spotlight amazon-spotlight" aria-label="Mais vendidos da Amazon">'
                '<h2 class="spotlight-title">Mais vendidos da Amazon</h2>'
                f"{coupons_row}"
                f'<div class="tira">{amz_cards}</div>'
                "</section>"
            )

        cards_html = [self._render_card(d) for d in enriched]
        botao_convite = self._botao_grupo("lista", "Entrar no grupo")
        convite_html = (
            f'<aside class="convite" id="convite"><p>Gostou destas ofertas? Tem mais no grupo do WhatsApp</p>{botao_convite}</aside>'
            if botao_convite and len(enriched) > 5
            else ""
        )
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
        home_social = self._social_meta(home_title, home_desc, f"{self.base_url}/", "/capa_vitrine.jpg", og_type="website")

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
  {self._topo_html("h1", busca_viva=True)}
  <main class="corpo">
    <p class="head-note">Links de afiliado (#publi). Promoção por tempo limitado: o preço pode mudar a qualquer momento. Atualizado {updated_at}.</p>
    {self._mais_clicados_html(enriched, mais_clicados)}
    {video_spotlight_html}
    {self._render_category_nav(categories)}
    <div class="colunas"><div id="lista">
      <div class="controls-bar" role="group" aria-label="Filtrar por loja">
        <button type="button" class="cat-pill active" data-store-filter="all">Todas as lojas</button>
        <button type="button" class="cat-pill" data-store-filter="mercado livre">Mercado Livre</button>
        <button type="button" class="cat-pill" data-store-filter="amazon">Amazon</button>
        <button type="button" class="cat-pill" data-store-filter="magazine luiza">Magalu</button>
        <button type="button" class="cat-pill" data-store-filter="netshoes">Netshoes</button>
        <button type="button" class="cat-pill" data-store-filter="shopee">Shopee</button>
      </div>
      <input type="hidden" id="sortSelect" value="recent">
      <div class="abas" role="group" aria-label="Ordenar ofertas">
        <button type="button" class="aba active" data-ordem="recent" aria-pressed="true">Mais recentes</button>
        <button type="button" class="aba" data-ordem="discount" aria-pressed="false">Maior desconto</button>
        <button type="button" class="aba" data-ordem="price" aria-pressed="false">Menor preço</button>
      </div>
      <div class="grid" id="grid">
        {"".join(cards_html)}
        {convite_html}
      </div>
      <p class="empty" id="vazio" hidden>Nenhuma oferta encontrada. Confira o número ou tente uma palavra mais curta, como “ventilador”.</p>
      <button type="button" class="btn mais" id="mais" hidden>Mostrar mais ofertas</button>
    </div>
    {self._lado_html()}</div>
    {amazon_spotlight_html}
  </main>
  {self._botao_grupo("fixo", "Entrar no grupo do WhatsApp", "zap-fixo")}
  <footer>
    Links de afiliado: ao comprar pelos links acima, o canal pode receber uma comissão sem custo extra para você.{self.LEGAL_FOOTER}
  </footer>
  <script>
    const PASSO = 30;
    let currentStore = 'all', limite = PASSO;
    const $ = id => document.getElementById(id);
    function marcar(sel, btn) {{
      document.querySelectorAll(sel).forEach(b => {{ b.classList.toggle('active', b === btn); b.setAttribute('aria-pressed', b === btn); }});
    }}
    function setStoreFilter(store, btn) {{ currentStore = store; marcar('[data-store-filter]', btn); limite = PASSO; applyFilters(true); }}
    document.querySelectorAll('[data-store-filter]').forEach(b => b.onclick = () => setStoreFilter(b.dataset.storeFilter, b));
    document.querySelectorAll('[data-ordem]').forEach(b => b.onclick = () => {{ $('sortSelect').value = b.dataset.ordem; marcar('[data-ordem]', b); limite = PASSO; applyFilters(true); }});
    $('mais').onclick = () => {{ limite += PASSO; applyFilters(true); }};
    function applyFilters(manter) {{
      if (!manter) limite = PASSO;
      const term = $('q').value.toLowerCase().trim();
      const num = term.replace(/^(n[ºo°]?\\s*|#)/, '');
      document.querySelectorAll('.spotlight,.nav-cats').forEach(sec => sec.hidden = !!term);
      const sortBy = $('sortSelect').value, grid = $('grid');
      const cards = Array.from(grid.querySelectorAll('.card'));
      cards.sort((a, b) => {{
        if (sortBy === 'discount') return Number(b.dataset.discount) - Number(a.dataset.discount);
        if (sortBy === 'price') return Number(a.dataset.price) - Number(b.dataset.price);
        return Number(a.dataset.order) - Number(b.dataset.order);
      }});
      let achou = 0;
      cards.forEach(c => {{
        const matchTerm = !term || (/^\\d+$/.test(num) ? c.dataset.title.split(' ').includes(num) : c.dataset.title.includes(term));
        const ok = matchTerm && (currentStore === 'all' || c.dataset.store === currentStore);
        if (ok) achou++;
        c.hidden = !ok || achou > limite;
        grid.appendChild(c);
      }});
      const convite = $('convite');
      if (convite) {{
        const vistos = cards.filter(c => !c.hidden);
        convite.hidden = vistos.length < 5;
        if (vistos.length >= 5) vistos[4].after(convite);
      }}
      $('vazio').hidden = achou > 0 || !cards.length;
      $('mais').hidden = achou <= limite;
    }}
    (function initFromQuery() {{
      const params = new URLSearchParams(window.location.search);
      const q = (params.get('q') || '').trim();
      const loja = (params.get('loja') || '').toLowerCase().trim();
      if (q) document.getElementById('q').value = q;
      if (loja) {{
        const btn = document.querySelector('[data-store-filter="' + loja + '"]');
        if (btn) setStoreFilter(loja, btn);
      }} else {{
        applyFilters();
      }}
    }})();
  </script>
{self.TEMPO_SCRIPT}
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
        (self.site_dir / "o.json").write_text(self._links_curtos_json(enriched), encoding="utf-8")
        (self.site_dir / "painel.json").write_text(self._painel_json(enriched), encoding="utf-8")
        for nome in self.WHATSAPP_PATHS:
            (self.site_dir / nome / "index.html").unlink(missing_ok=True)
            # Arquivo na raiz (wa.html): o Cloudflare abre /wa direto, sem redirecionar para /wa/.
            (self.site_dir / f"{nome}.html").write_text(self._entrada_whatsapp_html(nome), encoding="utf-8")
        (self.site_dir / "grupo.html").write_text(self._pagina_grupo_html(enriched), encoding="utf-8")
        sitemap_urls.append((f"{self.base_url}/grupo", "weekly", "0.9"))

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
