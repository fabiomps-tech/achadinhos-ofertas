"""Renderiza de novo, no formato atual, os vídeos de ofertas já escolhidas — SEM publicar nada.

Uso (GitHub Actions, workflow rerender_tiktok.yml):
    python rerender_tiktok.py queue_xxx_287 queue_yyy_296 ...
    python rerender_tiktok.py --today      (todas as ofertas com Short enviado hoje, UTC)
    python rerender_tiktok.py --fresh      (todas as ofertas da fila com até 24 h)

Saída: output/tiktok_prontos/<slug>.mp4 + <slug>.txt (legenda), que o workflow guarda na branch media.
Respeita as regras: preço só da fila com no máximo 24 h; vitrine como chamada; #publi; aviso de preço.
"""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone

from agent import AffiliateAgent
from config import Settings
from copywriter import format_brl
from media_generator import MediaGenerator
from scraper import achadinho_num
from site_builder import slugify
from voice_script import store_phrase


def _today_ids(agent: AffiliateAgent) -> list[str]:
    today = datetime.now(timezone.utc).date().isoformat()
    log = agent._load_social_log()
    return [
        k for k, v in log.items()
        if isinstance(v, dict) and isinstance(v.get("youtube"), dict)
        and str(v["youtube"].get("uploaded_at") or "").startswith(today)
    ]


def caption(deal, settings: Settings) -> str:
    num = achadinho_num(deal.deal_id)
    disc = f" (-{deal.discount_percent}% OFF)" if deal.discount_percent > 0 else f" {store_phrase(deal.source)}"
    num_hint = f" Procure o nº {num}." if num else ""
    return (
        f"🔥 {deal.title} por {format_brl(deal.price)}{disc}!\n"
        f"🔗 O link com desconto está na vitrine: link na bio!{num_hint}\n"
        f"📲 Reserva: ofertas no Telegram {settings.channel_invite_link}\n"
        "⏳ Promoção por tempo limitado — o preço pode mudar a qualquer momento. Confira o valor atual no link.\n"
        f"#achadinhos #ofertas #promocao #{slugify(deal.source).replace('-', '')} #tiktokmademebuyit #publi"
    )


def main(argv: list[str]) -> int:
    settings = Settings.from_env()
    agent = AffiliateAgent(settings)
    ids = _today_ids(agent) if "--today" in argv else [a for a in argv if not a.startswith("--")]
    ids += [a for a in argv if a.startswith("queue_") and a not in ids]
    if "--fresh" in argv:  # também todas as ofertas da fila com até 24 h
        ids += [d.deal_id for d in agent.hunter.load_queue_deals(max_age_hours=24)]
    if not ids:
        print("[rerender] nenhuma oferta informada")
        return 0
    fresh = {d.deal_id: d for d in agent.hunter.load_queue_deals(max_age_hours=24)}
    gen = MediaGenerator(settings)
    out_dir = settings.output_dir / "tiktok_prontos"
    out_dir.mkdir(parents=True, exist_ok=True)
    done = []
    for deal_id in dict.fromkeys(ids):
        deal = fresh.get(deal_id)
        if not deal:
            print(f"[rerender] {deal_id}: fora da fila de 24 h (preço velho) — pulado")
            continue
        agent.monetize_deal(deal, channel="tiktok")
        slug = slugify(deal.title)[:55]
        mp4 = out_dir / f"{slug}.mp4"
        gen.save_dynamic_short_video(deal, use_ai_hook_clip=False, output_path=mp4)
        (out_dir / f"{slug}.txt").write_text(caption(deal, settings), encoding="utf-8")
        done.append({"deal_id": deal_id, "num": achadinho_num(deal_id), "video": mp4.name})
        print(f"[rerender] ok nº {achadinho_num(deal_id)}: {deal.title[:60]}")
    print(json.dumps(done, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
