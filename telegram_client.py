"""Cliente leve para a API oficial de Bots do Telegram (apenas biblioteca padrão Python)."""

from __future__ import annotations

import json
import mimetypes
import urllib.error
import urllib.request
import uuid
from pathlib import Path
from typing import Any


class TelegramClient:
    def __init__(self, bot_token: str) -> None:
        self.bot_token = bot_token
        self.base_url = f"https://api.telegram.org/bot{bot_token}"

    def _request(self, method: str, payload: dict[str, Any], timeout: int = 15) -> dict[str, Any]:
        if not self.bot_token:
            raise ValueError("TELEGRAM_BOT_TOKEN não configurado no arquivo .env.")

        url = f"{self.base_url}/{method}"
        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            url,
            data=data,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))

    @staticmethod
    def _build_keyboard(
        button_text: str | None,
        button_url: str | None,
        extra_buttons: list[tuple[str, str]] | None = None,
        second_row_buttons: list[tuple[str, str]] | None = None,
    ) -> dict[str, Any] | None:
        rows: list[list[dict[str, str]]] = []
        row1: list[dict[str, str]] = []
        if button_text and button_url:
            row1.append({"text": button_text, "url": button_url})
        for text, url in extra_buttons or []:
            if text and url:
                row1.append({"text": text, "url": url})
        if row1:
            rows.append(row1)

        row2: list[dict[str, str]] = []
        for text, url in second_row_buttons or []:
            if text and url:
                row2.append({"text": text, "url": url})
        if row2:
            rows.append(row2)

        return {"inline_keyboard": rows} if rows else None

    def send_message(
        self,
        chat_id: str | int,
        text: str,
        button_text: str | None = None,
        button_url: str | None = None,
        extra_buttons: list[tuple[str, str]] | None = None,
        second_row_buttons: list[tuple[str, str]] | None = None,
        parse_mode: str | None = "HTML",
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "chat_id": chat_id,
            "text": text,
            "disable_web_page_preview": False,
        }
        if parse_mode:
            payload["parse_mode"] = parse_mode
        keyboard = self._build_keyboard(button_text, button_url, extra_buttons, second_row_buttons)
        if keyboard:
            payload["reply_markup"] = keyboard
        return self._request("sendMessage", payload)

    @staticmethod
    def _resolve_local_photo(photo_url: str) -> Path | None:
        if not photo_url or photo_url.startswith("http"):
            return None
        raw = photo_url.strip()
        repo_root = Path(__file__).resolve().parent
        candidates = [Path(raw), repo_root / raw.lstrip("/\\")]
        if raw.startswith("/img/produtos/") or raw.startswith("img/produtos/"):
            candidates.append(repo_root / "assets" / "produtos" / Path(raw).name)
        for cand in candidates:
            if cand.is_file():
                return cand
        return None

    def _send_photo_file(
        self,
        chat_id: str | int,
        photo_path: Path,
        caption: str,
        button_text: str | None = None,
        button_url: str | None = None,
        extra_buttons: list[tuple[str, str]] | None = None,
        second_row_buttons: list[tuple[str, str]] | None = None,
        timeout: int = 30,
    ) -> dict[str, Any]:
        if not self.bot_token:
            raise ValueError("TELEGRAM_BOT_TOKEN não configurado no arquivo .env.")
        boundary = f"----AgenteOfertas{uuid.uuid4().hex}"
        fields: dict[str, str] = {
            "chat_id": str(chat_id),
            "caption": caption,
            "parse_mode": "HTML",
        }
        keyboard = self._build_keyboard(button_text, button_url, extra_buttons, second_row_buttons)
        if keyboard:
            fields["reply_markup"] = json.dumps(keyboard)

        parts: list[bytes] = []
        for k, v in fields.items():
            parts.append(
                f"--{boundary}\r\n"
                f'Content-Disposition: form-data; name="{k}"\r\n\r\n'
                f"{v}\r\n".encode("utf-8")
            )

        mime = mimetypes.guess_type(photo_path.name)[0] or "image/jpeg"
        file_bytes = photo_path.read_bytes()
        parts.append(
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="photo"; filename="{photo_path.name}"\r\n'
            f"Content-Type: {mime}\r\n\r\n".encode("utf-8")
            + file_bytes
            + b"\r\n"
        )
        parts.append(f"--{boundary}--\r\n".encode("utf-8"))
        body = b"".join(parts)

        req = urllib.request.Request(
            f"{self.base_url}/sendPhoto",
            data=body,
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def send_photo(
        self,
        chat_id: str | int,
        photo_url: str,
        caption: str,
        button_text: str | None = None,
        button_url: str | None = None,
        extra_buttons: list[tuple[str, str]] | None = None,
        second_row_buttons: list[tuple[str, str]] | None = None,
    ) -> dict[str, Any]:
        local_photo = self._resolve_local_photo(photo_url)
        if local_photo is not None:
            try:
                return self._send_photo_file(
                    chat_id,
                    local_photo,
                    caption,
                    button_text,
                    button_url,
                    extra_buttons,
                    second_row_buttons,
                )
            except (urllib.error.URLError, OSError):
                return self.send_message(
                    chat_id, caption, button_text, button_url, extra_buttons, second_row_buttons
                )

        payload: dict[str, Any] = {
            "chat_id": chat_id,
            "photo": photo_url,
            "caption": caption,
            "parse_mode": "HTML",
        }
        keyboard = self._build_keyboard(button_text, button_url, extra_buttons, second_row_buttons)
        if keyboard:
            payload["reply_markup"] = keyboard
        try:
            return self._request("sendPhoto", payload)
        except urllib.error.URLError:
            return self.send_message(
                chat_id, caption, button_text, button_url, extra_buttons, second_row_buttons
            )

    def send_video(
        self,
        chat_id: str | int,
        video_path: Path,
        caption: str,
        button_text: str | None = None,
        button_url: str | None = None,
        extra_buttons: list[tuple[str, str]] | None = None,
        second_row_buttons: list[tuple[str, str]] | None = None,
        timeout: int = 60,
    ) -> dict[str, Any]:
        """Envia um arquivo MP4 local para o Telegram com legenda HTML e botões inline."""
        if not self.bot_token:
            raise ValueError("TELEGRAM_BOT_TOKEN não configurado no arquivo .env.")
        boundary = f"----AgenteOfertas{uuid.uuid4().hex}"
        fields: dict[str, str] = {
            "chat_id": str(chat_id),
            "caption": caption,
            "parse_mode": "HTML",
            "supports_streaming": "true",
        }
        keyboard = self._build_keyboard(button_text, button_url, extra_buttons, second_row_buttons)
        if keyboard:
            fields["reply_markup"] = json.dumps(keyboard)

        parts: list[bytes] = []
        for k, v in fields.items():
            parts.append(
                f"--{boundary}\r\n"
                f'Content-Disposition: form-data; name="{k}"\r\n\r\n'
                f"{v}\r\n".encode("utf-8")
            )

        mime = mimetypes.guess_type(video_path.name)[0] or "video/mp4"
        file_bytes = video_path.read_bytes()
        parts.append(
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="video"; filename="{video_path.name}"\r\n'
            f"Content-Type: {mime}\r\n\r\n".encode("utf-8")
            + file_bytes
            + b"\r\n"
        )
        parts.append(f"--{boundary}--\r\n".encode("utf-8"))
        body = b"".join(parts)

        req = urllib.request.Request(
            f"{self.base_url}/sendVideo",
            data=body,
            headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))

    def get_updates(self, offset: int | None = None, timeout: int = 20) -> list[dict[str, Any]]:
        payload: dict[str, Any] = {"timeout": timeout}
        if offset is not None:
            payload["offset"] = offset
        try:
            data = self._request("getUpdates", payload, timeout=timeout + 5)
            return data.get("result", [])
        except (urllib.error.URLError, TimeoutError, OSError):
            return []

