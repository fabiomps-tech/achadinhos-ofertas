"""Guarda a autorização do TikTok no repositório de forma criptografada.

O TikTok troca o refresh token a cada renovação, então a nuvem precisa salvar o token novo
depois de cada uso. O arquivo data/tiktok_token.enc guarda o token e as chaves do app do TikTok,
criptografados (Fernet) com uma chave derivada de YT_CLIENT_SECRET, que já está nos Secrets
do GitHub (e em youtube_client_secrets.json no PC). Assim não é preciso cadastrar outro Secret.

Uso:
  python tiktok_token_vault.py abrir   # data/tiktok_token.enc -> data/tiktok_token.json
  python tiktok_token_vault.py fechar  # data/tiktok_token.json -> data/tiktok_token.enc (e apaga o .json)
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent
ENC = BASE / "data" / "tiktok_token.enc"
PLAIN = BASE / "data" / "tiktok_token.json"
APP = BASE / "data" / "tiktok_app.json"


def _fernet(secret: str):
    from cryptography.fernet import Fernet

    key = base64.urlsafe_b64encode(hashlib.sha256(("tiktok-vault:" + secret).encode("utf-8")).digest())
    return Fernet(key)


def encrypt_bytes(data: bytes, secret: str) -> bytes:
    return _fernet(secret).encrypt(data)


def decrypt_bytes(data: bytes, secret: str) -> bytes:
    return _fernet(secret).decrypt(data)


def main(cmd: str) -> int:
    secret = os.getenv("YT_CLIENT_SECRET", "").strip()
    if not secret:
        print("TikTok: sem YT_CLIENT_SECRET; rascunhos do TikTok desligados nesta rodada.")
        return 0
    if cmd == "abrir":
        if not ENC.exists():
            print("TikTok: sem data/tiktok_token.enc; rascunhos desligados.")
            return 0
        try:
            bundle = json.loads(decrypt_bytes(ENC.read_bytes(), secret))
            PLAIN.write_text(json.dumps(bundle["token"], indent=2), encoding="utf-8")
            APP.write_text(json.dumps(bundle["app"]), encoding="utf-8")
            print("TikTok: autorização carregada.")
        except Exception as exc:
            print(f"TikTok: não consegui abrir a autorização ({type(exc).__name__}).")
        return 0
    if cmd == "fechar":
        if PLAIN.exists() and APP.exists():
            bundle = {"token": json.loads(PLAIN.read_text(encoding="utf-8")),
                      "app": json.loads(APP.read_text(encoding="utf-8"))}
            ENC.write_bytes(encrypt_bytes(json.dumps(bundle).encode("utf-8"), secret))
            print("TikTok: autorização guardada (criptografada).")
        for f in (PLAIN, APP):
            f.unlink(missing_ok=True)
        return 0
    print(__doc__)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1] if len(sys.argv) > 1 else ""))
