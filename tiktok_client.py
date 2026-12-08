"""Cliente da TikTok Content Posting API: envia vídeos como RASCUNHO para a caixa de entrada do app.

Fluxo (documentação oficial, developers.tiktok.com):
1. OAuth para desktop com PKCE (code_challenge = SHA-256 em hexadecimal), retorno em
   http://localhost:<porta>/callback/ (registrar esse endereço no app do TikTok for Developers).
2. POST /v2/post/publish/inbox/video/init/ (scope video.upload) -> publish_id + upload_url.
3. PUT do arquivo no upload_url (um pedaço se < 64 MB; senão, pedaços de 10 MB).
4. O vídeo chega como notificação no app; você abre, ajusta (som, legenda, rótulo de IA) e publica.

Limites: 6 inícios de envio por minuto e no máximo 5 rascunhos pendentes a cada 24h.
A legenda NÃO vai pela API neste modo: ela é colada no app.
"""

from __future__ import annotations

import hashlib
import http.server
import json
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from pathlib import Path
from typing import Callable

AUTH_URL = "https://www.tiktok.com/v2/auth/authorize/"
TOKEN_URL = "https://open.tiktokapis.com/v2/oauth/token/"
API_BASE = "https://open.tiktokapis.com"
INBOX_INIT_PATH = "/v2/post/publish/inbox/video/init/"
STATUS_PATH = "/v2/post/publish/status/fetch/"
DEFAULT_SCOPES = ["user.info.basic", "video.upload"]

MB = 1024 * 1024
MAX_SINGLE_UPLOAD = 64 * MB  # acima disso, a documentação exige vários pedaços
DEFAULT_CHUNK = 10 * MB       # pedaços entre 5 e 64 MB
REFRESH_MARGIN_SEC = 300      # renova o token 5 min antes de vencer

HttpFn = Callable[..., tuple[int, dict, bytes]]


class TikTokError(RuntimeError):
    def __init__(self, code: str, message: str = "", status: int = 0) -> None:
        super().__init__(f"TikTok API: {code} ({status}) {message}".strip())
        self.code = code
        self.status = status


def pkce_pair() -> tuple[str, str]:
    """code_verifier aleatório (64 caracteres) e code_challenge = SHA-256 em hexadecimal."""
    alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~"
    verifier = "".join(secrets.choice(alphabet) for _ in range(64))
    return verifier, hashlib.sha256(verifier.encode("ascii")).hexdigest()


def build_authorize_url(
    client_key: str, redirect_uri: str, state: str, code_challenge: str, scopes: list[str]
) -> str:
    params = {
        "client_key": client_key,
        "response_type": "code",
        "scope": ",".join(scopes),
        "redirect_uri": redirect_uri,
        "state": state,
        "code_challenge": code_challenge,
        "code_challenge_method": "S256",
    }
    return AUTH_URL + "?" + urllib.parse.urlencode(params)


def chunk_plan(video_size: int, preferred_chunk: int = DEFAULT_CHUNK) -> tuple[int, list[tuple[int, int]]]:
    """Devolve (chunk_size, [(primeiro_byte, ultimo_byte), ...]) seguindo as regras da API.

    - Até 64 MB: envio único (chunk_size = tamanho do arquivo).
    - Acima: pedaços de preferred_chunk; total = tamanho // chunk; o resto entra no último pedaço.
    """
    if video_size <= 0:
        raise ValueError("Arquivo vazio.")
    if video_size <= MAX_SINGLE_UPLOAD:
        return video_size, [(0, video_size - 1)]
    total = video_size // preferred_chunk
    ranges = [(i * preferred_chunk, (i + 1) * preferred_chunk - 1) for i in range(total)]
    ranges[-1] = (ranges[-1][0], video_size - 1)
    return preferred_chunk, ranges


def _urllib_http(method: str, url: str, headers: dict | None = None, data: bytes | None = None):
    req = urllib.request.Request(url, data=data, method=method, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            return resp.status, dict(resp.headers), resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, dict(exc.headers or {}), exc.read()


class TikTokUploader:
    def __init__(
        self,
        base_dir: Path,
        client_key: str,
        client_secret: str,
        redirect_port: int = 3455,
        http: HttpFn | None = None,
    ) -> None:
        self.base_dir = Path(base_dir)
        self.client_key = client_key
        self.client_secret = client_secret
        self.redirect_uri = f"http://localhost:{redirect_port}/callback/"
        self.redirect_port = redirect_port
        self.token_path = self.base_dir / "tiktok_token.json"
        self._http = http or _urllib_http

    # ---------- estado ----------
    def is_configured(self) -> bool:
        return bool(self.client_key and self.client_secret)

    def has_token(self) -> bool:
        return self.token_path.exists()

    def _load_token(self) -> dict:
        if not self.token_path.exists():
            raise TikTokError("no_token", "Rode primeiro: python main.py --auth-tiktok")
        return json.loads(self.token_path.read_text(encoding="utf-8"))

    def _save_token(self, payload: dict) -> dict:
        now = time.time()
        token = {
            "access_token": payload["access_token"],
            "refresh_token": payload["refresh_token"],
            "open_id": payload.get("open_id", ""),
            "scope": payload.get("scope", ""),
            "expires_at": now + int(payload.get("expires_in", 7200)),
            "refresh_expires_at": now + int(payload.get("refresh_expires_in", 15552000)),
        }
        self.token_path.write_text(json.dumps(token, indent=2), encoding="utf-8")
        return token

    def _token_request(self, form: dict) -> dict:
        body = urllib.parse.urlencode(
            {"client_key": self.client_key, "client_secret": self.client_secret, **form}
        ).encode()
        status, _, raw = self._http(
            "POST", TOKEN_URL,
            headers={"Content-Type": "application/x-www-form-urlencoded", "Cache-Control": "no-cache"},
            data=body,
        )
        payload = json.loads(raw.decode("utf-8") or "{}")
        if status != 200 or "access_token" not in payload:
            raise TikTokError(payload.get("error", "token_error"), payload.get("error_description", ""), status)
        return self._save_token(payload)

    def _access_token(self) -> str:
        token = self._load_token()
        if time.time() < token["expires_at"] - REFRESH_MARGIN_SEC:
            return token["access_token"]
        if time.time() >= token.get("refresh_expires_at", 0):
            raise TikTokError("refresh_expired", "Autorize de novo: python main.py --auth-tiktok")
        # O refresh token é rotacionado: o novo é salvo e o antigo deixa de valer
        return self._token_request(
            {"grant_type": "refresh_token", "refresh_token": token["refresh_token"]}
        )["access_token"]

    def _api_post(self, path: str, body: dict) -> dict:
        status, _, raw = self._http(
            "POST", API_BASE + path,
            headers={
                "Authorization": f"Bearer {self._access_token()}",
                "Content-Type": "application/json; charset=UTF-8",
            },
            data=json.dumps(body).encode("utf-8"),
        )
        payload = json.loads(raw.decode("utf-8") or "{}")
        err = payload.get("error") or {}
        if status != 200 or err.get("code", "ok") != "ok":
            raise TikTokError(err.get("code", f"http_{status}"), err.get("message", ""), status)
        return payload.get("data") or {}

    # ---------- OAuth ----------
    def authenticate(self, open_browser: bool = True, timeout_sec: int = 300) -> Path:
        """Abre o navegador para você autorizar o app e salva o token em tiktok_token.json."""
        if not self.is_configured():
            raise TikTokError("not_configured", "Preencha TIKTOK_CLIENT_KEY e TIKTOK_CLIENT_SECRET no .env.")
        verifier, challenge = pkce_pair()
        state = secrets.token_urlsafe(24)
        url = build_authorize_url(self.client_key, self.redirect_uri, state, challenge, DEFAULT_SCOPES)
        result: dict[str, str] = {}

        class _Handler(http.server.BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802
                parsed = urllib.parse.urlparse(self.path)
                if parsed.path.rstrip("/") != "/callback":
                    self.send_response(404)
                    self.end_headers()
                    return
                for k, v in urllib.parse.parse_qs(parsed.query).items():
                    result[k] = v[0]
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                msg = "Autorização recebida. Pode fechar esta aba." if "code" in result else "Autorização falhou."
                self.wfile.write(f"<h2>{msg}</h2>".encode("utf-8"))

            def log_message(self, *args) -> None:  # silencia o log do servidor
                pass

        server = http.server.HTTPServer(("localhost", self.redirect_port), _Handler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            print(f"Abra esta página para autorizar o TikTok (se não abrir sozinha):\n{url}", flush=True)
            if open_browser:
                webbrowser.open(url)
            deadline = time.time() + timeout_sec
            while not result and time.time() < deadline:
                time.sleep(0.3)
        finally:
            server.shutdown()

        if not result:
            raise TikTokError("timeout", "Nenhuma resposta da autorização a tempo.")
        if result.get("state") != state:
            raise TikTokError("state_mismatch", "Resposta de autorização inválida (state diferente).")
        if "code" not in result:
            raise TikTokError(result.get("error", "denied"), result.get("error_description", ""))
        self._token_request({
            "code": result["code"],
            "grant_type": "authorization_code",
            "redirect_uri": self.redirect_uri,
            "code_verifier": verifier,
        })
        return self.token_path

    # ---------- envio ----------
    def upload_draft(self, video_path: Path) -> str:
        """Envia o vídeo para a caixa de entrada do TikTok. Retorna o publish_id."""
        video_path = Path(video_path)
        if not video_path.exists():
            raise FileNotFoundError(f"Vídeo não encontrado: {video_path}")
        size = video_path.stat().st_size
        chunk_size, ranges = chunk_plan(size)
        data = self._api_post(INBOX_INIT_PATH, {
            "source_info": {
                "source": "FILE_UPLOAD",
                "video_size": size,
                "chunk_size": chunk_size,
                "total_chunk_count": len(ranges),
            }
        })
        publish_id, upload_url = data.get("publish_id", ""), data.get("upload_url", "")
        if not publish_id or not upload_url:
            raise TikTokError("bad_init_response", json.dumps(data)[:200])

        with video_path.open("rb") as fh:
            for i, (first, last) in enumerate(ranges):
                fh.seek(first)
                chunk = fh.read(last - first + 1)
                status, _, raw = self._http(
                    "PUT", upload_url,
                    headers={
                        "Content-Type": "video/mp4",
                        "Content-Length": str(len(chunk)),
                        "Content-Range": f"bytes {first}-{last}/{size}",
                    },
                    data=chunk,
                )
                expected = 201 if i == len(ranges) - 1 else 206
                if status not in (expected, 200, 201):
                    raise TikTokError(f"upload_http_{status}", raw[:200].decode("utf-8", "replace"), status)
        return publish_id

    def fetch_status(self, publish_id: str) -> dict:
        """Status: PROCESSING_UPLOAD, SEND_TO_USER_INBOX, PUBLISH_COMPLETE ou FAILED (+ fail_reason)."""
        return self._api_post(STATUS_PATH, {"publish_id": publish_id})
