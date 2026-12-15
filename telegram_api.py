"""Thin Telegram Bot API client built on the standard library only.

No third-party dependency, so the container stays small and installs fast.
Multipart uploads are streamed from disk, so a 50 MB video never has to sit
in RAM (free hosts give us 512 MB).

TELEGRAM_API_BASE can point at a self-hosted Bot API server, which is the
only way to lift Telegram's 50 MB bot upload cap to 2 GB later.
"""

import http.client
import json
import logging
import os
import urllib.error
import urllib.parse
import urllib.request
import uuid

log = logging.getLogger(__name__)

CHUNK = 1024 * 1024


class TelegramError(Exception):
    def __init__(self, method, code, description):
        super().__init__(f"{method} failed ({code}): {description}")
        self.method = method
        self.code = code
        self.description = description or ""


class Telegram:
    def __init__(self, token: str, base: str = "https://api.telegram.org"):
        self.token = token
        self.base = base.rstrip("/")
        parts = urllib.parse.urlsplit(self.base)
        self.scheme = parts.scheme
        self.host = parts.hostname
        self.port = parts.port
        self.prefix = parts.path.rstrip("/")

    # -- helpers ---------------------------------------------------------
    def _path(self, method: str) -> str:
        return f"{self.prefix}/bot{self.token}/{method}"

    def _url(self, method: str) -> str:
        return f"{self.base}/bot{self.token}/{method}"

    def _connection(self, timeout: float):
        if self.scheme == "https":
            return http.client.HTTPSConnection(self.host, self.port or 443, timeout=timeout)
        return http.client.HTTPConnection(self.host, self.port or 80, timeout=timeout)

    # -- plain JSON calls ------------------------------------------------
    def call(self, method: str, params: dict | None = None, timeout: float = 60):
        # Telegram rejects explicit nulls (e.g. "reply_markup": null), so drop
        # every unset parameter instead of sending it.
        clean = {k: v for k, v in (params or {}).items() if v is not None}
        body = json.dumps(clean).encode("utf-8")
        req = urllib.request.Request(
            self._url(method), data=body, headers={"Content-Type": "application/json"}
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                payload = json.loads(resp.read().decode("utf-8") or "{}")
        except urllib.error.HTTPError as exc:
            raw = exc.read().decode("utf-8", "replace")
            try:
                payload = json.loads(raw)
            except ValueError:
                raise TelegramError(method, exc.code, raw[:300]) from None
        except urllib.error.URLError as exc:
            raise TelegramError(method, 0, f"network error: {exc.reason}") from None

        if not payload.get("ok"):
            raise TelegramError(
                method, payload.get("error_code"), payload.get("description", "")
            )
        return payload.get("result")

    # -- multipart upload ------------------------------------------------
    def upload(
        self,
        method: str,
        params: dict,
        field: str,
        file_path: str,
        filename: str,
        mime_type: str,
        timeout: float = 900,
    ):
        boundary = "----tgbot" + uuid.uuid4().hex
        parts = []
        for key, value in params.items():
            if value is None:
                continue
            parts.append(
                (
                    f"--{boundary}\r\n"
                    f'Content-Disposition: form-data; name="{key}"\r\n\r\n'
                    f"{value}\r\n"
                ).encode("utf-8")
            )
        safe_name = filename.replace('"', "").replace("\r", "").replace("\n", "")
        parts.append(
            (
                f"--{boundary}\r\n"
                f'Content-Disposition: form-data; name="{field}"; filename="{safe_name}"\r\n'
                f"Content-Type: {mime_type}\r\n\r\n"
            ).encode("utf-8")
        )
        head = b"".join(parts)
        tail = f"\r\n--{boundary}--\r\n".encode("utf-8")
        file_size = os.path.getsize(file_path)
        total = len(head) + file_size + len(tail)

        conn = self._connection(timeout)
        try:
            conn.putrequest("POST", self._path(method))
            conn.putheader("Content-Type", f"multipart/form-data; boundary={boundary}")
            conn.putheader("Content-Length", str(total))
            conn.endheaders()
            conn.send(head)
            sent = 0
            with open(file_path, "rb") as handle:
                while True:
                    chunk = handle.read(CHUNK)
                    if not chunk:
                        break
                    conn.send(chunk)
                    sent += len(chunk)
            conn.send(tail)
            response = conn.getresponse()
            raw = response.read().decode("utf-8", "replace")
        finally:
            conn.close()

        try:
            payload = json.loads(raw or "{}")
        except ValueError:
            raise TelegramError(method, 0, raw[:300]) from None
        if not payload.get("ok"):
            raise TelegramError(
                method, payload.get("error_code"), payload.get("description", "")
            )
        return payload.get("result")

    # -- convenience -----------------------------------------------------
    def get_me(self):
        return self.call("getMe", timeout=30)

    def send_message(self, chat_id, text, reply_to=None, reply_markup=None):
        return self.call(
            "sendMessage",
            {
                "chat_id": chat_id,
                "text": text,
                "reply_to_message_id": reply_to,
                "reply_markup": reply_markup,
                "disable_web_page_preview": True,
            },
        )

    def edit_message(self, chat_id, message_id, text, reply_markup=None):
        return self.call(
            "editMessageText",
            {
                "chat_id": chat_id,
                "message_id": message_id,
                "text": text,
                "reply_markup": reply_markup,
                "disable_web_page_preview": True,
            },
        )

    def answer_callback(self, callback_id, text=None, show_alert=False):
        return self.call(
            "answerCallbackQuery",
            {"callback_query_id": callback_id, "text": text, "show_alert": show_alert},
        )

    def download_file(self, file_id: str, dest_path: str, timeout: float = 120) -> str:
        """Fetch a file the user sent us (used for the cookies upload)."""
        info = self.call("getFile", {"file_id": file_id}, timeout=30)
        remote = info.get("file_path")
        if not remote:
            raise TelegramError("getFile", 0, "no file_path returned")
        url = f"{self.base}/file/bot{self.token}/{remote}"
        os.makedirs(os.path.dirname(dest_path) or ".", exist_ok=True)
        with urllib.request.urlopen(url, timeout=timeout) as resp, open(dest_path, "wb") as out:
            while True:
                chunk = resp.read(CHUNK)
                if not chunk:
                    break
                out.write(chunk)
        return dest_path

    def get_updates(self, offset=None, timeout=50, allowed_updates=None):
        return self.call(
            "getUpdates",
            {
                "offset": offset,
                "timeout": timeout,
                "allowed_updates": allowed_updates or ["message", "callback_query"],
            },
            timeout=timeout + 20,
        )
