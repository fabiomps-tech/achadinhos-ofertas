"""Gerador de Shorts/TikToks 9:16 no formato 'Top 3' (alta retenção, 3 produtos reais + CTA vitrine)."""

from __future__ import annotations

import textwrap
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw

from config import Settings
from copywriter import format_brl
from media_generator import (
    MediaGenerator,
    _download_image,
    _draw_centered_text,
    _load_font,
    generate_sfx_wavs,
    get_store_palette,
)
from scraper import Deal, achadinho_num
from voice_script import spoken_name, store_phrase

W, H = 1080, 1920


def _gradient_bg(top_rgb: tuple[int, int, int], bot_rgb: tuple[int, int, int]) -> Image.Image:
    arr = np.zeros((H, W, 3), dtype=np.uint8)
    for c in range(3):
        col = np.linspace(top_rgb[c], bot_rgb[c], H, dtype=np.float32)
        arr[:, :, c] = col[:, None].astype(np.uint8)
    return Image.fromarray(arr, mode="RGB")


def _draw_rounded(draw: ImageDraw.ImageDraw, box: tuple[int, int, int, int], radius: int, fill, outline=None, width: int = 0) -> None:
    draw.rounded_rectangle(box, radius=radius, fill=fill, outline=outline, width=width)


def _render_intro_slide(headline: str, subheadline: str, accent_rgb: tuple[int, int, int], top_rgb: tuple[int, int, int], bot_rgb: tuple[int, int, int]) -> Image.Image:
    img = _gradient_bg(top_rgb, bot_rgb)
    draw = ImageDraw.Draw(img)
    _draw_rounded(draw, (140, 260, W - 140, 360), 50, fill=accent_rgb)
    _draw_centered_text(draw, "TOP 3 ACHADINHOS", 282, _load_font(48, bold=True), (15, 23, 42))

    y = 540
    for line in textwrap.wrap(headline, width=18)[:4]:
        _draw_centered_text(draw, line, y, _load_font(86, bold=True), (255, 255, 255))
        y += 108

    y += 40
    for line in textwrap.wrap(subheadline, width=28)[:3]:
        _draw_centered_text(draw, line, y, _load_font(46, bold=False), (226, 232, 240))
        y += 64

    _draw_centered_text(draw, "#publi · Preços verificados hoje", H - 240, _load_font(34, bold=False), (148, 163, 184))
    return img


def _render_item_slide(
    rank: int,
    deal: Deal,
    accent_rgb: tuple[int, int, int],
    top_rgb: tuple[int, int, int],
    bot_rgb: tuple[int, int, int],
    product_img: Image.Image | None,
) -> Image.Image:
    img = _gradient_bg(top_rgb, bot_rgb)
    draw = ImageDraw.Draw(img)

    # Top rank pill
    num = achadinho_num(deal.deal_id)
    num_tag = f" · Nº {num}" if num else ""
    _draw_rounded(draw, (90, 150, W - 90, 255), 52, fill=accent_rgb)
    _draw_centered_text(draw, f"TOP #{rank}{num_tag} · {deal.source.upper()}", 176, _load_font(44, bold=True), (15, 23, 42))

    # White product card
    card_box = (90, 300, W - 90, 1020)
    _draw_rounded(draw, card_box, 40, fill=(255, 255, 255))
    if product_img is not None:
        p = product_img.convert("RGBA")
        p.thumbnail((W - 260, 640))
        px = (W - p.width) // 2
        py = 300 + (720 - p.height) // 2
        img.paste(p, (px, py), p)
    else:
        _draw_centered_text(draw, deal.source.upper(), 620, _load_font(68, bold=True), (30, 41, 59))

    # Title
    clean_title = deal.title.replace("(Mais Vendido)", "").strip()
    y = 1070
    for line in textwrap.wrap(clean_title, width=28)[:3]:
        _draw_centered_text(draw, line, y, _load_font(52, bold=True), (255, 255, 255))
        y += 66

    # Price box
    price_box = (110, 1320, W - 110, 1560)
    _draw_rounded(draw, price_box, 36, fill=(15, 23, 42), outline=accent_rgb, width=5)
    if deal.original_price and deal.original_price > deal.price > 0:
        _draw_centered_text(
            draw,
            f"De {format_brl(deal.original_price)} (-{deal.discount_percent}% OFF)",
            1350,
            _load_font(38, bold=False),
            (148, 163, 184),
        )
        _draw_centered_text(draw, format_brl(deal.price), 1418, _load_font(86, bold=True), (74, 222, 128))
    else:
        _draw_centered_text(draw, "PREÇO VERIFICADO HOJE", 1350, _load_font(36, bold=True), accent_rgb)
        _draw_centered_text(draw, format_brl(deal.price), 1418, _load_font(88, bold=True), (74, 222, 128))

    _draw_centered_text(draw, "LINK NA BIO  •  #publi", H - 220, _load_font(36, bold=True), (226, 232, 240))
    return img


def _render_cta_slide(site_url: str, accent_rgb: tuple[int, int, int], top_rgb: tuple[int, int, int], bot_rgb: tuple[int, int, int]) -> Image.Image:
    img = _gradient_bg(top_rgb, bot_rgb)
    draw = ImageDraw.Draw(img)
    _draw_centered_text(draw, "OS 3 LINKS + GRUPO VIP", 460, _load_font(74, bold=True), (255, 255, 255))
    _draw_centered_text(draw, "ESTÃO NO LINK NA BIO!", 565, _load_font(74, bold=True), accent_rgb)

    _draw_rounded(draw, (80, 760, W - 80, 1020), 44, fill=accent_rgb)
    _draw_centered_text(draw, "TOQUE NO LINK NA BIO", 815, _load_font(56, bold=True), (15, 23, 42))
    short_site = site_url.replace("https://", "").replace("http://", "").rstrip("/")
    _draw_centered_text(draw, short_site, 908, _load_font(38, bold=True), (15, 23, 42))

    _draw_centered_text(draw, "Promoção por tempo limitado.", 1160, _load_font(40, bold=False), (226, 232, 240))
    _draw_centered_text(draw, "Confira o valor atual no link.", 1220, _load_font(40, bold=False), (226, 232, 240))
    _draw_centered_text(draw, "#publi · Links de afiliado", 1360, _load_font(34, bold=False), (148, 163, 184))
    return img


def build_top3_package(deals: list[Deal], settings: Settings, tema: str = "Achadinhos de Hoje") -> dict[str, str]:
    """Monta roteiro, título do YouTube, descrição e legenda limpa do TikTok para um Short Top 3."""
    if len(deals) != 3:
        raise ValueError("build_top3_package exige exatamente 3 deals.")

    max_disc = max(int(d.discount_percent or 0) for d in deals)
    headline = f"3 {tema.upper()} QUE BAIXARAM HOJE"
    subheadline = f"Até {max_disc}% OFF conferidos agora" if max_disc > 0 else "Ofertas conferidas hoje"

    n3, n2, n1 = (spoken_name(deals[2].title, 4), spoken_name(deals[1].title, 4), spoken_name(deals[0].title, 4))
    p3, p2, p1 = (int(round(deals[2].price or 0)), int(round(deals[1].price or 0)), int(round(deals[0].price or 0)))
    nums = [achadinho_num(d.deal_id) for d in deals]
    nums_txt = ", ".join(f"nº {n}" for n in nums if n)
    nums_hint = f" Procure {nums_txt}." if nums_txt else ""

    voice_script = (
        f"Top 3 {tema.lower()} que baixaram de preço! "
        f"Número 3: {n3} por {p3} reais {store_phrase(deals[2].source)}. "
        f"Número 2: {n2} por {p2} reais {store_phrase(deals[1].source)}. "
        f"E em primeiro lugar: {n1} por {p1} reais {store_phrase(deals[0].source)}! "
        "Os preços podem mudar a qualquer momento. "
        "Os 3 links e o grupo de ofertas estão no link na bio!"
    )

    disc_part = f" até {max_disc}% OFF" if max_disc > 0 else ""
    yt_title = f"Top 3 {tema}{disc_part}! ({n1[:26]}) #shorts"[:95].strip()

    linhas_itens = []
    for rank, d in ((1, deals[0]), (2, deals[1]), (3, deals[2])):
        num = achadinho_num(d.deal_id)
        num_str = f" (nº {num})" if num else ""
        linhas_itens.append(f"#{rank}{num_str} {d.title[:65]} — {format_brl(d.price)} ({d.source})")

    yt_desc = (
        f"🏆 Top 3 {tema}\n"
        + "\n".join(linhas_itens)
        + f"\n\n🔗 Os links com desconto e o grupo de ofertas estão na VITRINE: toque no link do perfil do canal.{nums_hint}\n"
        + f"🌐 Vitrine: {settings.site_url}\n"
        + f"📲 Reserva: ofertas no Telegram {settings.channel_invite_link}\n"
        + "⏳ Promoção por tempo limitado — o preço pode mudar a qualquer momento. Confira o valor atual no link.\n\n"
        + "#shorts #achadinhos #ofertas #promocao #publi"
    )

    # Regra de 22/12: sem URL externa na legenda do TikTok.
    tiktok_caption = (
        f"🏆 Top 3 {tema}{disc_part}!\n"
        + "\n".join(linhas_itens)
        + f"\n\n🔗 O link com desconto está na vitrine: link na bio!{nums_hint}\n"
        + "⏳ Promoção por tempo limitado — o preço pode mudar a qualquer momento. Confira o valor atual no link.\n"
        + "#achadinhos #ofertas #promocao #publi"
    )

    return {
        "headline": headline,
        "subheadline": subheadline,
        "voice_script": voice_script,
        "youtube_title": yt_title,
        "youtube_description": yt_desc,
        "tiktok_caption": tiktok_caption,
    }


def render_top3_short(
    settings: Settings,
    deals: list[Deal],
    headline: str,
    subheadline: str,
    voice_script: str,
    output_path: Path,
    theme_store: str = "Amazon",
    fps: int = 30,
) -> Path:
    """Renderiza Short/TikTok 1080x1920 com 3 produtos (ordem #3 -> #2 -> #1) + áudio TTS + batida sutil."""
    if len(deals) != 3:
        raise ValueError("render_top3_short exige exatamente 3 deals.")

    gen = MediaGenerator(settings)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    raw_video = output_path.parent / f"{output_path.stem}_raw.mp4"
    mp3_path = output_path.parent / f"{output_path.stem}_voice.mp3"

    has_voice, _ = gen._generate_voiceover_mp3(voice_script, mp3_path, rate="+10%")
    audio_dur = gen._probe_audio_duration(mp3_path, fallback=14.0) if has_voice else 14.0
    total_dur = max(12.0, audio_dur + 0.6)

    top_rgb, bot_rgb, accent_rgb, _ = get_store_palette(theme_store)

    intro = _render_intro_slide(headline, subheadline, accent_rgb, top_rgb, bot_rgb)
    # Contagem regressiva #3 -> #2 -> #1
    slides = [intro]
    for rank, deal in ((3, deals[2]), (2, deals[1]), (1, deals[0])):
        pimg = _download_image(deal.image_url) if deal.image_url else None
        slides.append(_render_item_slide(rank, deal, accent_rgb, top_rgb, bot_rgb, pimg))
    slides.append(_render_cta_slide(settings.site_url, accent_rgb, top_rgb, bot_rgb))

    # Duração proporcional: intro 14%, #3 22%, #2 22%, #1 24%, CTA 18%
    weights = [0.14, 0.22, 0.22, 0.24, 0.18]
    frame_counts = [max(1, int(round(total_dur * w * fps))) for w in weights]

    writer = cv2.VideoWriter(str(raw_video), cv2.VideoWriter_fourcc(*"mp4v"), fps, (W, H))
    try:
        for slide, n_frames in zip(slides, frame_counts):
            bgr = cv2.cvtColor(np.array(slide), cv2.COLOR_RGB2BGR)
            for i in range(n_frames):
                # Ken Burns leve (1.0 -> 1.04) para dar movimento
                scale = 1.0 + 0.04 * (i / max(1, n_frames - 1))
                nw, nh = int(W * scale), int(H * scale)
                resized = cv2.resize(bgr, (nw, nh), interpolation=cv2.INTER_LINEAR)
                x0, y0 = (nw - W) // 2, (nh - H) // 2
                writer.write(resized[y0 : y0 + H, x0 : x0 + W])
    finally:
        writer.release()

    sfx_map = generate_sfx_wavs(output_path.parent / "_sfx")
    t_acc = 0.0
    sfx_events: list[tuple[Path, int, float]] = []
    for idx, w in enumerate(weights[:-1]):
        t_acc += total_dur * w
        sfx_events.append((sfx_map["whoosh"] if idx < 3 else sfx_map["chime"], int(t_acc * 1000), 0.50))

    if has_voice and mp3_path.exists():
        gen._mux_video_and_audio(
            raw_video,
            output_path,
            voice_script,
            total_dur,
            add_subtle_beat=True,
            pregenerated_mp3=mp3_path,
            sfx_events=sfx_events,
        )
    else:
        raw_video.replace(output_path)

    raw_video.unlink(missing_ok=True)
    mp3_path.unlink(missing_ok=True)
    return output_path
