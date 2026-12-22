"""Gerador automático de Cards 9:16 (PNG), Shorts Dinâmicos estilo CapCut (3 atos, 30fps, SFX, legendas WordBoundary) e Vídeos Virais."""

from __future__ import annotations

import asyncio
import io
import re
import json
import math
import subprocess
import textwrap
import urllib.error
import urllib.request
import wave
from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from config import Settings
from copywriter import format_brl
from scraper import achadinho_num
from voice_script import VOICES, build_script, voice_for
from scraper import Deal
from site_builder import slugify

WIDTH = 1080
HEIGHT = 1920

# Zona segura para TikTok / YouTube Shorts (acima da UI inferior dos apps)
VIRAL_CAPTION_Y_MIN = 1080
VIRAL_CAPTION_Y_MAX = 1180
VIRAL_PILL_Y = 1205
VIRAL_TG_BAR_TOP = 1305
VIRAL_TG_BAR_BOTTOM = 1455
VIRAL_SIDE_MARGIN = 110
PROGRESS_BAR_Y = 48

# Paletas dinâmicas por loja: (grad_top_rgb, grad_bottom_rgb, accent_rgb, badge_hex)
STORE_PALETTES: dict[str, tuple[tuple[int, int, int], tuple[int, int, int], tuple[int, int, int], str]] = {
    "shopee": ((135, 22, 12), (226, 68, 36), (255, 214, 10), "#f97316"),
    "mercado livre": ((12, 24, 68), (28, 56, 132), (255, 230, 0), "#eab308"),
    "amazon": ((15, 23, 42), (34, 48, 72), (255, 153, 0), "#f59e0b"),
    "magazine luiza": ((0, 62, 166), (0, 134, 255), (255, 214, 10), "#0086ff"),
    "netshoes": ((61, 0, 122), (148, 0, 255), (218, 255, 64), "#9400ff"),
    "default": ((15, 23, 42), (30, 41, 59), (34, 197, 94), "#22c55e"),
}


@dataclass
class WordTiming:
    text: str
    start_sec: float
    end_sec: float


def get_store_palette(
    source: str,
) -> tuple[tuple[int, int, int], tuple[int, int, int], tuple[int, int, int], str]:
    low = (source or "").strip().lower()
    if "shopee" in low:
        return STORE_PALETTES["shopee"]
    if "mercado" in low:
        return STORE_PALETTES["mercado livre"]
    if "amazon" in low:
        return STORE_PALETTES["amazon"]
    if "magalu" in low or "magazine" in low:
        return STORE_PALETTES["magazine luiza"]
    if "netshoes" in low:
        return STORE_PALETTES["netshoes"]
    return STORE_PALETTES["default"]


def _ease_pop_in(progress: float, start_scale: float = 0.65, peak: float = 1.06) -> float:
    """Curva de escala com overshoot suave: start_scale -> peak -> 1.0."""
    p = max(0.0, min(1.0, progress))
    if p < 0.65:
        t = p / 0.65
        t_out = 1.0 - (1.0 - t) ** 3
        return start_scale + (peak - start_scale) * t_out
    t = (p - 0.65) / 0.35
    return peak + (1.0 - peak) * t


def _load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = (
        [
            "C:/Windows/Fonts/segoeuib.ttf",
            "C:/Windows/Fonts/arialbd.ttf",
            "C:/Windows/Fonts/calibrib.ttf",
            # Linux (GitHub Actions instala fonts-dejavu-core)
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        ]
        if bold
        else [
            "C:/Windows/Fonts/segoeui.ttf",
            "C:/Windows/Fonts/arial.ttf",
            "C:/Windows/Fonts/calibri.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
        ]
    )
    for path in candidates:
        if Path(path).exists():
            try:
                return ImageFont.truetype(path, size=size)
            except OSError:
                continue
    return ImageFont.load_default()


def _fit_font(text: str, max_w: int, size: int, bold: bool = True):
    """Fonte do maior tamanho (até `size`) em que o texto cabe em `max_w` pixels."""
    probe = ImageDraw.Draw(Image.new("RGB", (10, 10)))
    while size > 18:
        f = _load_font(size, bold=bold)
        b = probe.textbbox((0, 0), text, font=f)
        if b[2] - b[0] <= max_w:
            return f
        size -= 2
    return _load_font(size, bold=bold)


def _resolve_local_image(url: str) -> Path | None:
    if not url or url.startswith("http"):
        return None
    raw = url.strip()
    repo_root = Path(__file__).resolve().parent
    candidates = [Path(raw), repo_root / raw.lstrip("/\\")]
    if raw.startswith("/img/produtos/") or raw.startswith("img/produtos/"):
        candidates.append(repo_root / "assets" / "produtos" / Path(raw).name)
    for cand in candidates:
        if cand.is_file():
            return cand
    return None


def _download_image(url: str, timeout: int = 10) -> Image.Image | None:
    if not url:
        return None
    local_path = _resolve_local_image(url)
    if local_path is not None:
        try:
            return Image.open(local_path).convert("RGBA")
        except OSError:
            return None
    if not url.startswith("http"):
        return None
    try:
        req = urllib.request.Request(
            url,
            headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AgenteOfertas/1.0"},
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = resp.read()
        return Image.open(io.BytesIO(data)).convert("RGBA")
    except (urllib.error.URLError, TimeoutError, OSError):
        return None


def _draw_centered_text(
    draw: ImageDraw.ImageDraw,
    text: str,
    y: int,
    font: ImageFont.ImageFont,
    fill: tuple[int, int, int] | str,
) -> int:
    bbox = draw.textbbox((0, 0), text, font=font)
    tw = bbox[2] - bbox[0]
    th = bbox[3] - bbox[1]
    x = (WIDTH - tw) // 2
    draw.text((x, y), text, font=font, fill=fill)
    return th


def _make_circular_avatar(path: Path, size: int) -> Image.Image | None:
    if not path.exists():
        return None
    try:
        img = Image.open(path).convert("RGBA").resize((size, size), Image.Resampling.LANCZOS)
        mask = Image.new("L", (size, size), 0)
        ImageDraw.Draw(mask).ellipse((0, 0, size, size), fill=255)
        out = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        out.paste(img, (0, 0), mask)
        return out
    except OSError:
        return None


def _write_mono_wav(samples: np.ndarray, wav_path: Path, sample_rate: int = 22050) -> Path:
    pcm = (np.clip(samples, -0.98, 0.98) * 32767.0).astype(np.int16)
    wav_path.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(pcm.tobytes())
    return wav_path


def generate_subtle_beat_wav(duration_sec: float, wav_path: Path, sample_rate: int = 22050) -> Path:
    """Gera uma trilha rítmica suave 100% livre de direitos autorais em WAV para fundo de Shorts."""
    n_samples = max(sample_rate, int(duration_sec * sample_rate))
    t = np.linspace(0.0, n_samples / sample_rate, n_samples, endpoint=False, dtype=np.float32)

    bpm = 112.0
    beat_phase = (t * (bpm / 60.0)) % 1.0
    kick_env = np.exp(-18.0 * beat_phase)
    kick = np.sin(2.0 * np.pi * (85.0 * np.exp(-8.0 * beat_phase) + 45.0) * beat_phase) * kick_env * 0.28

    chord_freqs = [261.63, 196.00, 220.00, 174.61]
    bar_idx = ((t * (bpm / 60.0) / 2.0).astype(np.int32)) % len(chord_freqs)
    freqs = np.array([chord_freqs[i] for i in bar_idx], dtype=np.float32)
    pad = (
        np.sin(2.0 * np.pi * freqs * t) * 0.14
        + np.sin(2.0 * np.pi * (freqs * 1.5) * t) * 0.08
    ) * (0.65 + 0.35 * np.exp(-4.0 * beat_phase))

    return _write_mono_wav((kick + pad) * 0.55, wav_path, sample_rate=sample_rate)


def generate_sfx_wavs(out_dir: Path, sample_rate: int = 22050) -> dict[str, Path]:
    """Gera 3 efeitos sonoros procedurais livres de copyright (whoosh, pop_ding, chime)."""
    out_dir.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(42)

    # 1. Whoosh (0.35s): ruído branco filtrado com sweep de amplitude
    n_w = int(0.35 * sample_rate)
    tw = np.linspace(0.0, 0.35, n_w, endpoint=False, dtype=np.float32)
    noise = rng.normal(0.0, 1.0, n_w).astype(np.float32)
    kernel = np.ones(9, dtype=np.float32) / 9.0
    smooth_noise = np.convolve(noise, kernel, mode="same")
    env_w = np.sin(np.pi * (tw / 0.35)) ** 1.6
    sweep = np.sin(2.0 * np.pi * (240.0 + 900.0 * (tw / 0.35)) * tw) * 0.25
    whoosh_path = _write_mono_wav((smooth_noise * 0.55 + sweep) * env_w * 0.8, out_dir / "sfx_whoosh.wav", sample_rate)

    # 2. Pop/Ding (0.28s): estalo + harmônico agudo brilhante na revelação do preço
    n_p = int(0.28 * sample_rate)
    tp = np.linspace(0.0, 0.28, n_p, endpoint=False, dtype=np.float32)
    pop = np.sin(2.0 * np.pi * (380.0 + 720.0 * np.exp(-35.0 * tp)) * tp) * np.exp(-26.0 * tp) * 0.45
    ding = (
        np.sin(2.0 * np.pi * 1318.5 * tp) * 0.45
        + np.sin(2.0 * np.pi * 1975.5 * tp) * 0.25
    ) * np.exp(-11.0 * tp)
    pop_path = _write_mono_wav((pop + ding) * 0.85, out_dir / "sfx_pop_ding.wav", sample_rate)

    # 3. Notification chime (0.45s): duas notas ascendentes sutis na entrada do CTA
    n_c = int(0.45 * sample_rate)
    tc = np.linspace(0.0, 0.45, n_c, endpoint=False, dtype=np.float32)
    note1 = np.sin(2.0 * np.pi * 880.0 * tc) * np.exp(-12.0 * tc) * 0.45
    t2 = np.maximum(0.0, tc - 0.12)
    mask2 = (tc >= 0.12).astype(np.float32)
    note2 = np.sin(2.0 * np.pi * 1318.5 * t2) * np.exp(-10.0 * t2) * mask2 * 0.50
    chime_path = _write_mono_wav((note1 + note2) * 0.8, out_dir / "sfx_chime.wav", sample_rate)

    return {"whoosh": whoosh_path, "pop_ding": pop_path, "chime": chime_path}


def _proportional_word_timings(text: str, total_duration: float) -> list[WordTiming]:
    """Fallback proporcional por tamanho de palavra quando edge-tts não fornece WordBoundary."""
    words = [w for w in text.split() if w.strip()]
    if not words:
        return []
    weights = [max(2, len(w)) for w in words]
    total_w = float(sum(weights))
    usable = max(1.0, total_duration - 0.3)
    cur = 0.1
    timings: list[WordTiming] = []
    for w, wt in zip(words, weights):
        dur = usable * (wt / total_w)
        timings.append(WordTiming(text=w, start_sec=cur, end_sec=cur + dur))
        cur += dur
    return timings


def _blend_rgba_roi(frame_bgr: np.ndarray, rgba_img: Image.Image, x: int, y: int) -> None:
    """Mescla rapidamente uma imagem PIL RGBA numa região (ROI) do frame BGR in-place sem alocar canvas full-HD."""
    arr = np.asarray(rgba_img)
    h, w = arr.shape[:2]
    fh, fw = frame_bgr.shape[:2]

    x0 = max(0, x)
    y0 = max(0, y)
    x1 = min(fw, x + w)
    y1 = min(fh, y + h)
    if x0 >= x1 or y0 >= y1:
        return

    sx0 = x0 - x
    sy0 = y0 - y
    sx1 = sx0 + (x1 - x0)
    sy1 = sy0 + (y1 - y0)

    src = arr[sy0:sy1, sx0:sx1]
    alpha = src[:, :, 3:4].astype(np.uint16)
    if not alpha.any():
        return
    src_bgr = src[:, :, [2, 1, 0]].astype(np.uint16)
    dst = frame_bgr[y0:y1, x0:x1].astype(np.uint16)
    frame_bgr[y0:y1, x0:x1] = ((dst * (255 - alpha) + src_bgr * alpha) // 255).astype(np.uint8)


def _render_word_caption_strip(
    timings: list[WordTiming],
    t_sec: float,
    font: ImageFont.FreeTypeFont | ImageFont.ImageFont,
    chunk_size: int = 3,
    cache: dict[tuple[int, int], Image.Image] | None = None,
) -> Image.Image | None:
    """Renderiza faixa compacta (WIDTH x 130) de legenda palavra por palavra com cache."""
    if not timings:
        return None
    active_idx = -1
    for idx, wt in enumerate(timings):
        if wt.start_sec <= t_sec <= wt.end_sec + 0.08:
            active_idx = idx
            break
    if active_idx < 0:
        for idx, wt in enumerate(timings):
            if wt.start_sec <= t_sec:
                active_idx = idx
    if active_idx < 0:
        return None

    chunk_start = (active_idx // chunk_size) * chunk_size
    key = (chunk_start, active_idx)
    if cache is not None and key in cache:
        return cache[key]

    chunk = timings[chunk_start : chunk_start + chunk_size]
    if not chunk:
        return None

    strip = Image.new("RGBA", (WIDTH, 130), (0, 0, 0, 0))
    draw = ImageDraw.Draw(strip)
    words_upper = [w.text.upper() for w in chunk]
    space_w = 18
    widths = [draw.textbbox((0, 0), w, font=font, stroke_width=5)[2] for w in words_upper]
    total_w = sum(widths) + space_w * max(0, len(widths) - 1)
    cur_x = max(VIRAL_SIDE_MARGIN, (WIDTH - total_w) // 2)
    y_pos = 34

    draw.rounded_rectangle(
        (
            max(VIRAL_SIDE_MARGIN - 20, cur_x - 26),
            y_pos - 16,
            min(WIDTH - VIRAL_SIDE_MARGIN + 20, cur_x + total_w + 26),
            y_pos + 74,
        ),
        radius=24,
        fill=(15, 23, 42, 200),
    )

    for offset, word_text in enumerate(words_upper):
        is_active = (chunk_start + offset) == active_idx
        fill = (250, 204, 21, 255) if is_active else (255, 255, 255, 255)
        draw.text(
            (cur_x, y_pos),
            word_text,
            font=font,
            fill=fill,
            stroke_width=5,
            stroke_fill=(0, 0, 0, 255),
        )
        cur_x += widths[offset] + space_w

    if cache is not None:
        cache[key] = strip
    return strip


def _render_viral_overlay(
    headline: str,
    subline: str,
    channel_invite_link: str,
    accent_yellow: bool = False,
    show_comment_cta: bool = False,
    site_url: str = "",
) -> tuple[np.ndarray, np.ndarray]:
    """Cria overlay RGBA (em BGR + alpha float32) com legenda estilo TikTok e barra Telegram em zona segura."""
    overlay = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    odraw = ImageDraw.Draw(overlay)
    caption_font = _load_font(68, bold=True)
    sub_font = _load_font(42, bold=True)
    cta_font = _load_font(38, bold=True)

    if headline:
        lines = textwrap.wrap(headline.upper(), width=18)[:2]
        cur_y = 165
        text_fill = (250, 204, 21, 255) if accent_yellow else (255, 255, 255, 255)
        for line in lines:
            bbox = odraw.textbbox((0, 0), line, font=caption_font)
            tw = bbox[2] - bbox[0]
            th = bbox[3] - bbox[1]
            tx = (WIDTH - tw) // 2
            odraw.rounded_rectangle(
                (tx - 28, cur_y - 16, tx + tw + 28, cur_y + th + 20),
                radius=24,
                fill=(15, 23, 42, 215),
            )
            odraw.text(
                (tx, cur_y),
                line,
                font=caption_font,
                fill=text_fill,
                stroke_width=4,
                stroke_fill=(0, 0, 0, 255),
            )
            cur_y += th + 34

    pill_text = "LINK NA VITRINE: LINK DO PERFIL!" if show_comment_cta else subline
    if pill_text:
        sb = odraw.textbbox((0, 0), pill_text, font=sub_font)
        stw = sb[2] - sb[0]
        sth = sb[3] - sb[1]
        stx = (WIDTH - stw) // 2
        sy = VIRAL_PILL_Y
        pill_bg = (249, 115, 22, 242) if show_comment_cta else (34, 197, 94, 235)
        pill_fg = (255, 255, 255, 255) if show_comment_cta else (5, 46, 22, 255)
        odraw.rounded_rectangle(
            (max(VIRAL_SIDE_MARGIN, stx - 28), sy - 16, min(WIDTH - VIRAL_SIDE_MARGIN, stx + stw + 28), sy + sth + 18),
            radius=26,
            fill=pill_bg,
        )
        odraw.text((stx, sy), pill_text, font=sub_font, fill=pill_fg)

    short_link = (site_url or channel_invite_link).replace("https://", "").rstrip("/")
    odraw.rounded_rectangle(
        (VIRAL_SIDE_MARGIN, VIRAL_TG_BAR_TOP, WIDTH - VIRAL_SIDE_MARGIN, VIRAL_TG_BAR_BOTTOM),
        radius=30,
        fill=(34, 158, 217, 235),
    )
    cb1 = odraw.textbbox((0, 0), "LINK CLICÁVEL NA VITRINE (PERFIL)", font=cta_font)
    odraw.text(
        ((WIDTH - (cb1[2] - cb1[0])) // 2, VIRAL_TG_BAR_TOP + 22),
        "LINK CLICÁVEL NA VITRINE (PERFIL)",
        font=cta_font,
        fill=(255, 255, 255, 255),
    )
    cb2 = odraw.textbbox((0, 0), short_link, font=cta_font)
    odraw.text(
        ((WIDTH - (cb2[2] - cb2[0])) // 2, VIRAL_TG_BAR_TOP + 78),
        short_link,
        font=cta_font,
        fill=(224, 242, 254, 255),
    )

    ov_arr = np.array(overlay)
    ov_bgr = cv2.cvtColor(ov_arr[:, :, :3], cv2.COLOR_RGB2BGR).astype(np.float32)
    ov_alpha = (ov_arr[:, :, 3:4].astype(np.float32)) / 255.0
    return ov_bgr, ov_alpha


def _render_word_caption_rgba(
    timings: list[WordTiming],
    t_sec: float,
    font: ImageFont.ImageFont,
    chunk_size: int = 3,
) -> Image.Image | None:
    """Renderiza bloco de 2-3 palavras em caixa alta com palavra ativa destacada em amarelo/verde neon em y=1080..1180."""
    if not timings:
        return None
    active_idx = -1
    for i, wt in enumerate(timings):
        if wt.start_sec <= t_sec <= wt.end_sec + 0.12:
            active_idx = i
            break
    if active_idx < 0:
        if t_sec < timings[0].start_sec:
            active_idx = 0
        elif t_sec > timings[-1].end_sec:
            return None
        else:
            for i, wt in enumerate(timings):
                if wt.start_sec <= t_sec:
                    active_idx = i

    chunk_start = (active_idx // chunk_size) * chunk_size
    chunk = timings[chunk_start : chunk_start + chunk_size]
    if not chunk:
        return None

    overlay = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    draw = ImageDraw.Draw(overlay)
    space_w = 18
    word_boxes = []
    total_w = 0
    max_h = 0
    for wt in chunk:
        txt = wt.text.upper()
        bb = draw.textbbox((0, 0), txt, font=font, stroke_width=5)
        w = bb[2] - bb[0]
        h = bb[3] - bb[1]
        word_boxes.append((wt, txt, w, h))
        total_w += w
        max_h = max(max_h, h)
    total_w += space_w * max(0, len(word_boxes) - 1)

    x = max(VIRAL_SIDE_MARGIN, (WIDTH - total_w) // 2)
    y = VIRAL_CAPTION_Y_MIN + max(0, (VIRAL_CAPTION_Y_MAX - VIRAL_CAPTION_Y_MIN - max_h) // 2)

    draw.rounded_rectangle(
        (max(60, x - 24), y - 12, min(WIDTH - 60, x + total_w + 24), y + max_h + 14),
        radius=20,
        fill=(10, 15, 30, 175),
    )

    cur_x = x
    for idx_in_chunk, (_, txt, w, _) in enumerate(word_boxes):
        is_active = (chunk_start + idx_in_chunk) == active_idx
        fill = (250, 204, 21, 255) if is_active else (255, 255, 255, 255)
        draw.text(
            (cur_x, y),
            txt,
            font=font,
            fill=fill,
            stroke_width=5,
            stroke_fill=(0, 0, 0, 255),
        )
        cur_x += w + space_w
    return overlay


class MediaGenerator:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.cards_dir = settings.output_dir / "cards"
        self.shorts_dir = settings.output_dir / "shorts"
        self.cards_dir.mkdir(parents=True, exist_ok=True)
        self.shorts_dir.mkdir(parents=True, exist_ok=True)
        self.logo_path = settings.db_path.parent / "assets" / "logo_canal.jpg"
        self.hooks_dir = settings.db_path.parent / "assets" / "viral_gatinho"

    def render_card_image(self, deal: Deal, fetch_remote_image: bool = True) -> Image.Image:
        arr = np.zeros((HEIGHT, WIDTH, 3), dtype=np.uint8)
        top = np.array([15, 23, 42], dtype=np.float32)
        bot = np.array([30, 41, 59], dtype=np.float32)
        t = np.linspace(0.0, 1.0, HEIGHT, dtype=np.float32)[:, None, None]
        arr[:] = (top * (1.0 - t) + bot * t).astype(np.uint8)
        canvas = Image.fromarray(arr).convert("RGBA")
        draw = ImageDraw.Draw(canvas)

        avatar = _make_circular_avatar(self.logo_path, 96)
        header_font = _load_font(40, bold=True)
        header_text = "ACHADINHOS & OFERTAS"
        tb = draw.textbbox((0, 0), header_text, font=header_font)
        total_w = (112 if avatar else 0) + (tb[2] - tb[0])
        start_x = (WIDTH - total_w) // 2
        if avatar:
            canvas.alpha_composite(avatar, (start_x, 76))
            draw.text((start_x + 116, 100), header_text, font=header_font, fill="#f8fafc")
        else:
            _draw_centered_text(draw, header_text, 100, header_font, "#f8fafc")

        discount_text = (
            f"-{deal.discount_percent}% OFF  •  OFERTA RELÂMPAGO"
            if deal.discount_percent > 0
            else "OFERTA RELÂMPAGO VERIFICADA"
        )
        badge_font = _load_font(42, bold=True)
        bb = draw.textbbox((0, 0), discount_text, font=badge_font)
        bw = (bb[2] - bb[0]) + 84
        bx0 = (WIDTH - bw) // 2
        draw.rounded_rectangle((bx0, 210, bx0 + bw, 298), radius=44, fill="#dc2626")
        _draw_centered_text(draw, discount_text, 228, badge_font, "#ffffff")

        box_x0, box_y0, box_x1, box_y1 = 90, 345, WIDTH - 90, 1065
        draw.rounded_rectangle(
            (box_x0, box_y0, box_x1, box_y1), radius=36, fill="#ffffff", outline="#334155", width=4
        )

        product_img = _download_image(deal.image_url) if fetch_remote_image else None
        if product_img:
            max_w = (box_x1 - box_x0) - 80
            max_h = (box_y1 - box_y0) - 80
            product_img.thumbnail((max_w, max_h), Image.Resampling.LANCZOS)
            px = box_x0 + ((box_x1 - box_x0) - product_img.width) // 2
            py = box_y0 + ((box_y1 - box_y0) - product_img.height) // 2
            canvas.alpha_composite(product_img, (px, py))
        else:
            ph_font = _load_font(48, bold=True)
            _draw_centered_text(draw, f"OFERTA NA {deal.source.upper()}", 680, ph_font, "#0f172a")

        title_font = _load_font(46, bold=True)
        wrapped = textwrap.wrap(deal.title, width=32)[:3]
        if len(wrapped) == 3 and len(deal.title) > 95:
            wrapped[2] = wrapped[2][:29].rstrip() + "..."
        cur_y = 1110
        for line in wrapped:
            th = _draw_centered_text(draw, line, cur_y, title_font, "#f8fafc")
            cur_y += th + 16

        price_y = max(cur_y + 24, 1340)
        if deal.original_price and deal.original_price > deal.price > 0:
            old_font = _load_font(44, bold=False)
            old_str = f"De {format_brl(deal.original_price)}"
            ob = draw.textbbox((0, 0), old_str, font=old_font)
            ow = ob[2] - ob[0]
            ox = (WIDTH - ow) // 2
            draw.text((ox, price_y), old_str, font=old_font, fill="#94a3b8")
            mid_y = price_y + (ob[3] - ob[1]) // 2 + 4
            draw.line((ox - 8, mid_y, ox + ow + 8, mid_y), fill="#ef4444", width=5)
            price_y += 66

        big_price_font = _load_font(104, bold=True)
        price_str = format_brl(deal.price) if deal.price > 0 else "VER PREÇO"
        _draw_centered_text(draw, price_str, price_y, big_price_font, "#22c55e")

        store_font = _load_font(36, bold=True)
        _draw_centered_text(draw, f"Loja: {deal.source}", price_y + 125, store_font, "#cbd5e1")

        cta_y0, cta_y1 = 1650, 1835
        draw.rounded_rectangle((70, cta_y0, WIDTH - 70, cta_y1), radius=32, fill="#229ed9")
        cta_title_font = _load_font(44, bold=True)
        cta_sub_font = _load_font(36, bold=False)
        _draw_centered_text(draw, "LINK NA VITRINE DO PERFIL", cta_y0 + 34, cta_title_font, "#ffffff")
        short_link = self.settings.site_url.replace("https://", "").rstrip("/")
        _draw_centered_text(draw, short_link, cta_y0 + 102, cta_sub_font, "#e0f2fe")

        return canvas.convert("RGB")

    def save_card(self, deal: Deal, fetch_remote_image: bool = True) -> Path:
        img = self.render_card_image(deal, fetch_remote_image=fetch_remote_image)
        out_path = self.cards_dir / f"{slugify(deal.title)}.png"
        img.save(out_path, format="PNG", optimize=True)
        return out_path

    @staticmethod
    def build_voiceover_script(deal: Deal) -> str:
        """Narração com técnicas de marketing de voz (ver voice_script.py)."""
        return build_script(deal)

    def _generate_voiceover_mp3(
        self, text: str, mp3_path: Path, rate: str = "+12%", voice: str | None = None
    ) -> tuple[bool, list[WordTiming]]:
        """Sintetiza narração em português com edge-tts e captura WordBoundary timestamps."""
        timings: list[WordTiming] = []
        try:
            import edge_tts

            async def _synth() -> None:
                comm = edge_tts.Communicate(
                    text, voice=voice or VOICES["A"], rate=rate, boundary="WordBoundary"
                )
                audio_chunks: list[bytes] = []
                async for chunk in comm.stream():
                    ctype = chunk.get("type")
                    if ctype == "audio":
                        audio_chunks.append(chunk["data"])
                    elif ctype == "WordBoundary":
                        start_s = float(chunk.get("offset", 0)) / 10_000_000.0
                        dur_s = float(chunk.get("duration", 0)) / 10_000_000.0
                        word_txt = str(chunk.get("text", "")).strip()
                        if word_txt:
                            timings.append(WordTiming(word_txt, start_s, start_s + max(0.08, dur_s)))
                if audio_chunks:
                    mp3_path.write_bytes(b"".join(audio_chunks))

            asyncio.run(_synth())
            ok = mp3_path.exists() and mp3_path.stat().st_size > 500
            return ok, timings
        except Exception:
            return False, []

    @staticmethod
    def _probe_audio_duration(audio_path: Path, fallback: float = 8.5) -> float:
        try:
            import re
            import imageio_ffmpeg

            ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
            res = subprocess.run([ffmpeg_exe, "-i", str(audio_path)], capture_output=True, text=True, timeout=15)
            match = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", res.stderr or "")
            if match:
                return int(match.group(1)) * 3600 + int(match.group(2)) * 60 + float(match.group(3))
        except Exception:
            pass
        return fallback

    def _mux_video_and_audio(
        self,
        raw_video_path: Path,
        out_path: Path,
        narration_text: str | None,
        total_duration_sec: float,
        add_subtle_beat: bool = True,
        pregenerated_mp3: Path | None = None,
        sfx_events: list[tuple[Path, int, float]] | None = None,
    ) -> Path:
        mp3_path = pregenerated_mp3 or (self.shorts_dir / f"{out_path.stem}.mp3")
        beat_path = self.shorts_dir / f"{out_path.stem}_beat.wav"
        own_mp3 = pregenerated_mp3 is None

        if own_mp3:
            has_voice, _ = (
                self._generate_voiceover_mp3(narration_text, mp3_path)
                if narration_text
                else (False, [])
            )
        else:
            has_voice = mp3_path.exists() and mp3_path.stat().st_size > 500

        try:
            import imageio_ffmpeg

            ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()
            inputs: list[str] = ["-i", str(raw_video_path)]
            filter_parts: list[str] = []
            mix_labels: list[str] = []
            idx = 1

            if has_voice:
                inputs.extend(["-i", str(mp3_path)])
                filter_parts.append(f"[{idx}:a]highpass=f=85,equalizer=f=180:t=q:w=1.2:g=2.5,equalizer=f=4200:t=q:w=1.5:g=-2.0,acompressor=threshold=-18dB:ratio=2.5:attack=15:release=120,loudnorm=I=-15:TP=-1.5:LRA=9[v0]")
                mix_labels.append("[v0]")
                idx += 1

            if add_subtle_beat:
                generate_subtle_beat_wav(total_duration_sec + 1.0, beat_path)
                inputs.extend(["-i", str(beat_path)])
                filter_parts.append(f"[{idx}:a]volume=0.12[b0]")
                mix_labels.append("[b0]")
                idx += 1

            for s_i, (sfx_p, delay_ms, vol) in enumerate(sfx_events or []):
                if sfx_p.exists():
                    inputs.extend(["-i", str(sfx_p)])
                    filter_parts.append(f"[{idx}:a]adelay={delay_ms}|{delay_ms},volume={vol:.2f}[s{s_i}]")
                    mix_labels.append(f"[s{s_i}]")
                    idx += 1

            if mix_labels:
                if len(mix_labels) == 1:
                    filter_complex = ";".join(filter_parts)
                    a_map = mix_labels[0]
                else:
                    amix = f"{''.join(mix_labels)}amix=inputs={len(mix_labels)}:duration=longest:dropout_transition=2:normalize=0[aout]"
                    filter_complex = ";".join([*filter_parts, amix])
                    a_map = "[aout]"
                cmd = [
                    ffmpeg_exe,
                    "-y",
                    *inputs,
                    "-filter_complex",
                    filter_complex,
                    "-map",
                    "0:v:0",
                    "-map",
                    a_map,
                    "-c:v",
                    "libx264",
                    "-pix_fmt",
                    "yuv420p",
                    "-c:a",
                    "aac",
                    "-b:a",
                    "128k",
                    "-t",
                    f"{total_duration_sec:.2f}",
                    str(out_path),
                ]
                res = subprocess.run(cmd, capture_output=True, timeout=120)
                if res.returncode == 0 and out_path.exists():
                    raw_video_path.unlink(missing_ok=True)
                    return out_path
        except Exception:
            pass
        finally:
            if own_mp3:
                mp3_path.unlink(missing_ok=True)
            beat_path.unlink(missing_ok=True)

        if out_path.exists():
            out_path.unlink()
        raw_video_path.replace(out_path)
        return out_path

    def _pick_hook_clip(self, clip_index: int = 0) -> Path | None:
        if not self.hooks_dir.exists():
            return None
        preferred = [self.hooks_dir / f"cena{i}.mp4" for i in (1, 2, 3) if (self.hooks_dir / f"cena{i}.mp4").exists()]
        candidates = preferred or sorted(self.hooks_dir.glob("*.mp4"))
        if not candidates:
            return None
        return candidates[clip_index % len(candidates)]

    @staticmethod
    def _load_clip_frames(clip_path: Path, max_sec: float, target_fps: int) -> list[np.ndarray]:
        cap = cv2.VideoCapture(str(clip_path))
        src_fps = cap.get(cv2.CAP_PROP_FPS) or float(target_fps)
        raw_frames: list[np.ndarray] = []
        while True:
            ok, fr = cap.read()
            if not ok:
                break
            raw_frames.append(fr)
        cap.release()
        if not raw_frames:
            return []

        needed = max(1, int(max_sec * target_fps))
        out: list[np.ndarray] = []
        for i in range(needed):
            fr = raw_frames[int((i / target_fps) * src_fps) % len(raw_frames)]
            fh, fw = fr.shape[:2]
            tr = WIDTH / HEIGHT
            sr = fw / fh
            if sr > tr:
                nw = int(fh * tr)
                left = (fw - nw) // 2
                fr = fr[:, left : left + nw]
            else:
                nh = int(fw / tr)
                top = (fh - nh) // 2
                fr = fr[top : top + nh, :]
            out.append(cv2.resize(fr, (WIDTH, HEIGHT), interpolation=cv2.INTER_LINEAR))
        return out

    def save_dynamic_short_video(
        self,
        deal: Deal,
        fps: int = 30,
        clip_index: int = 0,
        fetch_remote_image: bool = True,
        with_voiceover: bool = True,
        add_subtle_beat: bool = True,
        use_ai_hook_clip: bool = True,
        output_path: Path | None = None,
    ) -> Path:
        """Gera Short/TikTok dinâmico em 3 atos (1080x1920, 30fps) com paleta da loja, queda de preço, SFX e WordBoundary."""
        slug = slugify(deal.title)
        out_path = output_path or (self.shorts_dir / f"{slug}.mp4")
        out_path.parent.mkdir(parents=True, exist_ok=True)
        raw_video_path = out_path.parent / f"{out_path.stem}_dyn_raw.mp4"
        mp3_path = out_path.parent / f"{out_path.stem}_voice.mp3"

        voice_script = self.build_voiceover_script(deal)
        has_voice, timings = (
            self._generate_voiceover_mp3(voice_script, mp3_path, rate="+5%", voice=voice_for(deal.deal_id, deal.title))
            if with_voiceover
            else (False, [])
        )

        audio_dur = self._probe_audio_duration(mp3_path, fallback=8.0) if has_voice else 8.0
        total_dur = max(8.2, audio_dur + 0.4)
        if not timings:
            timings = _proportional_word_timings(voice_script, audio_dur)

        sfx_map = generate_sfx_wavs(self.shorts_dir / "_sfx")
        sfx_events = [
            (sfx_map["whoosh"], 80, 0.45),
            (sfx_map["pop_ding"], 550, 0.65),
            (sfx_map["chime"], 6800, 0.50),
        ]

        # Paleta por loja e imagem do produto
        top_rgb, bot_rgb, accent_rgb, _ = get_store_palette(deal.source)
        product_img = _download_image(deal.image_url) if fetch_remote_image else None
        if fetch_remote_image and product_img is None:
            raise RuntimeError(
                f"Imagem do produto indisponível para '{deal.title}' ({deal.image_url or 'sem URL'}) — renderização cancelada para evitar card em branco."
            )
        if product_img:
            product_img.thumbnail((780, 540), Image.Resampling.LANCZOS)

        # Pré-carrega frames do Ato 1 apenas se houver clipe de vídeo de IA real.
        # Sem clipe, abre DIRETO no frame 0 com card grande do produto + preço + faixa da vitrine
        # (antes exibia 2,3s de cartaz azul parado com disco pequeno, causando ~89% de rejeição).
        act2_end = 6.8
        hook_clip = self._pick_hook_clip(clip_index) if use_ai_hook_clip else None
        hook_frames = self._load_clip_frames(hook_clip, 2.3, fps) if hook_clip else []
        act1_dur = 2.3 if hook_frames else 0.0

        # Pré-computa gradiente 1D base do Ato 2/3 e partículas bokeh
        y_lin = np.linspace(0.0, 1.0, HEIGHT, dtype=np.float32)[:, None, None]
        top_bgr = np.array([top_rgb[2], top_rgb[1], top_rgb[0]], dtype=np.float32)
        bot_bgr = np.array([bot_rgb[2], bot_rgb[1], bot_rgb[0]], dtype=np.float32)
        acc_bgr = (accent_rgb[2], accent_rgb[1], accent_rgb[0])

        rng = np.random.default_rng(7)
        bokeh_pts = [
            (int(rng.integers(60, WIDTH - 60)), int(rng.integers(120, HEIGHT - 120)), int(rng.integers(24, 72)), float(rng.uniform(25, 65)))
            for _ in range(14)
        ]

        # Fontes (carregadas uma única vez fora do loop)
        hook_font_base = _load_font(78, bold=True)
        header_font = _load_font(36, bold=True)
        placeholder_font = _load_font(54, bold=True)
        title_font = _load_font(44, bold=True)
        old_price_font = _load_font(48, bold=False)
        new_price_font = _load_font(104, bold=True)
        eco_font = _load_font(40, bold=True)
        cap_font = _load_font(54, bold=True)
        cta_big_font = _load_font(44, bold=True)
        cta_sub_font = _load_font(36, bold=True)
        avatar = _make_circular_avatar(self.logo_path, 76)

        hook_text = f"-{deal.discount_percent}% OFF HOJE!" if deal.discount_percent > 0 else "CAIU MUITO O PREÇO!"
        short_title = deal.title[:58] + ("..." if len(deal.title) > 58 else "")
        title_lines = textwrap.wrap(short_title, width=28)[:2]
        savings = (
            deal.original_price - deal.price
            if deal.original_price and deal.original_price > deal.price > 0
            else 0.0
        )
        short_link = self.settings.channel_invite_link.replace("https://", "")

        # Pré-renderiza overlays estáticos 1 única vez (evita redesenhar PIL a cada frame)
        hook_ov = Image.new("RGBA", (WIDTH, 320), (0, 0, 0, 0))
        od = ImageDraw.Draw(hook_ov)
        bb = od.textbbox((0, 0), hook_text, font=hook_font_base, stroke_width=6)
        tw, th = bb[2] - bb[0], bb[3] - bb[1]
        bx0, by0 = (WIDTH - tw) // 2 - 42, 80
        od.rounded_rectangle((bx0, by0, bx0 + tw + 84, by0 + th + 54), radius=34, fill=(220, 38, 38, 240))
        od.text(
            ((WIDTH - tw) // 2, by0 + 22),
            hook_text,
            font=hook_font_base,
            fill=(255, 255, 255, 255),
            stroke_width=6,
            stroke_fill=(0, 0, 0, 255),
        )

        # Selo compacto de desconto no topo direito (usado no layout direto a partir do frame 0)
        badge_font = _load_font(44, bold=True)
        badge_txt = f"-{deal.discount_percent}% OFF" if deal.discount_percent > 0 else "OFERTA"
        badge_ov = Image.new("RGBA", (320, 92), (0, 0, 0, 0))
        bd = ImageDraw.Draw(badge_ov)
        bbb = bd.textbbox((0, 0), badge_txt, font=badge_font, stroke_width=3)
        btw, bth = bbb[2] - bbb[0], bbb[3] - bbb[1]
        bw = btw + 56
        bx_r = 310
        bd.rounded_rectangle((bx_r - bw, 8, bx_r, 82), radius=30, fill=(220, 38, 38, 250))
        bd.text(
            (bx_r - bw + 28, 18),
            badge_txt,
            font=badge_font,
            fill=(255, 255, 255, 255),
            stroke_width=3,
            stroke_fill=(0, 0, 0, 230),
        )

        header_ov = Image.new("RGBA", (WIDTH, 110), (0, 0, 0, 0))
        hd = ImageDraw.Draw(header_ov)
        if avatar:
            header_ov.alpha_composite(avatar, (88, 12))
        hd.text((184, 28), f"OFERTA {deal.source.upper()}", font=header_font, fill=(255, 255, 255, 240))

        # Card do produto (pré-renderizado com sombra + imagem)
        card_w, card_h = WIDTH - 180, 580
        card_ov = Image.new("RGBA", (card_w + 24, card_h + 26), (0, 0, 0, 0))
        cd_card = ImageDraw.Draw(card_ov)
        cd_card.rounded_rectangle((14, 18, card_w + 14, card_h + 18), radius=36, fill=(0, 0, 0, 110))
        cd_card.rounded_rectangle((0, 0, card_w, card_h), radius=36, fill=(255, 255, 255, 250))
        if product_img:
            px = (card_w - product_img.width) // 2
            py = (card_h - product_img.height) // 2
            card_ov.alpha_composite(product_img, (px, py))
        else:
            pbb = cd_card.textbbox((0, 0), deal.source.upper(), font=placeholder_font)
            cd_card.text(((card_w - (pbb[2] - pbb[0])) // 2, 230), deal.source.upper(), font=placeholder_font, fill="#0f172a")

        title_ov = Image.new("RGBA", (WIDTH, 130), (0, 0, 0, 0))
        td = ImageDraw.Draw(title_ov)
        ty = 6
        for line in title_lines:
            lth = _draw_centered_text(td, line, ty, title_font, "#f8fafc")
            ty += lth + 10

        old_price_str = f"De {format_brl(deal.original_price)}" if (deal.original_price and deal.original_price > deal.price > 0) else ""
        old_price_ov = None
        old_ox = old_ow = old_oh = 0
        if old_price_str:
            old_price_ov = Image.new("RGBA", (WIDTH, 76), (0, 0, 0, 0))
            opd = ImageDraw.Draw(old_price_ov)
            ob = opd.textbbox((0, 0), old_price_str, font=old_price_font)
            old_ow, old_oh = ob[2] - ob[0], ob[3] - ob[1]
            old_ox = (WIDTH - old_ow) // 2
            opd.text((old_ox, 8), old_price_str, font=old_price_font, fill=(226, 232, 240, 225))

        price_str = format_brl(deal.price) if deal.price > 0 else "VER PREÇO"
        price_ov = Image.new("RGBA", (WIDTH, 160), (0, 0, 0, 0))
        pd = ImageDraw.Draw(price_ov)
        pb = pd.textbbox((0, 0), price_str, font=new_price_font, stroke_width=5)
        pd.text(
            ((WIDTH - (pb[2] - pb[0])) // 2, 16),
            price_str,
            font=new_price_font,
            fill=(34, 197, 94, 255),
            stroke_width=5,
            stroke_fill=(5, 46, 22, 255),
        )

        eco_ov = None
        if savings > 1:
            eco_ov = Image.new("RGBA", (WIDTH, 110), (0, 0, 0, 0))
            ed = ImageDraw.Draw(eco_ov)
            eco_txt = f"ECONOMIZE {format_brl(savings)}!"
            eb = ed.textbbox((0, 0), eco_txt, font=eco_font)
            ew = (eb[2] - eb[0]) + 64
            ex0 = (WIDTH - ew) // 2
            ed.rounded_rectangle((ex0, 14, ex0 + ew, 90), radius=32, fill=(250, 204, 21, 240))
            _draw_centered_text(ed, eco_txt, 30, eco_font, "#0f172a")

        # CTA final em destaque: bloco maior, com borda branca, número grande e instrução clara
        _num = achadinho_num(deal.deal_id)
        site_txt = re.sub(r"^https?://", "", str(self.settings.site_url or "")).strip("/")
        cta_h = 360 if site_txt else 300
        cta_ov = Image.new("RGBA", (WIDTH, cta_h), (0, 0, 0, 0))
        cd = ImageDraw.Draw(cta_ov)
        cta_x0, cta_x1 = VIRAL_SIDE_MARGIN - 40, WIDTH - VIRAL_SIDE_MARGIN + 40
        cd.rounded_rectangle((cta_x0 - 6, 4, cta_x1 + 6, 156), radius=40, fill=(255, 255, 255, 255))
        cd.rounded_rectangle((cta_x0, 10, cta_x1, 150), radius=36, fill=(234, 88, 12, 255))
        _draw_centered_text(cd, f"Nº {_num} NA VITRINE!" if _num else "LINK NA VITRINE!", 34, _load_font(68, bold=True), "#ffffff")
        cd.rounded_rectangle((cta_x0 + 30, 172, cta_x1 - 30, 268), radius=30, fill=(250, 204, 21, 255))
        _draw_centered_text(cd, "TOQUE NO LINK DO PERFIL", 192, _load_font(46, bold=True), "#0f172a")
        if site_txt:
            _draw_centered_text(cd, site_txt, 292, _fit_font(site_txt, WIDTH - 2 * VIRAL_SIDE_MARGIN + 60, 44), "#ffffff")
        # Faixa fixa durante o vídeo: o espectador já sabe onde achar o produto antes do fim
        link_strip = Image.new("RGBA", (WIDTH, 150 if site_txt else 96), (0, 0, 0, 0))
        ls = ImageDraw.Draw(link_strip)
        ls.rounded_rectangle((VIRAL_SIDE_MARGIN - 20, 6, WIDTH - VIRAL_SIDE_MARGIN + 20, 144 if site_txt else 90), radius=28, fill=(15, 23, 42, 235), outline=(250, 204, 21, 255), width=4)
        _draw_centered_text(ls, (f"Nº {_num} • LINK NO PERFIL" if _num else "LINK NA VITRINE DO PERFIL"), 20, _load_font(40, bold=True), "#facc15")
        if site_txt:
            _draw_centered_text(ls, site_txt, 84, _fit_font(site_txt, WIDTH - 2 * VIRAL_SIDE_MARGIN, 36), "#ffffff")

        # Capa/gancho do Ato 1: foto do produto num disco branco dentro do anel pulsante
        # (antes o Ato 1 mostrava só o anel vazio, e esse quadro virava a capa no TikTok/Shorts)
        hook_disc = None
        hook_disc_r = 250
        if product_img:
            d = hook_disc_r * 2
            hook_disc = Image.new("RGBA", (d, d), (0, 0, 0, 0))
            ImageDraw.Draw(hook_disc).ellipse((0, 0, d - 1, d - 1), fill=(255, 255, 255, 255))
            pi = product_img.copy()
            pi.thumbnail((int(d * 0.66), int(d * 0.66)), Image.Resampling.LANCZOS)
            hook_disc.alpha_composite(pi, ((d - pi.width) // 2, (d - pi.height) // 2))
        hook_price_ov = Image.new("RGBA", (WIDTH, 120), (0, 0, 0, 0))
        _draw_centered_text(ImageDraw.Draw(hook_price_ov), f"POR {format_brl(deal.price)}", 10, _load_font(84, bold=True), "#ffffff")

        cap_cache: dict[tuple[int, int], Image.Image] = {}
        total_frames = max(1, int(total_dur * fps))
        act1_frames = int(act1_dur * fps)
        act2_end_frame = int(act2_end * fps)

        writer = cv2.VideoWriter(str(raw_video_path), cv2.VideoWriter_fourcc(*"mp4v"), float(fps), (WIDTH, HEIGHT))
        try:
            for f_idx in range(total_frames):
                t_sec = f_idx / float(fps)

                if f_idx < act1_frames:
                    # ATO 1 — Hook visual (0s a 2.3s)
                    if hook_frames:
                        frame = hook_frames[f_idx % len(hook_frames)].copy()
                    else:
                        pulse = 0.5 + 0.5 * math.sin(t_sec * 6.0)
                        c_top = top_bgr * (0.85 + 0.25 * pulse)
                        c_bot = bot_bgr * (0.9 + 0.2 * (1.0 - pulse))
                        col = np.clip(c_top * (1.0 - y_lin) + c_bot * y_lin, 0, 255).astype(np.uint8)
                        frame = np.broadcast_to(col, (HEIGHT, WIDTH, 3)).copy()
                        ring_r = int(260 + 180 * pulse)
                        if hook_disc is not None:
                            ring_r = int(hook_disc_r + 20 + 70 * pulse)
                            _blend_rgba_roi(frame, hook_disc, WIDTH // 2 - hook_disc_r, HEIGHT // 2 - hook_disc_r)
                        cv2.circle(frame, (WIDTH // 2, HEIGHT // 2), ring_r, acc_bgr, 12)
                    if hook_disc is not None and deal.price > 0:
                        _blend_rgba_roi(frame, hook_price_ov, 0, HEIGHT // 2 + hook_disc_r + 110)

                    # Headline de choque com pop-in scale easing (0.65 -> 1.06 -> 1.0)
                    scale = _ease_pop_in(t_sec / 0.45, start_scale=0.65, peak=1.06)
                    if abs(scale - 1.0) > 0.01:
                        sw, sh = max(10, int(WIDTH * scale)), max(10, int(320 * scale))
                        scaled = hook_ov.resize((sw, sh), Image.Resampling.BILINEAR)
                        _blend_rgba_roi(frame, scaled, (WIDTH - sw) // 2, 220 + (320 - sh) // 2)
                    else:
                        _blend_rgba_roi(frame, hook_ov, 0, 220)
                else:
                    # ATO 2 e ATO 3 — Gradiente 1D ultra-rápido + bokeh + produto flutuante + queda de preço
                    shift = 0.08 * math.sin(t_sec * 1.8)
                    grad = np.clip(y_lin + shift, 0.0, 1.0)
                    col = np.clip(top_bgr * (1.0 - grad) + bot_bgr * grad, 0, 255).astype(np.uint8)
                    frame = np.broadcast_to(col, (HEIGHT, WIDTH, 3)).copy()

                    # Partículas bokeh sutis
                    bokeh_layer = frame.copy()
                    for bx, by, br, spd in bokeh_pts:
                        cy = int((by - t_sec * spd) % HEIGHT)
                        cx = int((bx + 20 * math.sin(t_sec + br)) % WIDTH)
                        cv2.circle(bokeh_layer, (cx, cy), br, acc_bgr, -1)
                    cv2.addWeighted(bokeh_layer, 0.14, frame, 0.86, 0, dst=frame)

                    # Header discreto da loja + selo de desconto imediatamente visível no frame 0
                    _blend_rgba_roi(frame, header_ov, 0, 66)
                    _blend_rgba_roi(frame, badge_ov, WIDTH - 390, 70)

                    # Produto GRANDE e centralizado já no frame 0 (com leve zoom/flutuação contínua)
                    act2_t = t_sec - act1_dur
                    float_y = int(10.0 * math.sin(act2_t * 3.0))
                    card_x = (WIDTH - card_w) // 2
                    _blend_rgba_roi(frame, card_ov, card_x, 165 + float_y)

                    # Título curto logo abaixo do card
                    _blend_rgba_roi(frame, title_ov, 0, 768)

                    # Queda de preço visível já no frame 0 + risco diagonal rápido (0.35s -> 0.70s)
                    if old_price_ov is not None:
                        _blend_rgba_roi(frame, old_price_ov, 0, 890)
                        strike_start = act1_dur + 0.35
                        if t_sec >= strike_start:
                            strike_p = min(1.0, (t_sec - strike_start) / 0.35)
                            x_end = int(old_ox - 10 + (old_ow + 20) * strike_p)
                            y_end = int(898 + old_oh - (old_oh * strike_p))
                            cv2.line(frame, (old_ox - 10, 898 + old_oh), (x_end, y_end), (68, 68, 239), 8, cv2.LINE_AA)

                    # Preço promocional GRANDE e legível já no frame 0 (com pop-in suave)
                    b_scale = _ease_pop_in(act2_t / 0.35, start_scale=0.90, peak=1.08)
                    if abs(b_scale - 1.0) > 0.01:
                        sw, sh = max(10, int(WIDTH * b_scale)), max(10, int(160 * b_scale))
                        p_scaled = price_ov.resize((sw, sh), Image.Resampling.BILINEAR)
                        _blend_rgba_roi(frame, p_scaled, (WIDTH - sw) // 2, 942 + (160 - sh) // 2)
                    else:
                        _blend_rgba_roi(frame, price_ov, 0, 942)

                    # Selo "ECONOMIZE R$ XX" + faixa "Nº X • LINK NO PERFIL" já no frame 0; CTA pulsante no ato final
                    if f_idx >= act2_end_frame:
                        pulse_cta = 1.0 + 0.06 * math.sin((t_sec - act2_end) * 9.0)
                        cw, ch = int(WIDTH * pulse_cta), int(cta_h * pulse_cta)
                        cta_scaled = cta_ov.resize((cw, ch), Image.Resampling.BILINEAR)
                        _blend_rgba_roi(frame, cta_scaled, (WIDTH - cw) // 2, VIRAL_PILL_Y + (cta_h - ch) // 2)
                    else:
                        if eco_ov is not None:
                            _blend_rgba_roi(frame, eco_ov, 0, VIRAL_PILL_Y + 6)
                        _blend_rgba_roi(frame, link_strip, 0, VIRAL_PILL_Y + 140)

                # Transição flash branco rápida apenas quando há Ato 1 de vídeo real
                if act1_frames > 0 and act1_frames - 2 <= f_idx <= act1_frames + 1:
                    alpha_flash = 0.78 if f_idx in (act1_frames - 1, act1_frames) else 0.35
                    cv2.addWeighted(np.full_like(frame, 255), alpha_flash, frame, 1.0 - alpha_flash, 0, dst=frame)

                # Legendas sincronizadas palavra por palavra (faixa compacta com cache em y=1070..1200)
                cap_strip = _render_word_caption_strip(timings, t_sec, cap_font, chunk_size=3, cache=cap_cache)
                if cap_strip is not None:
                    _blend_rgba_roi(frame, cap_strip, 0, VIRAL_CAPTION_Y_MIN - 20)

                # Barra de progresso fina animada no topo (y=48)
                prog_w = int((WIDTH - 120) * ((f_idx + 1) / float(total_frames)))
                cv2.rectangle(frame, (60, PROGRESS_BAR_Y), (WIDTH - 60, PROGRESS_BAR_Y + 10), (70, 85, 105), -1)
                cv2.rectangle(frame, (60, PROGRESS_BAR_Y), (60 + prog_w, PROGRESS_BAR_Y + 10), (94, 197, 34), -1)

                writer.write(frame)
        finally:
            writer.release()

        try:
            return self._mux_video_and_audio(
                raw_video_path,
                out_path,
                narration_text=None,
                total_duration_sec=total_dur,
                add_subtle_beat=add_subtle_beat,
                pregenerated_mp3=mp3_path if has_voice else None,
                sfx_events=sfx_events,
            )
        finally:
            mp3_path.unlink(missing_ok=True)

    def save_short_video(
        self,
        card_path: Path,
        duration_seconds: int = 8,
        fps: int = 24,
        voiceover_text: str | None = None,
    ) -> Path:
        """Modo legado: aplica zoom suave em card estático PNG."""
        base_bgr = cv2.imread(str(card_path))
        if base_bgr is None:
            raise RuntimeError(f"Não foi possível abrir o card: {card_path}")

        raw_video_path = self.shorts_dir / f"{card_path.stem}_raw.mp4"
        out_path = self.shorts_dir / f"{card_path.stem}.mp4"
        fourcc = cv2.VideoWriter_fourcc(*"mp4v")
        writer = cv2.VideoWriter(str(raw_video_path), fourcc, float(fps), (WIDTH, HEIGHT))
        total_frames = max(1, duration_seconds * fps)

        try:
            for i in range(total_frames):
                progress = i / max(1, total_frames - 1)
                scale = 1.0 + 0.05 * progress
                new_w = int(WIDTH * scale)
                new_h = int(HEIGHT * scale)
                zoomed = cv2.resize(base_bgr, (new_w, new_h), interpolation=cv2.INTER_LINEAR)
                x0 = (new_w - WIDTH) // 2
                y0 = (new_h - HEIGHT) // 2
                writer.write(zoomed[y0 : y0 + HEIGHT, x0 : x0 + WIDTH])
        finally:
            writer.release()

        return self._mux_video_and_audio(
            raw_video_path, out_path, voiceover_text, float(duration_seconds), add_subtle_beat=True
        )

    def generate_batch(
        self,
        deals: list[Deal],
        limit: int = 5,
        make_video: bool = True,
        fetch_remote_image: bool = True,
        with_voiceover: bool = True,
        dynamic: bool = True,
    ) -> list[tuple[Path, Path | None]]:
        results: list[tuple[Path, Path | None]] = []
        captions: list[str] = []

        for idx, deal in enumerate(deals[:limit]):
            card_path = self.save_card(deal, fetch_remote_image=fetch_remote_image)
            video_path: Path | None = None
            if make_video:
                if dynamic:
                    video_path = self.save_dynamic_short_video(
                        deal,
                        clip_index=idx,
                        fetch_remote_image=fetch_remote_image,
                        with_voiceover=with_voiceover,
                    )
                else:
                    voice_text = self.build_voiceover_script(deal) if with_voiceover else None
                    video_path = self.save_short_video(
                        card_path, duration_seconds=9, voiceover_text=voice_text
                    )
            results.append((card_path, video_path))

            price_str = format_brl(deal.price) if deal.price > 0 else "preço promocional"
            captions.append(
                f"## {deal.title}\n"
                f"- **Arquivo Card:** `{card_path.name}`\n"
                + (f"- **Arquivo Vídeo (Shorts/TikTok):** `{video_path.name}`\n" if video_path else "")
                + f"- **Título pronto (YouTube Shorts / TikTok):** 🔥 {deal.title[:65]} com -{deal.discount_percent}% OFF por {price_str}!\n"
                f"- **Descrição / Comentário Fixado:** Oferta verificada na {deal.source}! "
                f"Link na vitrine (link do perfil) 👉 {self.settings.site_url} "
                f"#ofertas #promocao #achadinhos #desconto\n"
            )

        if captions:
            (self.shorts_dir / "legendas.md").write_text(
                "# Legendas e Títulos Prontos (YouTube Shorts / TikTok / Pinterest)\n\n"
                + "\n---\n\n".join(captions),
                encoding="utf-8",
            )
        return results

    def build_animated_viral_video(
        self,
        clips: list[tuple[Path, list[str] | str, str, float]],
        narration_text: str,
        output_name: str = "viral_gatinho_animado.mp4",
        fps: int = 24,
        add_subtle_beat: bool = True,
    ) -> Path:
        """Junta clipes MP4 animados com micro-legendas rápidas estilo TikTok, CTA 'COMENTA QUERO', voz e trilha."""
        raw_video_path = self.shorts_dir / f"{Path(output_name).stem}_raw.mp4"
        out_path = self.shorts_dir / output_name
        fourcc = cv2.VideoWriter_fourcc(*"mp4v")
        writer = cv2.VideoWriter(str(raw_video_path), fourcc, float(fps), (WIDTH, HEIGHT))
        total_dur = 0.0

        try:
            for scene_idx, (clip_path, headlines, subline, max_dur_sec) in enumerate(clips):
                blocks = [headlines] if isinstance(headlines, str) else list(headlines or [""])
                is_last_scene = scene_idx == len(clips) - 1

                cap = cv2.VideoCapture(str(clip_path))
                src_fps = cap.get(cv2.CAP_PROP_FPS) or float(fps)
                frames: list[np.ndarray] = []
                while True:
                    ok, frame = cap.read()
                    if not ok:
                        break
                    frames.append(frame)
                cap.release()
                if not frames:
                    continue

                scene_dur = min(max_dur_sec, len(frames) / src_fps)
                total_dur += scene_dur
                target_frames = max(1, int(scene_dur * fps))

                block_overlays = [
                    _render_viral_overlay(
                        headline=blk,
                        subline=subline,
                        channel_invite_link=self.settings.channel_invite_link,
                        accent_yellow=(b_idx % 2 == 1),
                        show_comment_cta=(is_last_scene and b_idx == len(blocks) - 1),
                        site_url=self.settings.site_url,
                    )
                    for b_idx, blk in enumerate(blocks)
                ]

                for out_i in range(target_frames):
                    blk_idx = min(len(block_overlays) - 1, int((out_i / target_frames) * len(block_overlays)))
                    ov_bgr, ov_alpha = block_overlays[blk_idx]
                    src_idx = min(len(frames) - 1, int((out_i / fps) * src_fps))
                    frame = frames[src_idx]
                    fh, fw = frame.shape[:2]
                    target_ratio = WIDTH / HEIGHT
                    src_ratio = fw / fh
                    if src_ratio > target_ratio:
                        new_w = int(fh * target_ratio)
                        left = (fw - new_w) // 2
                        frame = frame[:, left : left + new_w]
                    else:
                        new_h = int(fw / target_ratio)
                        top = (fh - new_h) // 2
                        frame = frame[top : top + new_h, :]
                    resized = cv2.resize(frame, (WIDTH, HEIGHT), interpolation=cv2.INTER_LINEAR)
                    blended = (
                        resized.astype(np.float32) * (1.0 - ov_alpha) + ov_bgr * ov_alpha
                    ).astype(np.uint8)
                    writer.write(blended)
        finally:
            writer.release()

        return self._mux_video_and_audio(
            raw_video_path, out_path, narration_text, total_dur or 10.0, add_subtle_beat=add_subtle_beat
        )

    def render_episode_folder(self, episode_dir: Path, add_subtle_beat: bool = True) -> Path:
        """Lê episode.json + cena1..3.mp4 da pasta do episódio e renderiza o vídeo viral final."""
        ep_json = episode_dir / "episode.json"
        if not ep_json.exists():
            raise FileNotFoundError(f"Arquivo não encontrado: {ep_json}")

        data = json.loads(ep_json.read_text(encoding="utf-8"))
        clips: list[tuple[Path, list[str], str, float]] = []
        for sc in data.get("scenes", []):
            idx = int(sc["index"])
            clip_path = episode_dir / f"cena{idx}.mp4"
            if not clip_path.exists():
                raise FileNotFoundError(f"Clipe animado não encontrado: {clip_path}")
            clips.append(
                (
                    clip_path,
                    list(sc.get("micro_captions") or [data.get("theme", "OFERTA")]),
                    str(sc.get("subline", "")),
                    float(sc.get("duration_sec", 3.8)),
                )
            )
        output_name = f"{data.get('slug', episode_dir.name)}.mp4"
        return self.build_animated_viral_video(
            clips,
            narration_text=str(data.get("narration", "")),
            output_name=output_name,
            add_subtle_beat=add_subtle_beat,
        )

    def build_hybrid_product_short(
        self,
        product_clip_path: Path,
        title: str,
        price: float,
        original_price: float | None = None,
        store: str = "Oferta",
        intro_clip_path: Path | None = None,
        add_subtle_beat: bool = True,
    ) -> Path:
        """Monta vídeo híbrido 9:16: 2,8s de abertura do Gatinho + 5,5s do produto funcionando + voz e legendas."""
        if not product_clip_path.exists():
            raise FileNotFoundError(f"Clipe do produto não encontrado: {product_clip_path}")

        default_intro = self.hooks_dir / "cena2.mp4"
        intro = intro_clip_path if (intro_clip_path and intro_clip_path.exists()) else (
            default_intro if default_intro.exists() else None
        )

        price_str = format_brl(price) if price > 0 else "preço promocional"
        disc = (
            round(((original_price - price) / original_price) * 100)
            if (original_price and original_price > price > 0)
            else 0
        )
        short_title = title.split(" - ")[0].split(",")[0][:28].strip()
        sub_deal = f"{price_str} (-{disc}% OFF)" if disc > 0 else f"Por {price_str} na {store}"

        clips: list[tuple[Path, list[str] | str, str, float]] = []
        if intro:
            clips.append(
                (
                    intro,
                    ["OLHA ESSE ACHADINHO!", "DESCONTO REAL HOJE!"],
                    f"Encontrado na {store}!",
                    2.8,
                )
            )
        clips.append(
            (
                product_clip_path,
                [short_title.upper(), f"POR {price_str.upper()}!", "LINK NA VITRINE!"],
                sub_deal,
                5.8,
            )
        )

        price_int = int(round(price))
        if original_price and original_price > price > 0:
            old_int = int(round(original_price))
            narration = (
                f"Olha esse achadinho funcionando! {short_title}, de {old_int} por apenas {price_int} reais "
                f"na {store}! O link com desconto está na vitrine, no link do perfil!"
            )
        else:
            narration = (
                f"Olha esse achadinho funcionando! {short_title} por apenas {price_int} reais na {store}! "
                f"O link com desconto está na vitrine, no link do perfil!"
            )

        out_name = f"hibrido_{slugify(title, max_len=40)}.mp4"
        return self.build_animated_viral_video(
            clips,
            narration_text=narration,
            output_name=out_name,
            add_subtle_beat=add_subtle_beat,
        )
