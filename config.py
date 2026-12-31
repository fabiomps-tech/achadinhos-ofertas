"""Carregamento de configurações a partir do arquivo .env (sem dependências externas)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent


def load_dotenv(env_path: Path | None = None) -> None:
    """Lê variáveis de um arquivo .env e carrega em os.environ se ainda não definidas."""
    path = env_path or (BASE_DIR / ".env")
    if not path.exists():
        return

    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


def _env_bool(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "sim", "on"}


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        return int(raw.strip())
    except ValueError:
        return default


def _env_list(name: str, default: list[str] | None = None) -> list[str]:
    raw = os.getenv(name, "")
    items = [item.strip() for item in raw.split(",") if item.strip()]
    if items:
        return items
    return list(default or [])


def _env_map(name: str) -> dict[str, str]:
    """Lê "canal:valor,canal2:valor2" em um dicionário (canal em minúsculas)."""
    result: dict[str, str] = {}
    for item in os.getenv(name, "").split(","):
        if ":" not in item:
            continue
        key, value = item.split(":", 1)
        key, value = key.strip().lower(), value.strip()
        if key and value:
            result[key] = value
    return result


# Painel de cliques (workers/painel). Endereço público; a leitura exige senha ou token.
DEFAULT_CLICK_TRACKER_URL = "https://painel-achadinhos.pages.dev"


@dataclass
class Settings:
    telegram_bot_token: str = ""
    telegram_channel_id: str = ""
    telegram_admin_id: str = ""
    channel_invite_link: str = "https://t.me/seu_canal_de_ofertas"

    amazon_affiliate_tag: str = "seucanal-20"
    # IDs de rastreamento da Amazon por canal (ex.: {"telegram": "x-tg-20"}).
    # Canal sem ID próprio usa amazon_affiliate_tag.
    amazon_tracking_ids: dict[str, str] = field(default_factory=dict)
    ml_affiliate_matt_tool: str = ""
    ml_affiliate_matt_word: str = ""
    ml_access_token: str = ""
    shopee_affiliate_id: str = ""
    magalu_store_slug: str = ""
    magalu_auto_coupon: bool = True
    magalu_coupon_tiers: str = ""
    rakuten_publisher_id: str = ""

    watch_keywords: list[str] = field(
        default_factory=lambda: [
            "airfryer",
            "fone bluetooth",
            "smartwatch",
            "notebook",
            "ssd",
            "echo dot",
            "kindle",
            "monitor gamer",
        ]
    )
    rss_feeds: list[str] = field(default_factory=list)
    min_discount_percent: int = 15
    max_posts_per_cycle: int = 3
    interval_minutes: int = 60
    max_feed_posts_per_day: int = 3
    store_priority: list[str] = field(
        default_factory=lambda: ["Magazine Luiza", "Shopee", "Mercado Livre", "Netshoes", "Amazon"]
    )
    paused_stores: list[str] = field(default_factory=list)

    gemini_api_key: str = ""
    site_url: str = "https://vitrineachadinhos.pages.dev"
    google_site_verification: str = ""
    ga4_measurement_id: str = ""
    meta_pixel_id: str = ""
    click_tracker_url: str = ""
    click_tracker_token: str = ""
    bluesky_handle: str = ""
    bluesky_app_password: str = ""
    whatsapp_channel_link: str = "https://whatsapp.com/channel/0029Vb9ltGXKQuJLGHRsC03H"
    whatsapp_group_link: str = "https://chat.whatsapp.com/BOwH39MKMG02AVGPok0KDi"
    whatsapp_channel_name: str = "Achadinhos e Ofertas Relâmpago"
    whatsapp_group_name: str = "Achadinhos e Ofertas Relâmpago"
    auto_upload_youtube: bool = False
    yt_channel_id: str = ""
    max_youtube_per_day: int = 6
    max_instagram_per_day: int = 3
    youtube_publish_hours: list[str] = field(
        default_factory=lambda: ["11:30", "18:30", "21:00"]
    )
    tiktok_webhook_url: str = ""
    tiktok_client_key: str = ""
    tiktok_client_secret: str = ""
    tiktok_redirect_port: int = 3455
    instagram_access_token: str = ""
    instagram_account_id: str = ""
    instagram_video_base_url: str = ""
    dry_run: bool = True

    db_path: Path = field(default_factory=lambda: BASE_DIR / "deals.db")
    output_dir: Path = field(default_factory=lambda: BASE_DIR / "output")

    @classmethod
    def from_env(cls, env_path: Path | None = None) -> "Settings":
        load_dotenv(env_path)
        return cls(
            telegram_bot_token=os.getenv("TELEGRAM_BOT_TOKEN", "").strip(),
            telegram_channel_id=os.getenv("TELEGRAM_CHANNEL_ID", "").strip(),
            telegram_admin_id=os.getenv("TELEGRAM_ADMIN_ID", "").strip(),
            channel_invite_link=os.getenv(
                "CHANNEL_INVITE_LINK", "https://t.me/seu_canal_de_ofertas"
            ).strip(),
            amazon_affiliate_tag=os.getenv("AMAZON_AFFILIATE_TAG", "seucanal-20").strip(),
            amazon_tracking_ids=_env_map("AMAZON_TRACKING_IDS"),
            ml_affiliate_matt_tool=os.getenv("ML_AFFILIATE_MATT_TOOL", "").strip(),
            ml_affiliate_matt_word=os.getenv("ML_AFFILIATE_MATT_WORD", "").strip(),
            ml_access_token=os.getenv("ML_ACCESS_TOKEN", "").strip(),
            shopee_affiliate_id=os.getenv("SHOPEE_AFFILIATE_ID", "").strip(),
            magalu_store_slug=os.getenv("MAGALU_STORE_SLUG", "").strip(),
            magalu_auto_coupon=_env_bool("MAGALU_AUTO_COUPON", True),
            magalu_coupon_tiers=os.getenv("MAGALU_COUPON_TIERS", "").strip(),
            rakuten_publisher_id=os.getenv("RAKUTEN_PUBLISHER_ID", "").strip(),
            watch_keywords=_env_list(
                "WATCH_KEYWORDS",
                [
                    "airfryer",
                    "fone bluetooth",
                    "smartwatch",
                    "notebook",
                    "ssd",
                    "echo dot",
                    "kindle",
                    "monitor gamer",
                ],
            ),
            rss_feeds=_env_list("RSS_FEEDS", []),
            min_discount_percent=_env_int("MIN_DISCOUNT_PERCENT", 15),
            max_posts_per_cycle=_env_int("MAX_POSTS_PER_CYCLE", 3),
            interval_minutes=_env_int("INTERVAL_MINUTES", 60),
            max_feed_posts_per_day=_env_int("MAX_FEED_POSTS_PER_DAY", 3),
            store_priority=_env_list("STORE_PRIORITY", ["Magazine Luiza", "Shopee", "Mercado Livre", "Netshoes", "Amazon"]),
            paused_stores=[x for x in _env_list("PAUSED_STORES", []) if x.lower() != "nenhuma"],
            gemini_api_key=os.getenv("GEMINI_API_KEY", "").strip(),
            site_url=os.getenv("SITE_URL", "https://vitrineachadinhos.pages.dev").strip().rstrip("/"),
            google_site_verification=os.getenv("GOOGLE_SITE_VERIFICATION", "").strip(),
            ga4_measurement_id="".join(os.getenv("GA4_MEASUREMENT_ID", "").split()),
            meta_pixel_id="".join(os.getenv("META_PIXEL_ID", "").split()),
            click_tracker_url="".join((os.getenv("CLICK_TRACKER_URL") or DEFAULT_CLICK_TRACKER_URL).split()).rstrip("/"),
            click_tracker_token="".join(os.getenv("CLICK_TRACKER_TOKEN", "").split()),
            bluesky_handle=os.getenv("BLUESKY_HANDLE", "").strip(),
            bluesky_app_password=os.getenv("BLUESKY_APP_PASSWORD", "").strip(),
            whatsapp_channel_link=(
                os.getenv("WHATSAPP_CHANNEL_LINK", "https://whatsapp.com/channel/0029Vb9ltGXKQuJLGHRsC03H").strip()
                or "https://whatsapp.com/channel/0029Vb9ltGXKQuJLGHRsC03H"
            ),
            whatsapp_group_link=(
                os.getenv("WHATSAPP_GROUP_LINK", "https://chat.whatsapp.com/BOwH39MKMG02AVGPok0KDi").strip()
                or "https://chat.whatsapp.com/BOwH39MKMG02AVGPok0KDi"
            ),
            whatsapp_channel_name=(
                os.getenv("WHATSAPP_CHANNEL_NAME", "Achadinhos e Ofertas Relâmpago").strip()
                or "Achadinhos e Ofertas Relâmpago"
            ),
            whatsapp_group_name=(
                os.getenv("WHATSAPP_GROUP_NAME", "Achadinhos e Ofertas Relâmpago").strip()
                or "Achadinhos e Ofertas Relâmpago"
            ),
            auto_upload_youtube=_env_bool("AUTO_UPLOAD_YOUTUBE", False),
            yt_channel_id=os.getenv("YT_CHANNEL_ID", "").strip(),
            max_youtube_per_day=_env_int("MAX_YOUTUBE_PER_DAY", 6),
            max_instagram_per_day=_env_int("MAX_INSTAGRAM_PER_DAY", 3),
            youtube_publish_hours=_env_list(
                "YOUTUBE_PUBLISH_HOURS", ["11:30", "18:30", "21:00"]
            ),
            tiktok_webhook_url=os.getenv("TIKTOK_WEBHOOK_URL", "").strip(),
            tiktok_client_key=os.getenv("TIKTOK_CLIENT_KEY", "").strip(),
            tiktok_client_secret=os.getenv("TIKTOK_CLIENT_SECRET", "").strip(),
            tiktok_redirect_port=_env_int("TIKTOK_REDIRECT_PORT", 3455),
            instagram_access_token=os.getenv("INSTAGRAM_ACCESS_TOKEN", "").strip(),
            instagram_account_id=os.getenv("INSTAGRAM_ACCOUNT_ID", "").strip(),
            instagram_video_base_url=os.getenv("INSTAGRAM_VIDEO_BASE_URL", "").strip().rstrip("/"),
            dry_run=_env_bool("DRY_RUN", True),
            db_path=cls._resolve_db_path(),
        )

    @staticmethod
    def _resolve_db_path() -> Path:
        raw = os.getenv("DB_PATH", "").strip()
        if not raw:
            return BASE_DIR / "deals.db"
        p = Path(raw)
        if not p.is_absolute():
            p = BASE_DIR / p
        p.parent.mkdir(parents=True, exist_ok=True)
        return p

