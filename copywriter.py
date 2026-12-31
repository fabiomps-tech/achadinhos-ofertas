"""Gerador de textos persuasivos para Telegram e roteiros de atração para redes sociais."""

from __future__ import annotations

import html
import json
import urllib.error
import urllib.request

from config import Settings
from link_curto import link_do_post
from scraper import Deal


def format_brl(value: float) -> str:
    formatted = f"{value:,.2f}"
    return "R$ " + formatted.replace(",", "X").replace(".", ",").replace("X", ".")


class Copywriter:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    def build_telegram_post(self, deal: Deal) -> str:
        """Gera a mensagem formatada em HTML para publicação no canal do Telegram."""
        title = html.escape(deal.title)
        link = html.escape(link_do_post(deal, "telegram", self.settings.site_url))
        store = html.escape(deal.source)

        hook = self._generate_ai_hook(deal) or self._default_hook(deal)
        hook_safe = html.escape(hook)

        lines = [f"🔥 <b>{hook_safe}</b>", "", f"📦 <b>{title}</b>"]

        if deal.original_price and deal.original_price > deal.price > 0:
            savings = deal.original_price - deal.price
            lines.append(f"💸 De: <s>{format_brl(deal.original_price)}</s>")
            lines.append(
                f"✅ <b>Por: {format_brl(deal.price)}</b> "
                f"(<b>-{deal.discount_percent}% OFF</b> • Economia de {format_brl(savings)})"
            )
        elif deal.price > 0:
            lines.append(f"✅ <b>Por: {format_brl(deal.price)}</b>")

        badge = (getattr(deal, "price_badge", "") or "").strip()
        if badge:
            lines.append(f"🏆 <b>{html.escape(badge)}!</b>")

        coupon = (getattr(deal, "coupon", "") or "").strip()
        coupon_note = (getattr(deal, "coupon_note", "") or "").strip()
        if coupon:
            note_html = f" ({html.escape(coupon_note)})" if coupon_note else ""
            lines.append(f"🎟️ Cupom: <code>{html.escape(coupon)}</code>{note_html}")

        lines.extend(
            [
                f"🏬 Loja: {store}",
                "",
                f"🛒 <a href=\"{link}\"><b>PEGAR OFERTA AGORA</b></a>",
                "",
                "⚡ <i>Preço sujeito a alteração a qualquer momento. #publi · link de afiliado</i>",
            ]
        )
        return "\n".join(lines)

    def build_attraction_script(self, deal: Deal) -> str:
        """Gera roteiro curto para TikTok/Reels/Shorts/X atraindo público para o canal."""
        price_str = format_brl(deal.price) if deal.price > 0 else "preço promocional"
        old_str = (
            f" de {format_brl(deal.original_price)}"
            if deal.original_price and deal.original_price > deal.price
            else ""
        )
        invite = self.settings.channel_invite_link

        return (
            f"### Roteiro de Atração — {deal.title}\n"
            f"- **Gancho (0-3s):** \"Olha o preço que acabou de cair hoje! {deal.discount_percent}% de desconto real!\"\n"
            f"- **Corpo (3-12s):** \"{deal.title} saiu{old_str} por apenas {price_str} na {deal.source}.\"\n"
            f"- **Chamada (CTA):** \"O link com desconto já está no nosso canal gratuito de ofertas no Telegram (link na bio / comentários): {invite}\"\n"
            f"- **Legenda pronta:** 🔥 {deal.title} por {price_str} (-{deal.discount_percent}% OFF)! "
            f"Entre no canal gratuito de ofertas para receber promoções relâmpago antes de acabar 👉 {invite} #ofertas #promocao #achadinhos\n"
        )

    def build_top5_telegram_post(self, deals: list[Deal]) -> str:
        """Gera um resumão altamente compartilhável com os Top 5 maiores descontos do dia."""
        medals = ["1️⃣", "2️⃣", "3️⃣", "4️⃣", "5️⃣"]
        lines = [
            "🏆 <b>TOP 5 MAIORES DESCONTOS DE HOJE!</b>",
            "<i>Os maiores cortes de preço verificados na Amazon e Mercado Livre:</i>",
            "",
        ]
        for idx, deal in enumerate(deals[:5]):
            medal = medals[idx] if idx < len(medals) else f"{idx + 1}."
            title = html.escape(deal.title[:68] + ("..." if len(deal.title) > 68 else ""))
            link = html.escape(link_do_post(deal, "telegram", self.settings.site_url))
            price_str = format_brl(deal.price) if deal.price > 0 else "Ver oferta"
            disc_str = f" (<b>-{deal.discount_percent}% OFF</b>)" if deal.discount_percent > 0 else ""
            lines.append(f'{medal} <a href="{link}"><b>{title}</b></a>')
            lines.append(f"   ✅ {price_str}{disc_str} • {html.escape(deal.source)}")
            lines.append("")

        lines.extend(
            [
                "💡 <i>Salve ou encaminhe este Top 5 para alguém que está economizando hoje!</i>",
                f"🔎 Quer oferta de outro produto? Chame @agente_ofertas_br_bot",
            ]
        )
        return "\n".join(lines)

    def build_whatsapp_post(self, deal: Deal) -> str:
        """Formata oferta no padrão nativo do WhatsApp (*negrito*, ~riscado~) pronta para copiar e colar."""
        from voice_script import benefit_for

        link = link_do_post(deal, "whatsapp", self.settings.site_url)
        lines = [f"🔥 *OFERTA RELÂMPAGO ({deal.source})*", "", f"📦 *{deal.title}*"]
        benefit = benefit_for(deal.title)
        if benefit:
            lines.append(f"💡 _{benefit}_")
        if deal.original_price and deal.original_price > deal.price > 0:
            savings = deal.original_price - deal.price
            lines.append(f"💸 De: ~{format_brl(deal.original_price)}~")
            lines.append(
                f"✅ *Por: {format_brl(deal.price)}* (*-{deal.discount_percent}% OFF* • Economia de {format_brl(savings)})"
            )
        elif deal.price > 0:
            lines.append(f"✅ *Por: {format_brl(deal.price)}*")
        badge = (getattr(deal, "price_badge", "") or "").strip()
        if badge:
            lines.append(f"🏆 *{badge}!*")
        coupon = (getattr(deal, "coupon", "") or "").strip()
        coupon_note = (getattr(deal, "coupon_note", "") or "").strip()
        if coupon:
            note_txt = f" ({coupon_note})" if coupon_note else ""
            lines.append(f"🎟️ *Cupom:* `{coupon}`{note_txt}")
        lines.extend(
            [
                "",
                f"🛒 *Pegar oferta:* {link}",
                f"🌐 *Mais ofertas na vitrine:* {self.settings.site_url}/wa",
                "⏳ _Promoção por tempo limitado — o preço pode mudar a qualquer momento. Confira o valor atual no link. (#publi · link de afiliado)_",
            ]
        )
        return "\n".join(lines)

    def build_whatsapp_weekly_digest(self, deals: list[Deal]) -> str:
        """Gera resumo semanal altamente compartilhável com os destaques do grupo no WhatsApp."""
        medals = ["1️⃣", "2️⃣", "3️⃣", "4️⃣", "5️⃣"]
        lines = [
            "🏆 *RESUMÃO DA SEMANA — OS MAIS PROCURADOS!*",
            "_Se perdeu alguma oferta nos últimos dias, separamos os maiores destaques:_",
            "",
        ]
        for idx, deal in enumerate(deals[:5]):
            medal = medals[idx] if idx < len(medals) else f"{idx + 1}."
            link = link_do_post(deal, "whatsapp", self.settings.site_url)
            price_str = format_brl(deal.price) if deal.price > 0 else "Ver oferta"
            disc_str = f" (*-{deal.discount_percent}% OFF*)" if deal.discount_percent > 0 else ""
            lines.append(f"{medal} *{deal.title[:68]}*")
            lines.append(f"   ✅ {price_str}{disc_str} • {deal.source}")
            lines.append(f"   👉 {link}")
            lines.append("")

        lines.extend(
            [
                f"📲 *Convidou alguém para economizar?* Mande o link do grupo: {self.settings.site_url}/grupo",
                "⏳ _Promoções por tempo limitado — o preço pode mudar a qualquer momento. Confira o valor atual no link. (#publi · link de afiliado)_",
            ]
        )
        return "\n".join(lines)

    @staticmethod
    def _default_hook(deal: Deal) -> str:
        if deal.discount_percent >= 40:
            return "ALERTA DE PREÇO BAIXO! DESCONTO IMPERDÍVEL"
        if deal.discount_percent >= 25:
            return "OFERTA RELÂMPAGO ENCONTRADA"
        return "ACHADINHO DO DIA COM DESCONTO"

    def _generate_ai_hook(self, deal: Deal) -> str | None:
        """Se GEMINI_API_KEY estiver configurada, gera uma frase de chamada curta via API Gemini."""
        api_key = self.settings.gemini_api_key
        if not api_key:
            return None

        savings_info = ""
        if deal.original_price and deal.original_price > deal.price > 0:
            savings = deal.original_price - deal.price
            savings_info = f", economia real de {format_brl(savings)}"

        prompt = (
            "Crie UMA frase curta e persuasiva (máximo 10 palavras, em português do Brasil, sem aspas e sem emojis) "
            "para anunciar esta oferta no Telegram destacando a economia em reais (R$) e o benefício prático do produto. "
            "Evite clichês genéricos como 'oferta imperdível' ou 'aproveite agora'. "
            f"Produto: {deal.title} | Preço: {format_brl(deal.price)} | Desconto: {deal.discount_percent}%{savings_info}."
        )
        endpoint = (
            "https://generativelanguage.googleapis.com/v1beta/models/"
            f"gemini-flash-lite-latest:generateContent?key={api_key}"
        )
        payload = json.dumps({"contents": [{"parts": [{"text": prompt}]}]}).encode("utf-8")
        req = urllib.request.Request(
            endpoint,
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=8) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                text = (
                    data.get("candidates", [{}])[0]
                    .get("content", {})
                    .get("parts", [{}])[0]
                    .get("text", "")
                    .strip()
                )
                return text.splitlines()[0].strip('"\' ') if text else None
        except (urllib.error.URLError, TimeoutError, KeyError, IndexError, OSError):
            return None

