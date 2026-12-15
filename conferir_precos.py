"""Conferência de preço dos Shorts agendados (desde 15/12/2026).

Usado pelas tarefas da fila (Chrome do Fabio) pouco antes de cada Short ir ao ar:

    python conferir_precos.py listar --horas 4
        Lista, em JSON, os Shorts do YouTube que vão ao ar nas próximas N horas:
        deal_id, nº, vídeo, horário (BRT), produto, loja, URL do produto e preço do vídeo.

    python conferir_precos.py conferir <deal_id> --preco-atual 123.45
    python conferir_precos.py conferir <deal_id> --esgotado
        Compara o preço lido agora na loja com o preço gravado no vídeo e decide:
        - subiu mais de 5% ou esgotou  -> CANCELAR (registra em data/cancelar_shorts.json)
        - igual ou mais barato         -> OK (registra a conferência)
        Imprime a decisão em JSON. Quem cancela o vídeo no YouTube Studio é a tarefa;
        depois ela roda `confirmar` para marcar como feito.

    python conferir_precos.py confirmar <deal_id> [--erro "motivo"]
        Marca o cancelamento como feito no YouTube Studio (ou registra o erro).

Os Shorts cancelados não contam no limite diário de 6 e o horário deles volta a ficar livre
(agent.py e render_media.yml leem data/cancelar_shorts.json).
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
CANCEL_PATH = DATA / "cancelar_shorts.json"
LIMITE_ALTA = 0.05  # cancela se o preço subir mais de 5%
BRT = timezone(timedelta(hours=-3))


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _parse(ts: str) -> datetime | None:
    try:
        dt = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def load_cancel_log(path: Path = CANCEL_PATH) -> list[dict]:
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (json.JSONDecodeError, OSError):
        return []
    return data if isinstance(data, list) else []


def cancelled_deal_ids(path: Path = CANCEL_PATH) -> set[str]:
    """deal_ids cujo Short foi (ou deve ser) cancelado por mudança de preço."""
    return {
        str(e.get("deal_id"))
        for e in load_cancel_log(path)
        if e.get("decisao") == "cancelar" and e.get("status") in ("pendente", "cancelado")
    }


def _save_cancel_log(entries: list[dict], path: Path = CANCEL_PATH) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(entries, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _queue_index() -> dict[str, dict]:
    from config import Settings
    from scraper import DealHunter, achadinho_num

    settings = Settings(db_path=DATA / "deals.db", dry_run=True)
    out: dict[str, dict] = {}
    for d in DealHunter(settings).load_queue_deals():
        out[d.deal_id] = {
            "titulo": d.title,
            "loja": d.source,
            "url": d.url,
            "preco_video": d.price,
            "preco_de": d.original_price,
            "num": achadinho_num(d.deal_id),
        }
    return out


def listar(horas: float, db_path: Path = DATA / "deals.db") -> list[dict]:
    now = _now()
    fim = now + timedelta(hours=horas)
    with sqlite3.connect(db_path) as conn:
        rows = conn.execute(
            "SELECT deal_id, remote_url, scheduled_for FROM published_videos "
            "WHERE platform = 'youtube' AND scheduled_for IS NOT NULL AND scheduled_for != ''"
        ).fetchall()
    ja = cancelled_deal_ids()
    fila = _queue_index()
    itens = []
    for deal_id, url, sched in rows:
        dt = _parse(sched)
        if not dt or not (now <= dt <= fim) or deal_id in ja:
            continue
        info = fila.get(deal_id, {})
        itens.append(
            {
                "deal_id": deal_id,
                "num": info.get("num"),
                "video": url,
                "video_id": (url or "").rstrip("/").split("/")[-1],
                "vai_ao_ar_brt": dt.astimezone(BRT).strftime("%d/%m %H:%M"),
                "produto": info.get("titulo", ""),
                "loja": info.get("loja", ""),
                "url_produto": info.get("url", ""),
                "preco_video": info.get("preco_video"),
            }
        )
    itens.sort(key=lambda i: i["vai_ao_ar_brt"])
    return itens


def decidir(preco_video: float | None, preco_atual: float | None, esgotado: bool) -> tuple[str, str]:
    if esgotado:
        return "cancelar", "produto esgotado ou indisponível"
    if not preco_video or preco_atual is None:
        return "ok", "sem preço para comparar"
    if preco_atual > preco_video * (1 + LIMITE_ALTA):
        alta = (preco_atual / preco_video - 1) * 100
        return "cancelar", f"preço subiu {alta:.0f}% (de R$ {preco_video:.2f} para R$ {preco_atual:.2f})"
    if preco_atual < preco_video:
        return "ok", f"preço caiu para R$ {preco_atual:.2f} (vídeo mostra R$ {preco_video:.2f})"
    return "ok", "preço igual ou quase igual"


def conferir(deal_id: str, preco_atual: float | None, esgotado: bool) -> dict:
    fila = _queue_index()
    info = fila.get(deal_id, {})
    preco_video = info.get("preco_video")
    decisao, motivo = decidir(preco_video, preco_atual, esgotado)
    entries = load_cancel_log()
    entry = {
        "deal_id": deal_id,
        "num": info.get("num"),
        "produto": info.get("titulo", ""),
        "preco_video": preco_video,
        "preco_atual": preco_atual,
        "esgotado": esgotado,
        "decisao": decisao,
        "motivo": motivo,
        "conferido_em": _now().isoformat(timespec="seconds"),
        "status": "pendente" if decisao == "cancelar" else "ok",
    }
    entries.append(entry)
    _save_cancel_log(entries)
    return entry


def confirmar(deal_id: str, erro: str = "") -> dict | None:
    entries = load_cancel_log()
    alvo = None
    for e in reversed(entries):
        if e.get("deal_id") == deal_id and e.get("decisao") == "cancelar":
            alvo = e
            break
    if alvo is None:
        return None
    if erro:
        alvo["status"] = "erro"
        alvo["erro"] = erro
    else:
        alvo["status"] = "cancelado"
        alvo["cancelado_em"] = _now().isoformat(timespec="seconds")
    _save_cancel_log(entries)
    return alvo


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    s1 = sub.add_parser("listar")
    s1.add_argument("--horas", type=float, default=4)
    s2 = sub.add_parser("conferir")
    s2.add_argument("deal_id")
    g = s2.add_mutually_exclusive_group(required=True)
    g.add_argument("--preco-atual", type=float)
    g.add_argument("--esgotado", action="store_true")
    s3 = sub.add_parser("confirmar")
    s3.add_argument("deal_id")
    s3.add_argument("--erro", default="")
    a = p.parse_args(argv)
    if a.cmd == "listar":
        out = listar(a.horas)
    elif a.cmd == "conferir":
        out = conferir(a.deal_id, a.preco_atual, a.esgotado)
    else:
        out = confirmar(a.deal_id, a.erro)
        if out is None:
            print(json.dumps({"erro": "nenhum cancelamento pendente para esse deal_id"}, ensure_ascii=False))
            return 1
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
