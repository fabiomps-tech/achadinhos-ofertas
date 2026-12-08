"""Gerador automático de vídeo longo horizontal 16:9 (1280x720) 'Top 5 Achadinhos da Semana' para YouTube."""

from __future__ import annotations

import asyncio
import subprocess
import textwrap
from datetime import datetime
from pathlib import Path

import imageio_ffmpeg
from PIL import Image, ImageDraw

from affiliate import AffiliateConverter
from config import Settings
from copywriter import format_brl
from media_generator import _download_image, _load_font, get_store_palette
from scraper import Deal, DealHunter

W16 = 1280
H16 = 720


def _fmt_mmss(seconds: float) -> str:
    total = max(0, int(round(seconds)))
    return f"{total // 60:02d}:{total % 60:02d}"


def _probe_duration(media_path: Path, fallback: float = 10.0) -> float:
    import re

    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    res = subprocess.run([ffmpeg, "-i", str(media_path)], capture_output=True, text=True)
    m = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", res.stderr)
    if not m:
        return fallback
    return int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))


def _synth_tts(text: str, mp3_path: Path, rate: str = "+8%") -> bool:
    try:
        import edge_tts

        async def _run() -> None:
            comm = edge_tts.Communicate(text, voice="pt-BR-AntonioNeural", rate=rate)
            await comm.save(str(mp3_path))

        asyncio.run(_run())
        return mp3_path.exists() and mp3_path.stat().st_size > 500
    except Exception:
        return False


def _make_gradient_bg(top_rgb: tuple[int, int, int], bot_rgb: tuple[int, int, int]) -> Image.Image:
    import numpy as np

    y = np.linspace(0.0, 1.0, H16, dtype=np.float32)[:, None, None]
    t = np.array(top_rgb, dtype=np.float32)
    b = np.array(bot_rgb, dtype=np.float32)
    col = np.clip(t * (1.0 - y) + b * y, 0, 255).astype(np.uint8)
    arr = np.broadcast_to(col, (H16, W16, 3)).copy()
    return Image.fromarray(arr).convert("RGBA")


def _render_product_slide_16x9(
    deal: Deal,
    rank: int,
    total_items: int,
    fetch_remote_image: bool = True,
) -> Image.Image:
    top_rgb, bot_rgb, accent_rgb, _ = get_store_palette(deal.source)
    canvas = _make_gradient_bg(top_rgb, bot_rgb)
    draw = ImageDraw.Draw(canvas)

    # Barra superior discreta
    draw.rectangle((0, 0, W16, 62), fill=(10, 15, 28, 210))
    f_top = _load_font(26, bold=True)
    draw.text((36, 16), f"TOP {total_items} ACHADINHOS DA SEMANA  •  OFERTA #{rank}", font=f_top, fill="#f8fafc")
    draw.text((W16 - 370, 16), "LINKS NUMERADOS NA DESCRIÇÃO 👇", font=_load_font(22, bold=True), fill="#facc15")

    # Card branco do produto à esquerda com sombra
    cx0, cy0, cx1, cy1 = 48, 96, 548, 636
    draw.rounded_rectangle((cx0 + 12, cy0 + 14, cx1 + 12, cy1 + 14), radius=28, fill=(0, 0, 0, 115))
    draw.rounded_rectangle((cx0, cy0, cx1, cy1), radius=28, fill=(255, 255, 255, 252))

    product_img = _download_image(deal.image_url) if fetch_remote_image else None
    if product_img:
        product_img.thumbnail((440, 460), Image.Resampling.LANCZOS)
        px = cx0 + ((cx1 - cx0) - product_img.width) // 2
        py = cy0 + ((cy1 - cy0) - product_img.height) // 2
        canvas.alpha_composite(product_img, (px, py))
    else:
        draw.text((cx0 + 130, cy0 + 240), deal.source.upper(), font=_load_font(44, bold=True), fill="#0f172a")

    # Badge de posição (#5 .. #1) no canto do card
    draw.rounded_rectangle((cx0 + 18, cy0 + 18, cx0 + 118, cy0 + 82), radius=18, fill=(220, 38, 38, 245))
    draw.text((cx0 + 42, cy0 + 26), f"#{rank}", font=_load_font(40, bold=True), fill="#ffffff")

    # Lado direito: loja + desconto + título + preços + economia
    rx = 590
    f_pill = _load_font(26, bold=True)
    store_txt = f"🏬 {deal.source.upper()}"
    draw.rounded_rectangle((rx, 102, rx + 270, 150), radius=18, fill=(15, 23, 42, 220))
    draw.text((rx + 18, 112), store_txt[:22], font=f_pill, fill="#e2e8f0")

    if deal.discount_percent > 0:
        draw.rounded_rectangle((rx + 290, 102, rx + 490, 150), radius=18, fill=(220, 38, 38, 245))
        draw.text((rx + 318, 112), f"-{deal.discount_percent}% OFF", font=f_pill, fill="#ffffff")

    # Título em até 3 linhas
    f_title = _load_font(38, bold=True)
    lines = textwrap.wrap(deal.title, width=29)[:3]
    ty = 178
    for line in lines:
        draw.text((rx, ty), line, font=f_title, fill="#ffffff", stroke_width=2, stroke_fill=(0, 0, 0, 200))
        ty += 50

    # Preço antigo riscado
    py_price = max(ty + 22, 345)
    if deal.original_price and deal.original_price > deal.price > 0:
        old_str = f"De {format_brl(deal.original_price)}"
        f_old = _load_font(34, bold=False)
        ob = draw.textbbox((0, 0), old_str, font=f_old)
        draw.text((rx, py_price), old_str, font=f_old, fill="#cbd5e1")
        mid_y = py_price + (ob[3] - ob[1]) // 2 + 4
        draw.line((rx - 4, mid_y, rx + (ob[2] - ob[0]) + 8, mid_y), fill="#ef4444", width=5)
        py_price += 48

    # Preço promocional grande
    f_big = _load_font(84, bold=True)
    price_str = format_brl(deal.price) if deal.price > 0 else "VER OFERTA"
    draw.text((rx, py_price), price_str, font=f_big, fill="#22c55e", stroke_width=4, stroke_fill=(5, 46, 22, 255))

    # Selo economia
    if deal.original_price and deal.original_price > deal.price > 0:
        savings = deal.original_price - deal.price
        eco_y = py_price + 106
        draw.rounded_rectangle((rx, eco_y, rx + 430, eco_y + 56), radius=20, fill=(250, 204, 21, 245))
        draw.text((rx + 24, eco_y + 11), f"💰 ECONOMIZE {format_brl(savings)}!", font=_load_font(30, bold=True), fill="#0f172a")

    # Rodapé CTA
    draw.rounded_rectangle((rx, 610, W16 - 44, 672), radius=18, fill=(accent_rgb[0], accent_rgb[1], accent_rgb[2], 235))
    draw.text((rx + 24, 624), f"🔗 LINK #{rank} NA DESCRIÇÃO E COMENTÁRIO FIXADO", font=_load_font(24, bold=True), fill="#0f172a")

    return canvas.convert("RGB")


def _render_outro_slide_16x9(settings: Settings) -> Image.Image:
    canvas = _make_gradient_bg((15, 23, 42), (30, 58, 138))
    draw = ImageDraw.Draw(canvas)
    f_h1 = _load_font(56, bold=True)
    f_h2 = _load_font(34, bold=True)
    f_sub = _load_font(28, bold=False)

    draw.text((140, 120), "🔥 TODOS OS 5 LINKS ESTÃO AQUI EMBAIXO!", font=f_h1, fill="#facc15")
    draw.text((190, 230), "✅ Links numerados na descrição e no comentário fixado", font=f_h2, fill="#ffffff")
    draw.text((190, 300), f"🌐 Vitrine atualizada todo dia: {settings.site_url.replace('https://', '')}", font=f_sub, fill="#bae6fd")
    draw.text((190, 360), f"📢 Canal grátis no Telegram: {settings.channel_invite_link.replace('https://', '')}", font=f_sub, fill="#bae6fd")
    draw.rounded_rectangle((280, 470, 1000, 565), radius=30, fill=(34, 197, 94, 245))
    draw.text((345, 496), "👍 INSCREVA-SE PARA O TOP 5 DA SEMANA!", font=_load_font(32, bold=True), fill="#052e16")
    return canvas.convert("RGB")


def _render_thumbnail_16x9(deals: list[Deal]) -> Image.Image:
    canvas = _make_gradient_bg((127, 29, 29), (15, 23, 42))
    draw = ImageDraw.Draw(canvas)
    max_disc = max((d.discount_percent for d in deals), default=50)
    draw.rounded_rectangle((46, 46, 540, 128), radius=24, fill=(250, 204, 21, 255))
    draw.text((76, 62), f"ATÉ -{max_disc}% OFF HOJE!", font=_load_font(44, bold=True), fill="#0f172a")
    draw.text((52, 165), "TOP 5", font=_load_font(148, bold=True), fill="#ffffff", stroke_width=6, stroke_fill=(0, 0, 0, 255))
    draw.text((52, 330), "ACHADINHOS", font=_load_font(86, bold=True), fill="#22c55e", stroke_width=5, stroke_fill=(0, 0, 0, 255))
    draw.text((52, 440), "DA SEMANA!", font=_load_font(86, bold=True), fill="#facc15", stroke_width=5, stroke_fill=(0, 0, 0, 255))
    draw.text((54, 575), "AMAZON • MERCADO LIVRE • SHOPEE", font=_load_font(32, bold=True), fill="#e2e8f0")

    # Destaque do produto #1 à direita
    if deals:
        top_img = _download_image(deals[0].image_url)
        draw.rounded_rectangle((740, 70, 1230, 650), radius=34, fill=(255, 255, 255, 250))
        if top_img:
            top_img.thumbnail((430, 500), Image.Resampling.LANCZOS)
            px = 740 + (490 - top_img.width) // 2
            py = 70 + (580 - top_img.height) // 2
            canvas.alpha_composite(top_img, (px, py))
    return canvas.convert("RGB")


def _normalize_clip_16x9(src: Path, dst: Path) -> None:
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    subprocess.run(
        [
            ffmpeg, "-y", "-i", str(src),
            "-vf", f"scale={W16}:{H16}:force_original_aspect_ratio=decrease,pad={W16}:{H16}:(ow-iw)/2:(oh-ih)/2,format=yuv420p",
            "-c:v", "libx264", "-preset", "fast", "-crf", "21", "-r", "24",
            "-c:a", "aac", "-ar", "44100", "-ac", "2", "-b:a", "128k",
            str(dst),
        ],
        check=True,
        capture_output=True,
    )


def _slide_to_segment(
    slide_png: Path,
    audio_mp3: Path | None,
    duration_sec: float,
    out_mp4: Path,
) -> None:
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    dur = max(3.5, duration_sec)
    frames = max(24, int(round(dur * 24)))
    # Zoom cinematográfico suave (1.00 -> 1.05) para dar vida aos slides de produto
    vf = (
        f"scale={W16*2}:{H16*2},"
        f"zoompan=z='min(1.05,1+0.05*on/{frames})':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d={frames}:s={W16}x{H16}:fps=24,"
        "format=yuv420p"
    )
    if audio_mp3 and audio_mp3.exists():
        cmd = [
            ffmpeg, "-y",
            "-i", str(slide_png),
            "-i", str(audio_mp3),
            "-vf", vf,
            "-c:v", "libx264", "-preset", "fast", "-crf", "21", "-r", "24",
            "-c:a", "aac", "-ar", "44100", "-ac", "2", "-b:a", "128k",
            "-shortest",
            str(out_mp4),
        ]
    else:
        cmd = [
            ffmpeg, "-y",
            "-i", str(slide_png),
            "-f", "lavfi", "-t", f"{dur:.2f}", "-i", "anullsrc=channel_layout=stereo:sample_rate=44100",
            "-vf", vf,
            "-c:v", "libx264", "-preset", "fast", "-crf", "21", "-r", "24",
            "-c:a", "aac", "-ar", "44100", "-ac", "2", "-b:a", "128k",
            "-shortest",
            str(out_mp4),
        ]
    subprocess.run(cmd, check=True, capture_output=True)


def build_top5_youtube_video(
    settings: Settings,
    deals: list[Deal] | None = None,
    intro_clip: Path | None = None,
    with_voiceover: bool = True,
    fetch_remote_image: bool = True,
) -> dict[str, Path | str]:
    """Monta vídeo horizontal 16:9 (1280x720) Top 5 da Semana + Thumbnail + Descrição com Capítulos e Links."""
    out_dir = settings.output_dir / "youtube_long"
    out_dir.mkdir(parents=True, exist_ok=True)
    tmp_dir = out_dir / "_tmp"
    tmp_dir.mkdir(parents=True, exist_ok=True)

    converter = AffiliateConverter(settings)
    if deals is None:
        hunter = DealHunter(settings)
        queue = list(reversed(hunter.load_queue_deals(max_age_hours=72)))
        if len(queue) < 5:
            queue = list(reversed(hunter.load_queue_deals())) or hunter.demo_deals()
        # Deduplica por título/URL e prioriza mais recentes com maior desconto
        seen: set[str] = set()
        unique: list[Deal] = []
        for d in queue:
            key = d.url.strip().lower()
            if key not in seen:
                seen.add(key)
                unique.append(d)
        unique.sort(key=lambda d: ((d.added_at[:10] if d.added_at else ""), d.discount_percent), reverse=True)
        selected = unique[:5]
    else:
        selected = list(deals[:5])

    for d in selected:
        conv = converter.convert(d.url, channel="youtube")
        d.affiliate_url = conv.affiliate_url
        d.monetized = conv.monetized

    date_tag = datetime.now().strftime("%Y-%m-%d")
    final_mp4 = out_dir / f"top5_achadinhos_{date_tag}.mp4"
    thumb_png = out_dir / f"top5_achadinhos_{date_tag}_thumb.png"
    desc_txt = out_dir / f"top5_achadinhos_{date_tag}_descricao.txt"

    segments: list[Path] = []
    chapters: list[tuple[float, str]] = []
    cur_t = 0.0
    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()

    # 1. Intro com Gatinho + Robô (se disponível)
    default_intro = settings.output_dir / "shorts" / "gatinho_especial_23nov.mp4"
    intro_src = intro_clip if (intro_clip and intro_clip.exists()) else (default_intro if default_intro.exists() else None)
    if intro_src:
        intro_norm = tmp_dir / "seg_00_intro.mp4"
        _normalize_clip_16x9(intro_src, intro_norm)
        segments.append(intro_norm)
        chapters.append((0.0, "Introdução — Gatinho e o Robô das Ofertas"))
        cur_t += _probe_duration(intro_norm, fallback=10.0)

    # Clipes animados extras (opcional: reação no meio + suspense antes do #1)
    mid_clip = out_dir / "clipe_reacao_desconto.mp4"
    suspense_clip = out_dir / "clipe_suspense_top1.mp4"

    # 2. Contagem regressiva (#5 até #1) para maximizar retenção no YouTube
    total_n = len(selected)
    countdown = list(enumerate(selected, start=1))[::-1]
    for rank, deal in countdown:
        if rank == 3 and mid_clip.exists():
            mid_norm = tmp_dir / "seg_mid_reacao.mp4"
            _normalize_clip_16x9(mid_clip, mid_norm)
            segments.append(mid_norm)
            cur_t += _probe_duration(mid_norm, fallback=8.0)

        if rank == 1 and suspense_clip.exists():
            susp_norm = tmp_dir / "seg_suspense_top1.mp4"
            _normalize_clip_16x9(suspense_clip, susp_norm)
            segments.append(susp_norm)
            cur_t += _probe_duration(susp_norm, fallback=8.0)
        slide_png = tmp_dir / f"slide_{rank}.png"
        mp3_path = tmp_dir / f"voice_{rank}.mp3"
        seg_mp4 = tmp_dir / f"seg_{rank:02d}.mp4"

        slide_img = _render_product_slide_16x9(deal, rank=rank, total_items=total_n, fetch_remote_image=fetch_remote_image)
        slide_img.save(slide_png, format="PNG")

        short_name = deal.title.split(" - ")[0][:70]
        price_int = int(round(deal.price))
        if deal.original_price and deal.original_price > deal.price > 0:
            old_int = int(round(deal.original_price))
            eco_int = int(round(deal.original_price - deal.price))
            narration = (
                f"Número {rank} da nossa lista! {short_name}, na {deal.source}. "
                f"Estava saindo por {old_int} reais e caiu para apenas {price_int} reais, "
                f"com {deal.discount_percent} por cento de desconto! "
                f"É uma economia real de {eco_int} reais. O link número {rank} está aqui na descrição e no comentário fixado!"
            )
        else:
            narration = (
                f"Número {rank} da nossa lista! {short_name}, na {deal.source}, "
                f"por apenas {price_int} reais! Confira o link número {rank} aqui na descrição!"
            )

        has_voice = _synth_tts(narration, mp3_path) if with_voiceover else False
        seg_dur = (_probe_duration(mp3_path, fallback=14.0) + 0.8) if has_voice else 5.0
        _slide_to_segment(slide_png, mp3_path if has_voice else None, seg_dur, seg_mp4)

        chapters.append((cur_t, f"#{rank} {deal.title[:52]} ({format_brl(deal.price)})"))
        cur_t += _probe_duration(seg_mp4, fallback=seg_dur)
        segments.append(seg_mp4)

    # 3. Encerramento
    outro_png = tmp_dir / "slide_outro.png"
    outro_mp3 = tmp_dir / "voice_outro.mp3"
    outro_mp4 = tmp_dir / "seg_99_outro.mp4"
    _render_outro_slide_16x9(settings).save(outro_png, format="PNG")
    outro_text = (
        "Esses foram os 5 melhores achadinhos da semana! "
        "Todos os links oficiais estão numerados aqui na descrição e no comentário fixado. "
        "Se inscreva no canal e entre no nosso Telegram gratuito para receber ofertas relâmpago antes que esgotem!"
    )
    has_outro_v = _synth_tts(outro_text, outro_mp3) if with_voiceover else False
    outro_dur = (_probe_duration(outro_mp3, fallback=10.0) + 0.8) if has_outro_v else 4.0
    _slide_to_segment(outro_png, outro_mp3 if has_outro_v else None, outro_dur, outro_mp4)
    chapters.append((cur_t, "Onde pegar mais ofertas grátis"))
    segments.append(outro_mp4)

    # 4. Concatena tudo em 1 MP4 final
    concat_file = tmp_dir / "concat_list.txt"
    concat_file.write_text(
        "\n".join(f"file '{seg.resolve().as_posix()}'" for seg in segments) + "\n",
        encoding="utf-8",
    )
    subprocess.run(
        [
            ffmpeg, "-y", "-f", "concat", "-safe", "0", "-i", str(concat_file),
            "-c:v", "libx264", "-preset", "fast", "-crf", "20", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-ar", "44100", "-ac", "2", "-b:a", "128k",
            "-movflags", "+faststart",
            str(final_mp4),
        ],
        check=True,
        capture_output=True,
    )

    # 5. Thumbnail 1280x720 + Descrição SEO com Capítulos e Links Numerados
    _render_thumbnail_16x9(selected).save(thumb_png, format="PNG")

    max_disc = max((d.discount_percent for d in selected), default=40)
    yt_title = f"TOP {total_n} MELHORES ACHADINHOS DA SEMANA (Até -{max_disc}% OFF na Amazon e Mercado Livre!)"

    links_block = "\n".join(
        f"#{i} {d.title} — {format_brl(d.price)} (-{d.discount_percent}% OFF)\n👉 {d.affiliate_url}\n"
        for i, d in enumerate(selected, start=1)
    )
    chapters_block = "\n".join(f"{_fmt_mmss(ts)} {label}" for ts, label in chapters)

    description = (
        f"🔥 Confira os {total_n} melhores achadinhos e descontos reais da semana selecionados pelo nosso robô na Amazon, Mercado Livre e Shopee!\n\n"
        f"🛒 LINKS OFICIAIS NUMERADOS (ATUALIZADOS):\n\n"
        f"{links_block}\n"
        f"🌐 Vitrine Completa Atualizada Todo Dia:\n{settings.site_url}\n\n"
        f"📢 Canal Grátis no Telegram (ofertas relâmpago em tempo real):\n{settings.channel_invite_link}\n\n"
        f"⏱️ CAPÍTULOS DO VÍDEO:\n{chapters_block}\n\n"
        f"⚡ Aviso: os preços e descontos podem mudar a qualquer momento conforme o estoque das lojas.\n"
        f"#achadinhos #ofertas #promocao #amazon #mercadolivre #shopee #descontos"
    )
    desc_txt.write_text(f"TÍTULO SUGERIDO:\n{yt_title}\n\nDESCRIÇÃO:\n{description}\n", encoding="utf-8")

    return {
        "video_path": final_mp4,
        "thumbnail_path": thumb_png,
        "description_path": desc_txt,
        "title": yt_title,
        "description": description,
    }
