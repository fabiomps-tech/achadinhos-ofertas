"""Link curto dos posts do Telegram e do WhatsApp: conta o clique no painel e abre a loja direto."""

from __future__ import annotations

import re
import time
import urllib.error
import urllib.parse
import urllib.request

from scraper import Deal, achadinho_num

CANAIS = {"telegram": "tg", "whatsapp": "wa"}
# Oferta nova: o envio da fila publica a vitrine (publicar_vitrine.yml), e o post espera até isto, somando todas.
ESPERA_TOTAL_S = 300
_prazo: float | None = None


def _numero(deal_id: str) -> int | None:
    """Aceita os dois formatos: queue_<hash>_<posição> e queue_<nº> (whatsapp_channel.py)."""
    m = re.match(r"^queue_(\d+)$", str(deal_id or ""))
    return int(m.group(1)) if m else achadinho_num(deal_id)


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


def _esperar_no_ar(url: str, checar=_no_ar, dormir=time.sleep) -> bool:
    global _prazo
    if _prazo is None:
        _prazo = time.monotonic() + ESPERA_TOTAL_S
    while not checar(url):
        if time.monotonic() >= _prazo:
            return False
        dormir(15)
    return True


def link_do_post(deal: Deal, canal: str, site_url: str, conferir=_esperar_no_ar) -> str:
    """Devolve o link curto; em qualquer dúvida, devolve o link de afiliado normal."""
    direto = deal.affiliate_url or deal.url
    num = _numero(deal.deal_id)
    sigla = CANAIS.get(canal)
    # Amazon: as regras do programa são rígidas com redirecionamento. Shopee: o PC já usa o link oficial
    # s.shopee.com.br/an_redir, que ainda não está no GitHub (e portanto não está no o.json).
    if not (num and sigla and site_url and deal.monetized) or re.search("amazon|shopee", deal.source or "", re.I):
        return direto
    curto = f"{site_url.rstrip('/')}/o/{num}/{sigla}"
    if canal == "telegram":
        # No Telegram o endereço não aparece; o destino vai junto porque o post sai antes de a vitrine atualizar.
        return f"{curto}?u={urllib.parse.quote(direto, safe='')}"
    return curto if conferir(curto) else direto
