"""Publica no YouTube um vídeo longo já montado (ex.: Presentes de Natal).

Uso: python publish_long.py <pasta> <prefixo> [titulo]
Lê <prefixo>.json, <prefixo>.mp4, <prefixo>_thumb.png e <prefixo>_descricao.txt da pasta,
sobe o vídeo como público, coloca a capa e confere se foi para o canal certo (YT_CHANNEL_ID).
"""

from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

from youtube_client import YouTubeUploader

BASE = Path(__file__).resolve().parent


def read_description(path: Path) -> str:
    text = path.read_text(encoding="utf-8")
    marker = "DESCRIÇÃO:\n"
    return text.split(marker, 1)[1].strip() if marker in text else text.strip()


def main(folder: str, prefix: str, title: str | None = None) -> int:
    d = Path(folder)
    info = json.loads((d / f"{prefix}.json").read_text(encoding="utf-8"))
    video = d / info["video"]
    thumb = d / info["thumb"]
    description = read_description(d / info["descricao"])
    title = (title or info["titulo"]).strip()[:100]
    tags = ["presentes de natal", "presente de natal barato", "achadinhos", "ofertas", "mercado livre",
            "amigo secreto", "natal 2026", "promoção"]

    uploader = YouTubeUploader(BASE)
    yt = uploader._get_service()
    from googleapiclient.http import MediaFileUpload

    body = {
        "snippet": {"title": title, "description": description[:4900], "tags": tags,
                    "categoryId": "22", "defaultLanguage": "pt-BR", "defaultAudioLanguage": "pt-BR"},
        "status": {"privacyStatus": "public", "selfDeclaredMadeForKids": False},
    }
    req = yt.videos().insert(part="snippet,status", body=body,
                             media_body=MediaFileUpload(str(video), mimetype="video/mp4", resumable=True))
    resp = None
    while resp is None:
        _, resp = req.next_chunk()
    vid = resp["id"]
    expected = os.getenv("YT_CHANNEL_ID", "").strip()
    actual = str((resp.get("snippet") or {}).get("channelId") or "")
    if expected and actual and actual != expected:
        print(f"ERRO: foi para o canal {actual}, esperado {expected}. Vídeo {vid} precisa ser removido.")
        return 2
    try:
        yt.thumbnails().set(videoId=vid, media_body=MediaFileUpload(str(thumb), mimetype="image/png")).execute()
        print("Capa aplicada.")
    except Exception as exc:  # capa personalizada pode exigir canal verificado
        print(f"Aviso: não consegui aplicar a capa ({exc}).")

    url = f"https://youtu.be/{vid}"
    log = BASE / "data" / "long_videos_log.json"
    data = json.loads(log.read_text(encoding="utf-8")) if log.exists() else []
    data.append({"prefix": prefix, "title": title, "url": url,
                 "uploaded_at": datetime.now(timezone.utc).isoformat(timespec="seconds")})
    log.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"PUBLICADO: {url}")
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:4]))
