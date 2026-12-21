"""Fila do TikTok Studio (desde 15/12/2026).

A tarefa agendada "Achadinhos — agendar no TikTok Studio" (Chrome do Fabio) usa este script:

    python tiktok_studio.py listar --max 6
        Lista, em JSON, os vídeos do TikTok prontos (pasta output/tiktok_prontos, trazida do branch
        `media`) que ainda não foram agendados no Studio, cada um com a legenda (.txt) e um horário
        livre sugerido nos mesmos 6 horários do YouTube (11:30, 13:30, 16:30, 18:30, 20:00 ou 21:30,
        BRT, espelhando o horário agendado no YouTube quando futuro e livre).

    python tiktok_studio.py registrar <slug> --agendado-para 2026-12-15T11:30:00-03:00
        Anota em data/tiktok_studio_log.json que o vídeo foi agendado (para nunca repetir).

Antes de `listar`, traga os vídeos do branch media:
    git fetch --depth=1 origin media && git checkout FETCH_HEAD -- output/tiktok_prontos output/_index.json
(não faça commit da pasta output/).
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
LOG_PATH = ROOT / "data" / "tiktok_studio_log.json"
PASTA = ROOT / "output" / "tiktok_prontos"
INDEX = ROOT / "output" / "_index.json"
BRT = timezone(timedelta(hours=-3))
HORARIOS = ["11:30", "13:30", "16:30", "18:30", "20:00", "21:30"]
SOCIAL_LOG_PATH = ROOT / "data" / "social_log.json"
FILA_PATH = ROOT / "data" / "ofertas_fila.json"
MAX_IDADE_H = 24  # vídeos mais velhos podem ter preço desatualizado
LIMITE_MB = 3.7  # o Chrome controlado aceita até ~3,8 MB por envio


def _load_log(path: Path = LOG_PATH) -> list[dict]:
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (json.JSONDecodeError, OSError):
        return []
    return data if isinstance(data, list) else []


def _save_log(entries: list[dict], path: Path = LOG_PATH) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(entries, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _parse(ts: str) -> datetime | None:
    try:
        dt = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _slugs_cancelados() -> set[str]:
    """Produtos cujo Short foi cancelado na conferência de preço (não vão para o TikTok)."""
    try:
        from conferir_precos import load_cancel_log
        from site_builder import slugify
    except Exception:
        return set()
    out = set()
    for e in load_cancel_log():
        if e.get("decisao") == "cancelar" and e.get("produto"):
            out.add(slugify(str(e["produto"])))
    return {s for s in out if s}


def proximos_horarios(ocupados: set[str], qtd: int, agora: datetime | None = None) -> list[str]:
    """Próximos horários livres (ISO com -03:00), pulando os já ocupados."""
    agora = agora or datetime.now(timezone.utc)
    minimo = agora + timedelta(minutes=30)
    out: list[str] = []
    dia = minimo.astimezone(BRT).date()
    for _ in range(10):
        for h in HORARIOS:
            hh, mm = map(int, h.split(":"))
            cand = datetime(dia.year, dia.month, dia.day, hh, mm, tzinfo=BRT)
            iso = cand.isoformat()
            if cand < minimo or iso in ocupados:
                continue
            out.append(iso)
            if len(out) >= qtd:
                return out
        dia += timedelta(days=1)
    return out


def _horarios_youtube(
    social_log_path: Path = SOCIAL_LOG_PATH,
    fila_path: Path = FILA_PATH,
) -> dict[str, datetime]:
    """Mapa slug -> horário agendado no YouTube (em BRT), para espelhar no TikTok."""
    if not social_log_path.exists() or not fila_path.exists():
        return {}
    try:
        from site_builder import slugify
        social = json.loads(social_log_path.read_text(encoding="utf-8-sig"))
        fila = json.loads(fila_path.read_text(encoding="utf-8-sig"))
    except Exception:
        return {}
    if not isinstance(social, dict) or not isinstance(fila, list):
        return {}
    out: dict[str, datetime] = {}
    for deal_id, plats in social.items():
        if not isinstance(plats, dict) or not isinstance(plats.get("youtube"), dict):
            continue
        sched = _parse(plats["youtube"].get("scheduled_for") or "")
        if not sched or not str(deal_id).startswith("queue_"):
            continue
        try:
            idx = int(str(deal_id).rsplit("_", 1)[-1])
            title = str(fila[idx].get("title") or "")
        except (ValueError, IndexError, AttributeError):
            continue
        if title:
            out[slugify(title)] = sched.astimezone(BRT)
    return out


def _slugs_ativos_fila(fila_path: Path = FILA_PATH) -> set[str] | None:
    """Slugs atualmente presentes em ofertas_fila.json (evita subir vídeo de item removido)."""
    if not fila_path.exists():
        return None
    try:
        from site_builder import slugify
        fila = json.loads(fila_path.read_text(encoding="utf-8-sig"))
    except Exception:
        return None
    if not isinstance(fila, list):
        return None
    return {slugify(str(item.get("title") or "")) for item in fila if isinstance(item, dict) and item.get("title")}


def _extrair_num_vitrine(legenda: str) -> str | None:
    import re
    m = re.search(r"\bn[ºo°]\s*(\d+)\b", legenda, flags=re.IGNORECASE)
    return m.group(1) if m else None


def listar(max_itens: int = 6, agora: datetime | None = None,
           pasta: Path = PASTA, index_path: Path = INDEX, log_path: Path = LOG_PATH) -> list[dict]:
    agora = agora or datetime.now(timezone.utc)
    log = _load_log(log_path)
    feitos = {e.get("slug") for e in log}
    bloqueados = _slugs_cancelados()
    ativos_fila = _slugs_ativos_fila() if pasta == PASTA else None
    ocupados = {e.get("agendado_para") for e in log if e.get("agendado_para")}
    yt_horarios = _horarios_youtube()
    try:
        idx = json.loads(index_path.read_text(encoding="utf-8")) if index_path.exists() else {}
    except (json.JSONDecodeError, OSError):
        idx = {}
    candidatos = []
    for mp4 in sorted(pasta.glob("*.mp4")) if pasta.exists() else []:
        slug = mp4.stem
        txt = mp4.with_suffix(".txt")
        if slug in feitos or not txt.exists():
            continue
        if any(slug.startswith(b[:40]) or b.startswith(slug[:40]) for b in bloqueados):
            # preço subiu ou esgotou na conferência do YouTube (conferir_precos.py)
            continue
        if ativos_fila is not None and not any(slug.startswith(a[:40]) or a.startswith(slug[:40]) for a in ativos_fila):
            # item foi removido de ofertas_fila.json após renderização
            continue
        legenda_raw = txt.read_text(encoding="utf-8").strip()
        if "linksynergy" in legenda_raw.lower():
            continue
        if mp4.stat().st_size > LIMITE_MB * 1024 * 1024:
            continue
        quando = _parse(idx.get(f"tiktok_prontos/{mp4.name}", ""))
        if not quando or agora - quando > timedelta(hours=MAX_IDADE_H):
            continue
        candidatos.append((quando, slug, mp4, txt, legenda_raw))
    candidatos.sort(key=lambda c: c[0], reverse=True)  # mais novos primeiro (preço mais atual)
    escolhidos = []
    nums_vistos: set[str] = set()
    for item in candidatos:
        num = _extrair_num_vitrine(item[4])
        if num and num in nums_vistos:
            continue
        if num:
            nums_vistos.add(num)
        escolhidos.append(item[:4])
        if len(escolhidos) >= max_itens:
            break
    minimo = agora + timedelta(minutes=30)
    ocupados_run = set(ocupados)
    horarios_escolhidos: list[str] = []
    pendentes_idx: list[int] = []
    for i, (_quando, slug, _mp4, _txt) in enumerate(escolhidos):
        yt_dt = next(
            (dt for yslug, dt in yt_horarios.items() if slug.startswith(yslug[:40]) or yslug.startswith(slug[:40])),
            None,
        )
        if yt_dt and yt_dt >= minimo and yt_dt.isoformat() not in ocupados_run:
            iso = yt_dt.isoformat()
            ocupados_run.add(iso)
            horarios_escolhidos.append(iso)
        else:
            horarios_escolhidos.append("")
            pendentes_idx.append(i)
    if pendentes_idx:
        extras = proximos_horarios(ocupados_run, len(pendentes_idx), agora)
        for i, hora in zip(pendentes_idx, extras):
            horarios_escolhidos[i] = hora
    out = []
    for (quando, slug, mp4, txt), hora in zip(escolhidos, horarios_escolhidos):
        legenda = txt.read_text(encoding="utf-8").strip()
        out.append(
            {
                "slug": slug,
                "video": str(mp4),
                "tamanho_mb": round(mp4.stat().st_size / 1048576, 1),
                "renderizado_em": quando.isoformat(),
                "agendar_para": hora,
                "agendar_para_brt": datetime.fromisoformat(hora).strftime("%d/%m %H:%M"),
                "legenda": legenda,
            }
        )
    return out


def registrar(slug: str, agendado_para: str, log_path: Path = LOG_PATH) -> dict:
    log = _load_log(log_path)
    entry = {
        "slug": slug,
        "agendado_para": agendado_para,
        "registrado_em": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }
    log.append(entry)
    _save_log(log, log_path)
    return entry


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    s1 = sub.add_parser("listar")
    s1.add_argument("--max", type=int, default=6)
    s2 = sub.add_parser("registrar")
    s2.add_argument("slug")
    s2.add_argument("--agendado-para", required=True)
    a = p.parse_args(argv)
    out = listar(a.max) if a.cmd == "listar" else registrar(a.slug, a.agendado_para)
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
