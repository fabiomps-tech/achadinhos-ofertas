"""Vídeo longo 16:9 "Presentes de Natal com desconto", sempre ligado à vitrine.

- Só ofertas da fila com preço lido nas últimas 24 h (regra de preço do projeto).
- Cada presente mostra o nº do achadinho e o endereço da vitrine; a descrição abre com a vitrine (no vídeo
  longo o link da descrição é clicável), traz capítulos, #publi e o aviso de preço.
- Não publica nada: gera o MP4, a thumbnail e a descrição para o Fabio aprovar.

Uso: python christmas_video.py [quantidade]
"""

from __future__ import annotations

import asyncio
import json
import re
import subprocess
import sys
import textwrap
import unicodedata
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import imageio_ffmpeg
from PIL import Image, ImageDraw

from affiliate import AffiliateConverter
from config import Settings
from copywriter import format_brl
from media_generator import _download_image, _load_font, get_store_palette
from scraper import Deal, DealHunter, achadinho_num
from top5_video import H16, W16, _fmt_mmss, _make_gradient_bg, _probe_duration, _slide_to_segment
from voice_script import VOICES, benefit_for, spoken_name, store_phrase

BRT = ZoneInfo("America/Sao_Paulo")
NOT_GIFT = ("chuveiro", "desumidificador", "camera de seguranca", "cooktop", "purificador", "pneu", "oleo de motor")
GIFT_LABELS: tuple[tuple[tuple[str, ...], str], ...] = (
    (("boneca", "brinquedo", "lego", "carrinho", "pelucia", "patinete", "cama elastica", "pista", "infantil"), "Para a criançada"),
    (("shampoo", "condicionador", "serum", "perfume", "colonia", "chapinha", "secador", "maquiagem", "hidratante", "brae", "elseve"), "Para ela"),
    (("barbeador", "aparador", "oneblade", "parafusadeira", "furadeira", "lavadora", "karcher", "ferramenta", "chave"), "Para o pai"),
    (("panela", "air fryer", "airfryer", "fritadeira", "jantar", "prato", "cafeteira", "liquidificador", "travesseiro", "colchao"), "Para a casa e a família"),
    (("ps5", "playstation", "xbox", "nintendo", "controle", "jogo ", "gamer", "headset", "fone"), "Para quem joga e curte música"),
    (("meia", "copo", "caneca", "chinelo", "squeeze"), "Amigo secreto"),
    (("stanley", "garrafa", "termica"), "Presente que todo mundo quer"),
)


def _norm(t: str) -> str:
    return unicodedata.normalize("NFKD", t or "").encode("ascii", "ignore").decode("ascii").lower()


def gift_label(title: str) -> str:
    n = _norm(title)
    for keys, label in GIFT_LABELS:
        if any(k in n for k in keys):
            return label
    return "Presente útil"


def select_gifts(settings: Settings, n: int = 8, min_price: float = 40, max_price: float = 450) -> list[Deal]:
    hunter = DealHunter(settings)
    seen: set[str] = set()
    pool: list[Deal] = []
    for d in reversed(hunter.load_queue_deals(max_age_hours=24)):
        key = d.url.strip().lower()
        if key in seen or not (min_price <= d.price <= max_price) or any(k in _norm(d.title) for k in NOT_GIFT):
            continue
        seen.add(key)
        pool.append(d)
    # Amazon e Mercado Livre intercalados (meta: vendas na Amazon), depois do mais barato ao mais caro
    amz = [d for d in pool if "amazon" in d.source.lower()]
    oth = [d for d in pool if "amazon" not in d.source.lower()]
    picked: list[Deal] = []
    while len(picked) < n and (amz or oth):
        if amz:
            picked.append(amz.pop(0))
        if oth and len(picked) < n:
            picked.append(oth.pop(0))
    return sorted(picked, key=lambda d: d.price)


def _tts(text: str, mp3: Path, voice: str = VOICES["A"], rate: str = "+8%") -> bool:
    try:
        import edge_tts

        async def _run() -> None:
            await edge_tts.Communicate(text, voice=voice, rate=rate).save(str(mp3))

        asyncio.run(_run())
        return mp3.exists() and mp3.stat().st_size > 500
    except Exception:
        return False


def _site(settings: Settings) -> str:
    return re.sub(r"^https?://", "", settings.site_url or "").strip("/")


def _center(draw: ImageDraw.ImageDraw, text: str, y: int, font, fill, x0: int = 0, x1: int = W16) -> None:
    b = draw.textbbox((0, 0), text, font=font)
    draw.text((x0 + (x1 - x0 - (b[2] - b[0])) // 2, y), text, font=font, fill=fill)


def _stores_line(deals: list[Deal] | None) -> str:
    stores = {("Amazon" if "amazon" in d.source.lower() else "Mercado Livre") for d in (deals or [])}
    if stores == {"Amazon"}:
        return "Amazon • do mais barato ao mais caro"
    if stores == {"Mercado Livre"}:
        return "Mercado Livre • do mais barato ao mais caro"
    return "Amazon e Mercado Livre • do mais barato ao mais caro"


def _wrap_px(draw: ImageDraw.ImageDraw, text: str, font, max_w: int) -> list[str]:
    lines: list[str] = []
    cur = ""
    for word in text.split():
        test = f"{cur} {word}".strip()
        if cur and draw.textbbox((0, 0), test, font=font)[2] > max_w:
            lines.append(cur)
            cur = word
        else:
            cur = test
    if cur:
        lines.append(cur)
    return lines


def render_intro(settings: Settings, total: int, deals: list[Deal] | None = None) -> Image.Image:
    c = _make_gradient_bg((127, 29, 29), (20, 83, 45))
    d = ImageDraw.Draw(c)
    _center(d, f"{total} PRESENTES DE NATAL", 150, _load_font(84, bold=True), "#ffffff")
    _center(d, "COM DESCONTO DE VERDADE", 260, _load_font(56, bold=True), "#facc15")
    _center(d, _stores_line(deals), 350, _load_font(34), "#f1f5f9")
    d.rounded_rectangle((200, 445, W16 - 200, 570), radius=36, fill=(250, 204, 21, 255))
    _center(d, "Cada presente tem um Nº na vitrine", 470, _load_font(38, bold=True), "#0f172a")
    _center(d, _site(settings), 515, _load_font(30, bold=True), "#0f172a")
    return c.convert("RGB")


def render_gift(deal: Deal, idx: int, total: int, settings: Settings, fetch_remote_image: bool = True) -> Image.Image:
    top, bot, accent, _ = get_store_palette(deal.source)
    c = _make_gradient_bg(top, bot)
    d = ImageDraw.Draw(c)
    num = achadinho_num(deal.deal_id)
    d.rectangle((0, 0, W16, 62), fill=(127, 29, 29, 235))
    d.text((36, 15), f"PRESENTES DE NATAL • {idx} DE {total}", font=_load_font(28, bold=True), fill="#ffffff")
    cx0, cy0, cx1, cy1 = 48, 96, 548, 600
    d.rounded_rectangle((cx0 + 12, cy0 + 14, cx1 + 12, cy1 + 14), radius=28, fill=(0, 0, 0, 115))
    d.rounded_rectangle((cx0, cy0, cx1, cy1), radius=28, fill=(255, 255, 255, 252))
    img = _download_image(deal.image_url) if fetch_remote_image else None
    if img:
        img.thumbnail((440, 430), Image.Resampling.LANCZOS)
        c.alpha_composite(img, (cx0 + (cx1 - cx0 - img.width) // 2, cy0 + (cy1 - cy0 - img.height) // 2))
    if num:
        d.rounded_rectangle((cx0 + 16, cy0 + 16, cx0 + 190, cy0 + 82), radius=18, fill=(250, 204, 21, 255))
        d.text((cx0 + 32, cy0 + 26), f"Nº {num}", font=_load_font(40, bold=True), fill="#0f172a")
    rx = 590
    label = gift_label(deal.title).upper()
    lf = _load_font(28, bold=True)
    lw = d.textbbox((0, 0), label, font=lf)[2] + 40
    d.rounded_rectangle((rx, 96, rx + lw, 144), radius=18, fill=(22, 163, 74, 245))
    d.text((rx + 20, 104), label, font=lf, fill="#ffffff")
    d.text((rx, 160), f"{deal.source.upper()}" + (f"  •  -{deal.discount_percent}% OFF" if deal.discount_percent > 0 else ""),
           font=_load_font(26, bold=True), fill="#e2e8f0")
    ty = 204
    tf = _load_font(36, bold=True)
    for line in _wrap_px(d, deal.title, tf, W16 - rx - 40)[:3]:
        d.text((rx, ty), line, font=tf, fill="#ffffff", stroke_width=2, stroke_fill=(0, 0, 0, 200))
        ty += 46
    py = max(ty + 14, 350)
    if deal.original_price and deal.original_price > deal.price > 0:
        old = f"De {format_brl(deal.original_price)}"
        of = _load_font(32)
        ob = d.textbbox((0, 0), old, font=of)
        d.text((rx, py), old, font=of, fill="#cbd5e1")
        my = py + (ob[3] - ob[1]) // 2 + 4
        d.line((rx - 4, my, rx + ob[2] - ob[0] + 8, my), fill="#ef4444", width=5)
        py += 44
    d.text((rx, py), format_brl(deal.price), font=_load_font(80, bold=True), fill="#22c55e", stroke_width=4, stroke_fill=(5, 46, 22, 255))
    # Rodapé: a vitrine, sempre
    d.rounded_rectangle((rx, 548, W16 - 40, 620), radius=20, fill=(250, 204, 21, 250))
    d.text((rx + 22, 556), f"Nº {num} NA VITRINE" if num else "NA VITRINE", font=_load_font(30, bold=True), fill="#0f172a")
    d.text((rx + 22, 590), _site(settings), font=_load_font(22, bold=True), fill="#0f172a")
    d.text((48, 640), "Promoção por tempo limitado — o preço pode mudar a qualquer momento. #publi • link de afiliado",
           font=_load_font(20), fill="#e2e8f0")
    return c.convert("RGB")


def render_outro(settings: Settings) -> Image.Image:
    c = _make_gradient_bg((15, 23, 42), (127, 29, 29))
    d = ImageDraw.Draw(c)
    _center(d, "TODOS OS PRESENTES ESTÃO NA VITRINE", 170, _load_font(48, bold=True), "#facc15")
    _center(d, "Toque no link da descrição ou no link do perfil do canal", 270, _load_font(34), "#ffffff")
    d.rounded_rectangle((110, 360, W16 - 110, 470), radius=36, fill=(250, 204, 21, 255))
    _center(d, _site(settings), 392, _load_font(42, bold=True), "#0f172a")
    _center(d, "Procure o Nº de cada presente", 520, _load_font(36, bold=True), "#ffffff")
    return c.convert("RGB")


def render_thumbnail(deals: list[Deal]) -> Image.Image:
    c = _make_gradient_bg((185, 28, 28), (21, 128, 61))
    d = ImageDraw.Draw(c)
    d.text((40, 40), "PRESENTES", font=_load_font(120, bold=True), fill="#ffffff", stroke_width=6, stroke_fill=(0, 0, 0, 255))
    d.text((40, 175), "DE NATAL", font=_load_font(120, bold=True), fill="#facc15", stroke_width=6, stroke_fill=(0, 0, 0, 255))
    tf = _load_font(60, bold=True)
    tw = d.textbbox((0, 0), "COM DESCONTO", font=tf)[2]
    d.rounded_rectangle((40, 330, 40 + tw + 52, 420), radius=26, fill=(255, 255, 255, 255))
    d.text((66, 342), "COM DESCONTO", font=tf, fill="#b91c1c")
    x = 40
    for deal in deals[:3]:
        img = _download_image(deal.image_url)
        box = Image.new("RGBA", (250, 250), (255, 255, 255, 255))
        if img:
            img.thumbnail((230, 230), Image.Resampling.LANCZOS)
            box.alpha_composite(img, ((250 - img.width) // 2, (250 - img.height) // 2))
        c.alpha_composite(box, (x, 450))
        x += 270
    return c.convert("RGB")


def narration(deal: Deal, idx: int, total: int) -> str:
    num = achadinho_num(deal.deal_id)
    parts = [f"Presente {idx}: {gift_label(deal.title).lower()}. {spoken_name(deal.title)}."]
    b = benefit_for(deal.title)
    if b:
        parts.append(b)
    price = int(round(deal.price))
    if deal.original_price and deal.original_price > deal.price > 0:
        parts.append(f"De {int(round(deal.original_price))} por {price} reais {store_phrase(deal.source)}.")
    else:
        parts.append(f"Por {price} reais {store_phrase(deal.source)}.")
    if num:
        parts.append(f"Na vitrine, é o número {num}.")
    return " ".join(parts)


def build(settings: Settings, n: int = 8, fetch_remote_image: bool = True, with_voice: bool = True) -> dict:
    gifts = select_gifts(settings, n=n)
    if len(gifts) < 4:
        raise SystemExit(f"Só {len(gifts)} presentes com preço das últimas 24 h — poucos para um vídeo.")
    conv = AffiliateConverter(settings)
    for g in gifts:
        g.affiliate_url = conv.convert(g.url, channel="youtube").affiliate_url

    out = settings.output_dir / "youtube_long"
    tmp = out / "_tmp_natal"
    tmp.mkdir(parents=True, exist_ok=True)
    tag = datetime.now(BRT).strftime("%Y-%m-%d")
    final_mp4 = out / f"presentes_natal_{tag}.mp4"
    total = len(gifts)
    segs: list[Path] = []
    chapters: list[tuple[float, str]] = []
    t = 0.0

    def add(img: Image.Image, text: str, name: str, chapter: str | None) -> None:
        nonlocal t
        png, mp3, mp4 = tmp / f"{name}.png", tmp / f"{name}.mp3", tmp / f"{name}.mp4"
        img.save(png)
        ok = _tts(text, mp3) if with_voice else False
        dur = (_probe_duration(mp3, 8.0) + 0.9) if ok else 5.0
        _slide_to_segment(png, mp3 if ok else None, dur, mp4)
        if chapter:
            chapters.append((t, chapter))
        t += _probe_duration(mp4, dur)
        segs.append(mp4)

    site = _site(settings)
    add(render_intro(settings, total, gifts),
        f"{total} presentes de Natal com desconto de verdade, do mais barato ao mais caro! "
        f"Cada um tem um número. É só procurar o número na vitrine, no link da descrição.",
        "s00_intro", "Abertura")
    for i, g in enumerate(gifts, start=1):
        add(render_gift(g, i, total, settings, fetch_remote_image), narration(g, i, total), f"s{i:02d}",
            f"Nº {achadinho_num(g.deal_id)} — {g.title[:48]} ({format_brl(g.price)})")
    add(render_outro(settings),
        "Todos esses presentes estão na vitrine. Toque no link da descrição e procure o número de cada um. "
        "Os preços podem mudar a qualquer momento, então confira antes que acabe!",
        "s99_outro", "Onde comprar: a vitrine")

    ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
    lst = tmp / "concat.txt"
    lst.write_text("".join(f"file '{p.resolve().as_posix()}'\n" for p in segs), encoding="utf-8")
    subprocess.run([ffmpeg, "-y", "-f", "concat", "-safe", "0", "-i", str(lst), "-c:v", "libx264", "-preset", "veryfast",
                    "-crf", "21", "-pix_fmt", "yuv420p", "-c:a", "aac", "-ar", "44100", "-ac", "2", "-b:a", "128k",
                    "-movflags", "+faststart", str(final_mp4)], check=True, capture_output=True)
    thumb = out / f"presentes_natal_{tag}_thumb.png"
    render_thumbnail(gifts).save(thumb)

    title = f"{total} PRESENTES DE NATAL COM DESCONTO (de {format_brl(gifts[0].price)} a {format_brl(gifts[-1].price)})"
    items = "\n".join(
        f"Nº {achadinho_num(g.deal_id)} — {g.title} — {format_brl(g.price)}"
        + (f" (-{g.discount_percent}% OFF)" if g.discount_percent else "") + f"\n   Link direto: {g.affiliate_url}"
        for g in gifts
    )
    chap = "\n".join(f"{_fmt_mmss(s)} {label}" for s, label in chapters)
    description = (
        f"🛒 O link com desconto está na VITRINE: {settings.site_url}\n"
        f"Procure o Nº de cada presente na vitrine.\n\n"
        f"🎁 OS PRESENTES DO VÍDEO:\n{items}\n\n"
        f"⏱️ CAPÍTULOS:\n{chap}\n\n"
        "⏳ Promoção por tempo limitado — o preço pode mudar a qualquer momento. Confira o valor atual no link.\n"
        "#publi · Links de afiliado: o canal pode receber comissão, sem custo extra para você.\n"
        f"📲 Reserva: ofertas no Telegram {settings.channel_invite_link}\n\n"
        "#presentesdenatal #natal #achadinhos #ofertas #amigosecreto #publi"
    )
    desc = out / f"presentes_natal_{tag}_descricao.txt"
    desc.write_text(f"TÍTULO:\n{title}\n\nDESCRIÇÃO:\n{description}\n", encoding="utf-8")
    info = {"video": final_mp4.name, "thumb": thumb.name, "descricao": desc.name, "titulo": title,
            "duracao_s": round(t), "presentes": [{"num": achadinho_num(g.deal_id), "titulo": g.title,
                                                  "loja": g.source, "preco": g.price} for g in gifts]}
    (out / f"presentes_natal_{tag}.json").write_text(json.dumps(info, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(info, ensure_ascii=False, indent=1))
    return info


if __name__ == "__main__":
    build(Settings.from_env(), n=int(sys.argv[1]) if len(sys.argv) > 1 else 8)
