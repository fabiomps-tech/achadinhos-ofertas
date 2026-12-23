"""Helper para subir arquivos estáticos da pasta site/ e publicar no Cloudflare Pages."""

from __future__ import annotations

import base64
import hashlib
import json
import mimetypes
import os
import sys
import urllib.error
import urllib.request
import uuid
from pathlib import Path

from agent import AffiliateAgent
from config import Settings, load_dotenv

CF_API_BASE = "https://api.cloudflare.com/client/v4"
DEFAULT_ACCOUNT_ID = "dd1892779de5a5f352779e524423984e"
DEFAULT_PROJECT_NAME = "vitrineachadinhos"
_USER_AGENT = "AchadinhosAgent/1.0"


def upload_site_assets(jwt: str, site_dir: Path | None = None) -> dict[str, str]:
    s = Settings.from_env()
    agent = AffiliateAgent(s)
    idx_path, count = agent.rebuild_site_newest_first()
    root = site_dir or idx_path.parent
    print(f"[CF] Site reconstruído ({count} ofertas) em: {root}", flush=True)

    files = [p for p in sorted(root.rglob("*")) if p.is_file() and ".netlify" not in p.parts]
    manifest: dict[str, str] = {}
    payload_items: list[dict] = []

    for f in files:
        rel = "/" + f.relative_to(root).as_posix()
        raw = f.read_bytes()
        b64 = base64.b64encode(raw).decode("ascii")
        ext = f.suffix.lstrip(".").lower()
        key = hashlib.sha256((b64 + ext).encode("utf-8")).hexdigest()[:32]
        ctype = mimetypes.guess_type(f.name)[0] or "application/octet-stream"
        if f.suffix.lower() == ".html":
            ctype = "text/html; charset=utf-8"
        elif f.suffix.lower() == ".woff2":
            ctype = "font/woff2"
        elif f.suffix.lower() == ".webp":
            ctype = "image/webp"
        elif f.suffix.lower() == ".xml":
            ctype = "application/xml; charset=utf-8"
        elif f.suffix.lower() == ".txt":
            ctype = "text/plain; charset=utf-8"

        manifest[rel] = key
        payload_items.append(
            {
                "key": key,
                "value": b64,
                "metadata": {"contentType": ctype},
                "base64": True,
            }
        )

    # Envia em lotes de 20 arquivos
    batch_size = 20
    for i in range(0, len(payload_items), batch_size):
        batch = payload_items[i : i + batch_size]
        req = urllib.request.Request(
            "https://api.cloudflare.com/client/v4/pages/assets/upload",
            data=json.dumps(batch).encode("utf-8"),
            headers={
                "Authorization": f"Bearer {jwt}",
                "Content-Type": "application/json",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                res = json.loads(resp.read().decode("utf-8"))
                if not res.get("success"):
                    raise RuntimeError(f"CF upload batch error: {res}")
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"HTTP {exc.code}: {detail}") from exc

    manifest_path = s.output_dir / "cf_manifest.json"
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
    print(f"[CF] {len(manifest)} arquivo(s) enviados! Manifesto salvo em: {manifest_path}", flush=True)
    return manifest


def fetch_upload_token(api_token: str, account_id: str, project_name: str) -> str:
    """Obtém um upload-token JWT temporário usando o CLOUDFLARE_API_TOKEN."""
    url = f"{CF_API_BASE}/accounts/{account_id}/pages/projects/{project_name}/upload-token"
    req = urllib.request.Request(
        url,
        headers={"Authorization": f"Bearer {api_token}", "User-Agent": _USER_AGENT},
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Erro ao obter upload-token (HTTP {exc.code}): {detail}") from exc

    jwt = str((data.get("result") or {}).get("jwt") or "").strip()
    if not data.get("success") or not jwt:
        raise RuntimeError(f"Resposta inválida ao obter upload-token: {data}")
    return jwt


WORKER_DIR = Path(__file__).resolve().parent / "workers" / "vitrine"


def _worker_files() -> dict[str, tuple[bytes, str]]:
    """Código dos links curtos (/o/*), publicado junto com os arquivos da vitrine."""
    tipos = {"_worker.js": "application/javascript+module", "_routes.json": "application/json"}
    if not all((WORKER_DIR / n).is_file() for n in tipos):
        return {}
    return {n: ((WORKER_DIR / n).read_bytes(), t) for n, t in tipos.items()}


def _build_multipart_form(
    fields: dict[str, str], files: dict[str, tuple[bytes, str]] | None = None
) -> tuple[bytes, str]:
    boundary = f"----CFPagesBoundary{uuid.uuid4().hex}"
    chunks: list[bytes] = []
    for name, value in fields.items():
        chunks.append(f"--{boundary}\r\n".encode("utf-8"))
        chunks.append(f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode("utf-8"))
        chunks.append(value.encode("utf-8"))
        chunks.append(b"\r\n")
    for name, (content, ctype) in (files or {}).items():
        chunks.append(f"--{boundary}\r\n".encode("utf-8"))
        chunks.append(
            f'Content-Disposition: form-data; name="{name}"; filename="{name}"\r\nContent-Type: {ctype}\r\n\r\n'.encode("utf-8")
        )
        chunks.append(content)
        chunks.append(b"\r\n")
    chunks.append(f"--{boundary}--\r\n".encode("utf-8"))
    return b"".join(chunks), f"multipart/form-data; boundary={boundary}"


def create_pages_deployment(
    api_token: str,
    account_id: str,
    project_name: str,
    manifest: dict[str, str],
    branch: str = "main",
) -> dict:
    """Publica o manifesto enviado no Cloudflare Pages sem depender de OAuth interativo."""
    body, content_type = _build_multipart_form(
        {
            "manifest": json.dumps(manifest, ensure_ascii=False),
            "branch": branch,
        },
        _worker_files(),
    )
    url = f"{CF_API_BASE}/accounts/{account_id}/pages/projects/{project_name}/deployments"
    req = urllib.request.Request(
        url,
        data=body,
        headers={
            "Authorization": f"Bearer {api_token}",
            "Content-Type": content_type,
            "User-Agent": _USER_AGENT,
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Erro no deploy Cloudflare Pages (HTTP {exc.code}): {detail}") from exc

    if not data.get("success") or not isinstance(data.get("result"), dict):
        raise RuntimeError(f"Resposta inválida ao criar deploy: {data}")
    return data["result"]


def deploy_from_env(
    project_name: str | None = None,
    branch: str = "main",
) -> dict:
    """Executa o fluxo completo de deploy usando CLOUDFLARE_API_TOKEN e CLOUDFLARE_ACCOUNT_ID do .env."""
    load_dotenv()
    api_token = os.getenv("CLOUDFLARE_API_TOKEN", "").strip()
    if not api_token:
        raise ValueError("CLOUDFLARE_API_TOKEN não configurado no .env.")

    account_id = os.getenv("CLOUDFLARE_ACCOUNT_ID", DEFAULT_ACCOUNT_ID).strip() or DEFAULT_ACCOUNT_ID
    proj = (
        project_name
        or os.getenv("CLOUDFLARE_PAGES_PROJECT", DEFAULT_PROJECT_NAME).strip()
        or DEFAULT_PROJECT_NAME
    )

    jwt = fetch_upload_token(api_token, account_id, proj)
    manifest = upload_site_assets(jwt)
    result = create_pages_deployment(api_token, account_id, proj, manifest, branch=branch)
    dep_id = result.get("id", "")
    dep_url = result.get("url", "")
    print(
        f"[CF] Deploy concluído! ID: {dep_id} | URL: {dep_url} | Produção: https://{proj}.pages.dev",
        flush=True,
    )
    return result


if __name__ == "__main__":
    if len(sys.argv) >= 2:
        upload_site_assets(sys.argv[1].strip())
    else:
        # CLOUDFLARE_PAGES_BRANCH diferente de "main" publica só uma prévia (previa.<projeto>.pages.dev).
        deploy_from_env(branch=os.getenv("CLOUDFLARE_PAGES_BRANCH", "").strip() or "main")
