"""Troca os Shorts agendados no formato 'Black Friday REAL ou FALSA?' pelo video normal de achadinhos.

Para cada item: renderiza o video 3 atos, sobe no YouTube no MESMO horario agendado,
tira o agendamento do video antigo (fica privado, nao apaga) e atualiza o deals.db.
"""
from __future__ import annotations

import sqlite3
from datetime import datetime, timezone

from agent import AffiliateAgent
from config import Settings
from copywriter import format_brl
from youtube_client import YouTubeUploader, extract_dynamic_tags

# (deal_id, id do video antigo, horario agendado UTC)
ALVOS = [
    ("queue_69d14db24b11_119", "Xp8A1N9IarE", "2026-11-30T16:30:00Z"),  # Moto G17 - hoje 13:30
    ("queue_349bc1a956d3_98", "7ng3FW5Xeew", "2026-12-01T12:30:00Z"),   # Cafeteira Dolce Gusto - amanha 09:30
    ("queue_ac411e205bc0_108", "s8-SYkJ3V30", "2026-12-01T16:30:00Z"),  # Jogo de Cama LYOR - amanha 13:30
]


def desagendar(youtube, video_id: str) -> None:
    item = youtube.videos().list(part="status", id=video_id).execute()["items"][0]
    st = item["status"]
    novo = {"privacyStatus": "private"}
    if "madeForKids" in st:
        novo["selfDeclaredMadeForKids"] = st["madeForKids"]
    for k in ("license", "embeddable", "publicStatsViewable"):
        if k in st:
            novo[k] = st[k]
    youtube.videos().update(part="status", body={"id": video_id, "status": novo}).execute()


def main() -> int:
    settings = Settings.from_env()
    if settings.dry_run:
        print("[Refazer] DRY_RUN ligado: nada feito.")
        return 0
    agent = AffiliateAgent(settings)
    from media_generator import MediaGenerator

    gen = MediaGenerator(settings)
    uploader = YouTubeUploader(settings.db_path.parent)
    youtube = uploader._get_service()
    fila = {d.deal_id: d for d in agent.hunter.load_queue_deals()}
    agora = datetime.now(timezone.utc)
    erros = 0

    for idx, (deal_id, antigo, slot) in enumerate(ALVOS):
        try:
            quando = datetime.fromisoformat(slot.replace("Z", "+00:00"))
            if quando <= agora:
                print(f"[Refazer] {deal_id}: horario {slot} ja passou, pulando.", flush=True)
                continue
            deal = fila.get(deal_id)
            if deal is None:
                print(f"[Refazer] {deal_id}: oferta nao encontrada na fila, pulando.", flush=True)
                erros += 1
                continue
            deal = agent.monetize_deal(deal, channel="telegram") or deal
            print(f"[Refazer] Renderizando video 3 atos: {deal.title}", flush=True)
            video = gen.save_dynamic_short_video(
                deal, fps=30, clip_index=idx, fetch_remote_image=True, with_voiceover=True
            )
            titulo = f"{deal.title[:62]} por {format_brl(deal.price)} (-{deal.discount_percent}% OFF)"
            desc = (
                f"🔥 {deal.title}\n"
                f"💰 Por {format_brl(deal.price)} (-{deal.discount_percent}% OFF na {deal.source})\n\n"
                f"🌐 Vitrine com o link oficial: {settings.site_url}\n"
                f"📢 Canal grátis no Telegram: {settings.channel_invite_link}\n"
                f"💬 Comenta 'QUERO' para receber as melhores ofertas todos os dias!\n\n"
                f"#shorts #ofertas #achadinhos #promocao"
            )
            url = uploader.upload_short(
                video_path=video,
                title=titulo,
                description=desc,
                tags=extract_dynamic_tags(deal.title, store=deal.source),
                publish_at_iso=slot,
                store=deal.source,
            )
            print(f"[Refazer] Novo agendado p/ {slot}: {url}", flush=True)
            desagendar(youtube, antigo)
            print(f"[Refazer] Antigo https://youtube.com/shorts/{antigo} desagendado (ficou privado).", flush=True)
            with sqlite3.connect(settings.db_path) as con:
                con.execute(
                    "UPDATE published_videos SET remote_url=?, video_path=? "
                    "WHERE deal_id=? AND platform='youtube' AND remote_url LIKE ?",
                    (url, str(video), deal_id, f"%{antigo}"),
                )
        except Exception as exc:
            erros += 1
            print(f"[Refazer] ERRO em {deal_id}: {exc}", flush=True)
    print(f"[Refazer] Concluido com {erros} erro(s).", flush=True)
    return 1 if erros else 0


if __name__ == "__main__":
    raise SystemExit(main())
