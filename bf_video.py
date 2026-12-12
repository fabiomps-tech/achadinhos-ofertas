"""Vídeo 9:16 do formato "Black Friday REAL ou FALSA?".

Três atos (~10s): gancho com o "De/Por" -> gráfico do histórico desenhando -> carimbo do veredito + CTA.
Só renderiza com veredito real, meia ou falsa. "Inconclusivo" não vira vídeo.
"""

from __future__ import annotations

import textwrap
from datetime import timezone
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw

from copywriter import format_brl
from voice_script import store_phrase, voice_for
from media_generator import (
    HEIGHT,
    WIDTH,
    MediaGenerator,
    _download_image,
    _draw_centered_text,
    _ease_pop_in,
    _load_font,
    generate_sfx_wavs,
)
from price_check import PricePoint, Verdict
from scraper import Deal
from site_builder import slugify

ACT1_END = 3.0
ACT2_END = 6.6
TOTAL = 10.0

VERDICT_STYLE = {
    # cor do carimbo, cor do texto, emoji do título
    "real": ("#16a34a", "#ffffff", "✅"),
    "meia": ("#f59e0b", "#111827", "⚠️"),
    "falsa": ("#dc2626", "#ffffff", "❌"),
}


def _short_name(title: str, limit: int = 48) -> str:
    name = title.split(" - ")[0].split(",")[0].strip()
    return name if len(name) <= limit else name[: limit - 1].rstrip() + "…"


def _reais(value: float) -> str:
    return f"{int(round(value))} reais"


NARRATION_RATE = "+25%"  # roteiro curto + voz um pouco mais rápida = ~10s


def _spoken_name(title: str) -> str:
    """Nome curto para a narração (3 primeiras palavras, sem a marca 'EXEMPLO' etc.)."""
    words = [w for w in _short_name(title, 80).split() if w.upper() != "EXEMPLO"][:3]
    while words and words[-1].lower() in {"com", "de", "da", "do", "para", "e", "sem"}:
        words.pop()  # evita "Echo Dot com" na fala
    return " ".join(words) or "Esse produto"


def build_narration(deal: Deal, verdict: Verdict) -> str:
    """Roteiro de ~20 palavras (~10s): gancho -> veredito -> CTA."""
    hook = f"{_spoken_name(deal.title)} por {_reais(deal.price)}: real ou falsa?"
    typical = int(round(verdict.typical_before or 0))
    if verdict.kind == "real":
        if verdict.lowest_before and deal.price < verdict.lowest_before:
            body = f"Menor preço {verdict.period_text}, o normal é {typical}. Desconto real!"
        else:
            body = f"O normal é {typical}. Desconto real!"
        cta = "Link na vitrine, no perfil."
    elif verdict.kind == "falsa":
        if deal.original_price and verdict.highest_before and deal.original_price > verdict.highest_before * 1.1:
            body = f"O de {int(round(deal.original_price))} nunca existiu. Black Fraude!"
        else:
            if verdict.typical_before and deal.price > verdict.typical_before * 1.03:
                body = f"Está mais caro que o normal, que é uns {typical}. Black Fraude!"
            else:
                body = f"É o preço de sempre, uns {typical}. Não é promoção!"
        cta = "Oferta de verdade na vitrine do perfil."
    else:
        body = f"Caiu, mas já esteve por {int(round(verdict.lowest_before or 0))}. Meia-verdade!"
        cta = "Mais ofertas na vitrine do perfil."
    return f"{hook} {body} {cta}"


def build_post_texts(deal: Deal, verdict: Verdict, channel_link: str, history_source: str) -> dict[str, str]:
    emoji = VERDICT_STYLE[verdict.kind][2]
    name = _short_name(deal.title, 60)
    title = f"Black Friday REAL ou FALSA? {name} {emoji}"[:100]
    lines = [
        f"{emoji} Veredito: {verdict.label}",
        f"Hoje: {format_brl(deal.price)}"
        + (f" (anunciado como \"De {format_brl(deal.original_price)}\")" if deal.original_price else ""),
    ]
    if verdict.typical_before:
        lines.append(f"Preço normal no histórico: {format_brl(verdict.typical_before)}")
    if verdict.lowest_before:
        lines.append(f"Menor preço {verdict.period_text} (antes de hoje): {format_brl(verdict.lowest_before)}")
    lines += [
        f"Fonte do histórico: {history_source}",
        "",
        f"Só ofertas checadas na vitrine (link do perfil) 👉 {channel_link}",
        "#blackfriday #blackfraude #ofertas #achadinhos #promocao",
    ]
    return {"titulo": title, "descricao": "\n".join(lines)}


class BlackFridayCheckVideo:
    def __init__(self, generator: MediaGenerator) -> None:
        self.gen = generator
        self.settings = generator.settings

    # ---------- camadas estáticas ----------
    def _background(self, top: tuple[int, int, int], bottom: tuple[int, int, int]) -> Image.Image:
        t = np.linspace(0.0, 1.0, HEIGHT, dtype=np.float32)[:, None, None]
        arr = (np.array(top, np.float32) * (1 - t) + np.array(bottom, np.float32) * t).astype(np.uint8)
        return Image.fromarray(np.broadcast_to(arr, (HEIGHT, WIDTH, 3)).copy()).convert("RGBA")

    def _act1_base(self, deal: Deal, product_img: Image.Image | None) -> Image.Image:
        img = self._background((17, 17, 17), (40, 10, 10))
        d = ImageDraw.Draw(img)
        d.rounded_rectangle((330, 120, WIDTH - 330, 200), radius=40, fill="#111827", outline="#facc15", width=4)
        _draw_centered_text(d, "BLACK FRIDAY", 132, _load_font(46, bold=True), "#facc15")

        box = (140, 560, WIDTH - 140, 1160)
        d.rounded_rectangle(box, radius=36, fill="#ffffff")
        if product_img:
            pi = product_img.copy()
            pi.thumbnail((box[2] - box[0] - 80, box[3] - box[1] - 80), Image.Resampling.LANCZOS)
            img.alpha_composite(pi, (box[0] + (box[2] - box[0] - pi.width) // 2,
                                     box[1] + (box[3] - box[1] - pi.height) // 2))
        else:
            _draw_centered_text(d, deal.source.upper(), 830, _load_font(56, bold=True), "#111827")

        _draw_centered_text(d, _short_name(deal.title, 34), 1200, _load_font(48, bold=True), "#f8fafc")
        y = 1290
        if deal.original_price:
            old = f"De {format_brl(deal.original_price)}"
            f_old = _load_font(54)
            bb = d.textbbox((0, 0), old, font=f_old)
            x = (WIDTH - (bb[2] - bb[0])) // 2
            d.text((x, y), old, font=f_old, fill="#9ca3af")
            mid = y + (bb[3] - bb[1]) // 2 + 8
            d.line((x - 8, mid, x + bb[2] - bb[0] + 8, mid), fill="#ef4444", width=6)
            y += 80
        _draw_centered_text(d, f"por {format_brl(deal.price)}", y, _load_font(96, bold=True), "#22c55e")
        _draw_centered_text(d, store_phrase(deal.source), y + 125, _load_font(40), "#cbd5e1")
        return img

    def _hook_text(self) -> Image.Image:
        layer = Image.new("RGBA", (WIDTH, 300), (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        _draw_centered_text(d, "REAL OU", 10, _load_font(124, bold=True), "#ffffff")
        _draw_centered_text(d, "FALSA?", 140, _load_font(140, bold=True), "#facc15")
        return layer

    def _chart_geometry(self, history: list[PricePoint], current: float):
        x0, x1, y0, y1 = 150, WIDTH - 110, 560, 1240
        prices = [p.price for p in history] + [current]
        lo, hi = min(prices), max(prices)
        pad = max(1.0, (hi - lo) * 0.15)
        lo, hi = lo - pad, hi + pad
        t_first = history[0].observed_at.astimezone(timezone.utc).timestamp()
        t_last = max(history[-1].observed_at.astimezone(timezone.utc).timestamp(), t_first + 1)
        span = t_last - t_first

        def to_xy(ts: float, price: float) -> tuple[float, float]:
            # o último trecho do eixo (15%) fica para o ponto de "hoje"
            x = x0 + (x1 - x0) * 0.85 * ((ts - t_first) / span)
            y = y1 - (y1 - y0) * ((price - lo) / (hi - lo))
            return x, y

        pts = [to_xy(p.observed_at.astimezone(timezone.utc).timestamp(), p.price) for p in history]
        today = (x1, y1 - (y1 - y0) * ((current - lo) / (hi - lo)))
        return (x0, x1, y0, y1), pts, today, (lo, hi)

    def _act2_base(self, deal: Deal, verdict: Verdict, history: list[PricePoint], source: str) -> Image.Image:
        img = self._background((15, 23, 42), (30, 41, 59))
        d = ImageDraw.Draw(img)
        _draw_centered_text(d, "O HISTÓRICO", 230, _load_font(92, bold=True), "#ffffff")
        _draw_centered_text(d, "NÃO MENTE", 340, _load_font(92, bold=True), "#facc15")
        (x0, x1, y0, y1), _, _, _ = self._chart_geometry(history, deal.price)
        d.rounded_rectangle((x0 - 60, y0 - 50, x1 + 50, y1 + 110), radius=30, fill="#0b1220")
        f_lbl = _load_font(34)
        first = history[0].observed_at.strftime("%d/%m")
        d.text((x0 - 10, y1 + 40), first, font=f_lbl, fill="#94a3b8")
        bb = d.textbbox((0, 0), "hoje", font=f_lbl)
        d.text((x1 - (bb[2] - bb[0]), y1 + 40), "hoje", font=f_lbl, fill="#94a3b8")

        f_stat = _load_font(44, bold=True)
        y = 1420
        if verdict.typical_before:
            _draw_centered_text(d, f"Preço normal: {format_brl(verdict.typical_before)}", y, f_stat, "#e2e8f0")
            y += 70
        if verdict.lowest_before:
            _draw_centered_text(d, f"Menor {verdict.period_text}: {format_brl(verdict.lowest_before)}",
                                y, f_stat, "#e2e8f0")
            y += 70
        _draw_centered_text(d, f"Hoje: {format_brl(deal.price)}", y, _load_font(52, bold=True), "#facc15")
        _draw_centered_text(d, f"Fonte: {source}"[:60], 1760, _load_font(30), "#64748b")
        return img

    def _act3_base(self, deal: Deal, verdict: Verdict) -> Image.Image:
        stamp_color = VERDICT_STYLE[verdict.kind][0]
        tops = {"real": (5, 46, 22), "meia": (66, 40, 0), "falsa": (69, 10, 10)}
        img = self._background(tops[verdict.kind], (15, 23, 42))
        d = ImageDraw.Draw(img)
        _draw_centered_text(d, _short_name(deal.title, 34), 300, _load_font(48, bold=True), "#f8fafc")
        _draw_centered_text(d, f"por {format_brl(deal.price)}", 380, _load_font(64, bold=True), stamp_color)
        f_reason = _load_font(44, bold=True)
        y = 1120
        lines = [ln for reason in verdict.reasons[:2] for ln in textwrap.wrap(reason, width=34)][:4]
        for line in lines:
            _draw_centered_text(d, line, y, f_reason, "#f1f5f9")
            y += 66
        cta = {
            "real": "LINK NA VITRINE DO PERFIL",
            "meia": "MAIS OFERTAS NA VITRINE",
            "falsa": "SÓ OFERTA REAL NA VITRINE",
        }[verdict.kind]
        d.rounded_rectangle((70, 1560, WIDTH - 70, 1745), radius=32, fill="#229ed9")
        _draw_centered_text(d, cta, 1594, _load_font(46, bold=True), "#ffffff")
        _draw_centered_text(d, self.settings.site_url.replace("https://", "").rstrip("/"), 1664,
                            _load_font(36), "#e0f2fe")
        return img

    def _stamp(self, verdict: Verdict) -> Image.Image:
        bg, fg, _ = VERDICT_STYLE[verdict.kind]
        font = _load_font(104, bold=True)
        tmp = ImageDraw.Draw(Image.new("RGBA", (10, 10)))
        bb = tmp.textbbox((0, 0), verdict.label, font=font)
        w, h = bb[2] - bb[0] + 120, bb[3] - bb[1] + 90
        layer = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        d.rounded_rectangle((0, 0, w - 1, h - 1), radius=28, fill=bg, outline="#ffffff", width=8)
        d.text((60 - bb[0], 45 - bb[1]), verdict.label, font=font, fill=fg)
        return layer.rotate(-6, expand=True, resample=Image.Resampling.BICUBIC)

    # ---------- render ----------
    def render(
        self,
        deal: Deal,
        verdict: Verdict,
        history: list[PricePoint],
        history_source: str,
        fps: int = 30,
        with_audio: bool = True,
        fetch_remote_image: bool = True,
    ) -> Path:
        if verdict.kind not in VERDICT_STYLE:
            raise ValueError(f"Sem veredito para gerar vídeo ({verdict.kind}): {'; '.join(verdict.reasons)}")
        hist = sorted(history, key=lambda p: p.observed_at.astimezone(timezone.utc))
        if not hist:
            raise ValueError("Histórico vazio.")

        product_img = _download_image(deal.image_url) if fetch_remote_image else None
        act1 = self._act1_base(deal, product_img)
        hook = self._hook_text()
        act2 = self._act2_base(deal, verdict, hist, history_source)
        (_, x1, _, _), pts, today, _ = self._chart_geometry(hist, deal.price)
        act3 = self._act3_base(deal, verdict)
        stamp = self._stamp(verdict)
        stamp_color = VERDICT_STYLE[verdict.kind][0]

        out_dir = self.gen.shorts_dir
        stem = f"bf_check_{slugify(deal.title)[:50]}"
        raw_path = out_dir / f"{stem}_raw.mp4"
        out_path = out_dir / f"{stem}.mp4"

        # A duração acompanha a narração, para o CTA não ser cortado
        mp3_path = out_dir / f"{stem}.mp3"
        has_voice = False
        total = TOTAL
        if with_audio:
            has_voice, _ = self.gen._generate_voiceover_mp3(
                build_narration(deal, verdict), mp3_path, rate=NARRATION_RATE,
                voice=voice_for(deal.deal_id, deal.title),
            )
            if has_voice:
                total = max(TOTAL, self.gen._probe_audio_duration(mp3_path, fallback=TOTAL) + 0.8)
        act1_end = total * (ACT1_END / TOTAL)
        act2_end = total * (ACT2_END / TOTAL)

        writer = cv2.VideoWriter(str(raw_path), cv2.VideoWriter_fourcc(*"mp4v"), float(fps), (WIDTH, HEIGHT))
        n_frames = int(total * fps)
        try:
            for i in range(n_frames):
                t = i / fps
                if t < act1_end:
                    frame = act1.copy()
                    s = _ease_pop_in(min(1.0, t / 0.6), start_scale=0.4)
                    hk = hook.resize((max(1, int(hook.width * s)), max(1, int(hook.height * s))),
                                     Image.Resampling.BILINEAR)
                    frame.alpha_composite(hk, ((WIDTH - hk.width) // 2, 250 + (300 - hk.height) // 2))
                elif t < act2_end:
                    frame = act2.copy()
                    d = ImageDraw.Draw(frame)
                    prog = min(1.0, (t - act1_end) / 2.2)
                    # linha do preço de hoje (tracejada)
                    for xx in range(int(pts[0][0]), int(x1), 36):
                        d.line((xx, today[1], min(xx + 18, x1), today[1]), fill="#facc15", width=4)
                    shown = pts[: max(1, int(round(prog * len(pts))))]
                    if len(shown) > 1:
                        d.line(shown, fill="#38bdf8", width=8, joint="curve")
                    for px, py in shown:
                        d.ellipse((px - 10, py - 10, px + 10, py + 10), fill="#38bdf8")
                    if prog >= 1.0:
                        pulse = 14 + 6 * np.sin((t - act1_end) * 10)
                        d.line((pts[-1], today), fill="#facc15", width=6)
                        d.ellipse((today[0] - pulse, today[1] - pulse, today[0] + pulse, today[1] + pulse),
                                  fill="#facc15")
                else:
                    frame = act3.copy()
                    s = _ease_pop_in(min(1.0, (t - act2_end) / 0.45), start_scale=1.8, peak=0.94)
                    st = stamp.resize((max(1, int(stamp.width * s)), max(1, int(stamp.height * s))),
                                      Image.Resampling.BILINEAR)
                    frame.alpha_composite(st, ((WIDTH - st.width) // 2, 760 - st.height // 2))
                    d = ImageDraw.Draw(frame)
                    d.rectangle((0, 0, int(WIDTH * min(1.0, t / total)), 14), fill=stamp_color)
                writer.write(cv2.cvtColor(np.asarray(frame.convert("RGB")), cv2.COLOR_RGB2BGR))
        finally:
            writer.release()

        if not with_audio:
            if out_path.exists():
                out_path.unlink()
            raw_path.replace(out_path)
            return out_path

        sfx = generate_sfx_wavs(out_dir / "sfx")
        events = [
            (sfx["whoosh"], 0, 0.5),
            (sfx["whoosh"], int(act1_end * 1000), 0.5),
            (sfx["pop_ding"], int(act2_end * 1000) + 150, 0.8),
            (sfx["chime"], int((act2_end + 1.2) * 1000), 0.5),
        ]
        try:
            return self.gen._mux_video_and_audio(
                raw_path,
                out_path,
                None,
                total,
                add_subtle_beat=True,
                pregenerated_mp3=mp3_path if has_voice else None,
                sfx_events=events,
            )
        finally:
            mp3_path.unlink(missing_ok=True)
