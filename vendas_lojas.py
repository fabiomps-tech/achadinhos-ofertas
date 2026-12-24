"""Lê as vendas de afiliado (Mercado Livre e Magalu) e manda para o painel de cliques.

Roda no PC, no mesmo navegador dos outros robôs. As vendas vão direto para o painel (com senha);
nunca grave esses números no repositório, que é público.

    python vendas_lojas.py             # lê os últimos 30 dias e envia
    python vendas_lojas.py --login     # abre as lojas para entrar uma vez na conta
    python vendas_lojas.py --mostrar   # só mostra o que leu, sem enviar
"""
from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import os
import re
import sys
import unicodedata
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

PAINEL = "https://painel-achadinhos.pages.dev/vendas"
BRT = timezone(timedelta(hours=-3))
ML_URL = "https://www.mercadolivre.com.br/afiliados/dashboard"
MAGALU_URL = "https://www.magazinevoce.com.br/admin/minhas-vendas/ultimas-vendas"
MESES = {m: i for i, m in enumerate("jan fev mar abr mai jun jul ago set out nov dez".split(), 1)}


def _id(loja: str, pedido: str, titulo: str) -> str:
    """Código próprio da venda: o número do pedido não sai do PC."""
    return hashlib.sha256(f"{loja}|{pedido}|{titulo}".encode()).hexdigest()[:24]


def _valores(texto: str) -> list[float]:
    """Preços do texto, mesmo quando a página separa reais e centavos em linhas ("R$\\n242\\n,\\n40")."""
    achados = re.findall(r"R\$\s*([\d.]+)(?:\s*,\s*(\d{2}))?", texto)
    return [float(r.replace(".", "") + "." + (c or "00")) for r, c in achados]


def ler_ml(texto: str, hoje: date) -> list[dict]:
    """Linhas da aba Vendas das Métricas do Mercado Livre."""
    vendas = []
    for bloco in re.split(r"\n(?=\s*\d{1,2}/[a-z]{3}\s*\n\s*#\d)", "\n" + texto)[1:]:
        m = re.match(r"\s*(\d{1,2})/([a-z]{3})\s*\n\s*#(\d+)\s*\n\s*(.+)", bloco)
        if not m or m[2] not in MESES:
            continue
        dia = date(hoje.year, MESES[m[2]], int(m[1]))
        if dia > hoje:
            dia = dia.replace(year=hoje.year - 1)
        titulo = m[4].strip()
        # Só depois do título: o nome do produto pode ter "R$" ou "unidade".
        resto = bloco[m.end():]
        valores = _valores(resto)
        if len(valores) < 2:
            continue
        un = re.search(r"(\d+)\s+unidade", resto)
        status = re.search(r"\b(EM REVIS[ÃA]O|APROVADA|CANCELADA|RECUSADA|PAGA|PENDENTE)\b", resto)
        vendas.append({
            "id": _id("ml", m[3], titulo), "loja": "Mercado Livre", "dia": dia.isoformat(), "titulo": titulo[:160],
            "valor": valores[0], "ganho": valores[1], "unidades": int(un[1]) if un else 1,
            "direta": 1 if "Venda direta" in resto else 0 if "Venda indireta" in resto else None,
            "status": status[1].lower() if status else "",
        })
    return vendas


def ler_ml_cliques(texto: str) -> int | None:
    m = re.search(r"Cliques totais\s*\n(?:[^\d\n]*\n)*\s*([\d.]+)\s*(?:\n|$)", texto)
    return int(m[1].replace(".", "")) if m else None


def ler_ml_etiquetas(texto: str) -> list[dict]:
    """Tabela da aba Etiquetas de rastreamento: etiqueta, cliques, unidades, conversão, ganho."""
    i = texto.rfind("Taxa de conversão")
    linhas = re.findall(r"\n\s*([a-z0-9]{3,30})\s+([\d.]+)\s+([\d.]+)\s+[\d.,]+\s*%\s+R\$\s*([\d.]+)(?:\s*,\s*(\d{2}))?", texto[i:] if i >= 0 else "")
    return [{"nome": n, "cliques": int(c.replace(".", "")), "vendas": int(u.replace(".", "")), "ganho": float(r.replace(".", "") + "." + (ct or "00"))}
            for n, c, u, r, ct in linhas]


def ler_magalu(texto: str) -> list[dict]:
    """Pedidos da loja no Magazine Você. O nome do cliente aparece na página e não é guardado."""
    vendas = []
    for bloco in re.split(r"\n(?=\s*Pedido:)", "\n" + texto)[1:]:
        pedido = re.search(r"Pedido:\s*(\d+)", bloco)
        dia = re.search(r"(\d{2})/(\d{2})/(\d{4})", bloco)
        produto = re.search(r"Cliente\s+[^\n]+\s+([^\n]+)\s+Valor total", bloco)
        valor = re.search(r"Valor total\s+(R\$[^\n]+)", bloco)
        ganho = re.search(r"Sua comissão\s+(R\$[^\n]+)", bloco) or re.search(r"Comissão inicial\s+(R\$[^\n]+)", bloco)
        if not (pedido and dia and produto and valor and ganho):
            continue
        status = re.search(r"Pedido:\s*\d+\s+([^\n]+)", bloco)
        titulo = produto[1].strip()
        vendas.append({
            "id": _id("magalu", pedido[1], titulo), "loja": "Magazine Luiza", "dia": f"{dia[3]}-{dia[2]}-{dia[1]}",
            "titulo": titulo[:160], "valor": _valores(valor[1])[0], "ganho": _valores(ganho[1])[0], "unidades": 1,
            "direta": None, "status": status[1].strip().lower()[:20] if status else "",
        })
    return vendas


def _palavras(titulo: str) -> set[str]:
    sem_acento = unicodedata.normalize("NFKD", titulo).encode("ascii", "ignore").decode().lower()
    return {w for w in re.findall(r"[a-z0-9]+", sem_acento) if len(w) > 1} - {"de", "da", "do", "com", "para", "em", "sem"}


def achar_oferta(venda: dict, fila: list[dict]) -> int | None:
    """Número do achadinho vendido. A loja escreve o nome de outro jeito, então compara as palavras."""
    if venda.get("direta") == 0:
        return None  # a pessoa clicou em um produto e levou outro
    alvo, melhor = _palavras(venda["titulo"]), (0.0, 0)
    for num, oferta in enumerate(fila, 1):
        nossas = _palavras(oferta.get("title", ""))
        if oferta.get("source") != venda["loja"] or len(nossas) < 4 or str(oferta.get("added_at", ""))[:10] > venda["dia"]:
            continue
        melhor = max(melhor, (len(nossas & alvo) / len(nossas), num))
    return melhor[1] if melhor[0] >= 0.75 else None


def _esperar_texto(page, sinais: tuple[str, ...], segundos: int = 90) -> str:
    """O PC é lento: espera o conteúdo aparecer de verdade em vez de um tempo fixo."""
    for _ in range(segundos // 2):
        if re.search(r"login|identificacao|/lgz/|signin", page.url):
            raise RuntimeError("precisa entrar na conta (rode entrar_nas_lojas.bat)")
        texto = page.locator("body").inner_text(timeout=30000)
        if any(s in texto for s in sinais):
            return texto
        page.wait_for_timeout(2000)
    raise RuntimeError("a página não carregou")


def coletar_ml(page, hoje: date) -> tuple[list[dict], dict]:
    de = hoje - timedelta(days=29)
    fim = hoje + timedelta(days=1)
    faixa = f"{de}T00%3A00%3A00.000-03%3A00--{fim}T00%3A00%3A00.000-03%3A00"
    page.goto(f"{ML_URL}?filter_time_range={faixa}", wait_until="domcontentloaded", timeout=90000)
    texto = _esperar_texto(page, ("Ganho por venda",))
    cliques = ler_ml_cliques(texto)
    total = re.search(r"\n\s*(\d+)\s+vendas?\s*\n", texto)
    if cliques is None or not total:
        raise RuntimeError("a página de Métricas mudou de formato")
    vistas: dict[str, dict] = {}
    for _ in range(30):
        antes = len(vistas)
        vistas.update({v["id"]: v for v in ler_ml(texto, hoje)})
        if len(vistas) >= int(total[1]) or (antes and len(vistas) == antes):
            break
        proxima = page.locator("a.andes-pagination__link, button", has_text=re.compile(r"^\s*Seguinte\s*$"))
        if not proxima.count():
            break
        primeira = next(iter(ler_ml(texto, hoje)), {}).get("id")
        proxima.last.click()
        for _ in range(30):
            page.wait_for_timeout(1000)
            texto = page.locator("body").inner_text(timeout=30000)
            novas = ler_ml(texto, hoje)
            if novas and novas[0]["id"] != primeira:
                break
    vendas = list(vistas.values())
    if len(vendas) < int(total[1]):
        print(f"[ML] Atenção: li {len(vendas)} de {total[1]} vendas.")
    etiquetas: list[dict] = []
    try:
        page.locator("main").get_by_text("Etiquetas de rastreamento", exact=True).last.click(timeout=15000)
        etiquetas = ler_ml_etiquetas(_esperar_texto(page, ("Taxa de conversão",), 40))
    except Exception as exc:
        print(f"[ML] Não li as etiquetas: {str(exc).splitlines()[0][:120]}")
    return vendas, {"loja": "Mercado Livre", "de": de.isoformat(), "ate": hoje.isoformat(), "cliques": cliques, "etiquetas": etiquetas}


def coletar_magalu(page) -> list[dict]:
    page.goto(MAGALU_URL, wait_until="domcontentloaded", timeout=90000)
    return ler_magalu(_esperar_texto(page, ("Pedidos realizados em",)))


def _chave() -> str:
    segredo = os.getenv("CLOUDFLARE_API_TOKEN", "").strip()
    if not segredo:
        raise RuntimeError("falta CLOUDFLARE_API_TOKEN no .env")
    return hmac.new(segredo.encode(), b"painel-stats", hashlib.sha256).hexdigest()


def enviar(vendas: list[dict], resumos: list[dict]) -> None:
    import requests

    r = requests.post(PAINEL, json={"vendas": vendas, "resumos": resumos}, timeout=40,
                      headers={"Authorization": f"Bearer {_chave()}", "User-Agent": "AchadinhosVendas/1.0"})
    if r.status_code != 200:
        raise RuntimeError(f"o painel respondeu {r.status_code}")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--login", action="store_true")
    p.add_argument("--mostrar", action="store_true")
    args = p.parse_args(argv)
    from browser_local import interactive_login, open_browser_context
    from config import load_dotenv

    if args.login:
        return interactive_login([ML_URL, MAGALU_URL])
    load_dotenv()
    hoje = datetime.now(BRT).date()
    vendas: list[dict] = []
    resumos: list[dict] = []
    falhas = 0
    with open_browser_context(headless=False) as ctx:
        page = ctx.new_page()
        for loja, ler in (("Mercado Livre", lambda: coletar_ml(page, hoje)), ("Magalu", lambda: (coletar_magalu(page), None))):
            try:
                novas, resumo = ler()
            except Exception as exc:
                falhas += 1
                print(f"[Vendas] {loja}: ERRO: {str(exc).splitlines()[0][:200]}")
                continue
            vendas += novas
            if resumo:
                resumos.append(resumo)
            print(f"[Vendas] {loja}: {len(novas)} venda(s) lida(s).")
    fila = json.loads((Path(__file__).resolve().parent / "data" / "ofertas_fila.json").read_text(encoding="utf-8"))
    for v in vendas:
        num = achar_oferta(v, fila)
        v["num"], v["oferta"] = num, fila[num - 1]["title"][:160] if num else ""
    if args.mostrar:
        for v in vendas:
            print(v["num"] or "-", v["dia"], v["loja"], v["titulo"][:60], v["valor"], v["ganho"], v["status"])
    elif vendas or resumos:
        try:
            enviar(vendas, resumos)
            print("[Vendas] Painel atualizado.")
        except Exception as exc:
            print(f"[Vendas] ERRO ao enviar: {str(exc)[:200]}")
            return 1
    return 1 if falhas else 0


if __name__ == "__main__":
    sys.exit(main())
