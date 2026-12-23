"""Link curto dos posts do Telegram e do WhatsApp: conta o clique no painel e abre a loja direto."""

from __future__ import annotations

import urllib.error
import urllib.parse
import urllib.request

from scraper import Deal, achadinho_num

CANAIS = {"telegram": "tg", "whatsapp": "wa"}


class _SemRedirecionar(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):  # noqa: D102
        return None


def _no_ar(url: str) -> bool:
    """True se a oferta já está na vitrine publicada (HEAD não conta como clique)."""
    req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "AchadinhosBot/1.0"})
    try:
        urllib.request.build_opener(_SemRedirecionar).open(req, timeout=8)
    except urllib.error.HTTPError as exc:
        return exc.code == 302 and exc.headers.get("X-Oferta") == "sim"
    except OSError:
        return False
    return False


def link_do_post(deal: Deal, canal: str, site_url: str, conferir=_no_ar) -> str:
    """Devolve o link curto; em qualquer dúvida, devolve o link de afiliado normal."""
    direto = deal.affiliate_url or deal.url
    num = achadinho_num(deal.deal_id)
    sigla = CANAIS.get(canal)
    # Amazon fica com o link direto: as regras do programa são rígidas com redirecionamento.
    if not (num and sigla and site_url and deal.monetized) or "amazon" in (deal.source or "").lower():
        return direto
    curto = f"{site_url.rstrip('/')}/o/{num}/{sigla}"
    if canal == "telegram":
        # No Telegram o endereço não aparece; o destino vai junto porque o post sai antes de a vitrine atualizar.
        return f"{curto}?u={urllib.parse.quote(direto, safe='')}"
    return curto if conferir(curto) else direto
