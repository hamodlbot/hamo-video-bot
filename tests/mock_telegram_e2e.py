"""End-to-end test of the bot against a fake Telegram API.

It runs the real bot.py as a child process, points it at a local server that
speaks the Bot API, feeds it real updates, and checks what comes out the other
side - including the uploaded video file and its byte size.

    python tests/mock_telegram_e2e.py

Needs: yt-dlp + ffmpeg available (see requirements.txt / Dockerfile) and an
internet connection for the real link it downloads.
"""

import json
import os
import shutil
import socket
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)

FILE_BODY = (
    "# Netscape HTTP Cookie File\n"
    ".youtube.com\tTRUE\t/\tTRUE\t1900000000\tVISITOR_INFO1_LIVE\tabc123\n"
    ".youtube.com\tTRUE\t/\tTRUE\t1900000000\tPREF\tf6=40000000\n"
).encode()


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def parse_multipart(body: bytes, content_type: str):
    boundary = content_type.split("boundary=", 1)[1].encode()
    fields, files = {}, {}
    for chunk in body.split(b"--" + boundary):
        if not chunk.strip() or chunk.strip() == b"--":
            continue
        head, _, payload = chunk.partition(b"\r\n\r\n")
        payload = payload[:-2] if payload.endswith(b"\r\n") else payload
        text = head.decode("utf-8", "replace")
        name = None
        filename = None
        for line in text.split("\r\n"):
            if line.lower().startswith("content-disposition"):
                for piece in line.split(";"):
                    piece = piece.strip()
                    if piece.startswith("name="):
                        name = piece.split("=", 1)[1].strip('"')
                    elif piece.startswith("filename="):
                        filename = piece.split("=", 1)[1].strip('"')
        if name is None:
            continue
        if filename is not None:
            files[name] = {"filename": filename, "size": len(payload), "bytes": payload}
        else:
            fields[name] = payload.decode("utf-8", "replace")
    return fields, files


class State:
    def __init__(self):
        self.lock = threading.Lock()
        self.updates = []
        self.next_update_id = 1
        self.next_message_id = 100
        self.calls = []          # (method, fields, file info)
        self.texts = []          # (method, text)
        self.uploads = []        # dict(method, filename, size)
        self.me_called = threading.Event()

    def push(self, payload: dict) -> int:
        with self.lock:
            update = {"update_id": self.next_update_id, **payload}
            self.next_update_id += 1
            self.updates.append(update)
            return update["update_id"]

    def record(self, method, fields, files):
        with self.lock:
            self.calls.append(method)
            if fields.get("text"):
                self.texts.append((method, fields["text"]))
            if fields.get("caption"):
                self.texts.append((method, fields["caption"]))
            for name, info in files.items():
                self.uploads.append(
                    {"method": method, "field": name, "filename": info["filename"], "size": info["size"]}
                )

    def wait_for(self, predicate, timeout=180.0, label=""):
        deadline = time.time() + timeout
        while time.time() < deadline:
            with self.lock:
                value = predicate(self)
            if value:
                return value
            time.sleep(0.3)
        raise AssertionError(f"timed out waiting for {label or 'condition'}")


def make_handler(state: State):
    class Handler(BaseHTTPRequestHandler):
        server_version = "MockTelegram"

        def log_message(self, *_args):
            return

        def _send(self, payload: dict, code: int = 200):
            body = json.dumps(payload).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            try:
                self.wfile.write(body)
            except BrokenPipeError:
                pass

        def do_GET(self):  # noqa: N802
            if self.path.startswith("/file/bot"):
                body = FILE_BODY
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                try:
                    self.wfile.write(body)
                except BrokenPipeError:
                    pass
                return
            self.send_response(404)
            self.end_headers()

        def do_POST(self):  # noqa: N802
            method = self.path.rsplit("/", 1)[-1]
            length = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(length)
            ctype = self.headers.get("Content-Type") or ""
            if ctype.startswith("multipart/form-data"):
                fields, files = parse_multipart(body, ctype)
            else:
                fields, files = json.loads(body or b"{}"), {}

            if method == "getMe":
                state.me_called.set()
                return self._send({"ok": True, "result": {
                    "id": 999, "is_bot": True, "first_name": "Hamo Downloader",
                    "username": "hamo_downloader_bot"}})

            if method == "getUpdates":
                offset = fields.get("offset")
                with state.lock:
                    pending = [
                        u for u in state.updates
                        if offset is None or u["update_id"] >= int(offset)
                    ]
                if not pending:
                    time.sleep(0.2)
                return self._send({"ok": True, "result": pending})

            if method == "getFile":
                return self._send({"ok": True, "result": {
                    "file_id": fields.get("file_id"), "file_path": "documents/file.txt",
                    "file_size": len(FILE_BODY)}})

            state.record(method, fields, files)

            if method in ("sendMessage", "editMessageText"):
                with state.lock:
                    message_id = state.next_message_id
                    if method == "sendMessage":
                        state.next_message_id += 1
                return self._send({"ok": True, "result": {
                    "message_id": message_id, "chat": {"id": fields.get("chat_id")},
                    "text": fields.get("text", "")}})

            if method in ("sendVideo", "sendDocument", "sendAudio"):
                with state.lock:
                    message_id = state.next_message_id
                    state.next_message_id += 1
                return self._send({"ok": True, "result": {
                    "message_id": message_id, "chat": {"id": fields.get("chat_id")}}})

            if method == "answerCallbackQuery":
                return self._send({"ok": True, "result": True})
            if method == "deleteMessage":
                return self._send({"ok": True, "result": True})
            return self._send({"ok": True, "result": True})

    return Handler


def start_mock(state: State):
    port = free_port()
    httpd = ThreadingHTTPServer(("127.0.0.1", port), make_handler(state))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd, port


def start_bot(api_port: int, data_dir: str, extra_env: dict):
    shutil.rmtree(data_dir, ignore_errors=True)
    os.makedirs(data_dir, exist_ok=True)
    env = dict(os.environ)
    env.update({
        "BOT_TOKEN": "123456:TESTTOKEN",
        "TELEGRAM_API_BASE": f"http://127.0.0.1:{api_port}",
        "ALLOWED_USER_IDS": "42",
        "DATA_DIR": data_dir,
        "PORT": str(free_port()),
        "LOG_LEVEL": "INFO",
        "PYTHONUNBUFFERED": "1",
        "PYTHONPATH": ROOT,
    })
    env.update(extra_env)
    proc = subprocess.Popen(
        [sys.executable, os.path.join(ROOT, "bot.py")],
        cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
    )
    return proc


def message(uid: int, chat_id: int, text: str | None = None, document: dict | None = None):
    msg = {
        "message_id": uid * 1000,
        "from": {"id": uid, "is_bot": False, "first_name": "Hamo", "username": "hamo"},
        "chat": {"id": chat_id, "type": "private"},
        "date": int(time.time()),
    }
    if text is not None:
        msg["text"] = text
    if document is not None:
        msg["document"] = document
    return {"message": msg}


REAL_LINK = "https://x.com/SpaceX/status/1732824684683784516"


def scenario_happy_path():
    print("\n=== scenario 1: normal limits ===")
    state = State()
    httpd, api_port = start_mock(state)
    proc = start_bot(api_port, "/tmp/e2e/data1", {})
    try:
        state.me_called.wait(30)
        assert state.me_called.is_set(), "bot never called getMe"

        # a stranger is refused and told their own id
        state.push(message(43, 43, "https://youtu.be/dQw4w9WgXcQ"))
        state.wait_for(lambda s: any("43" in t for _, t in s.texts), 30, "not-allowed reply")
        print("PASS  stranger refused, id shown")

        # /id works for the owner
        state.push(message(42, 42, "/id"))
        state.wait_for(lambda s: any("42" in t for _, t in s.texts), 30, "/id reply")
        print("PASS  /id answered")

        # a real link: download and upload
        state.push(message(42, 42, f"شوف الفيديو ده {REAL_LINK}"))
        upload = state.wait_for(
            lambda s: next((u for u in s.uploads if u["method"] == "sendVideo"), None),
            300, "sendVideo",
        )
        assert upload["size"] > 100_000, f"uploaded file too small: {upload['size']}"
        assert upload["filename"].endswith(".mp4"), upload["filename"]
        edits = [t for m, t in state.texts if m == "editMessageText"]
        assert any("%" in t for t in edits), f"no progress updates seen: {edits[:3]}"
        print(f"PASS  sendVideo {upload['filename']} ({upload['size'] / 1048576:.1f} MB)")
        print(f"PASS  progress updates: {len(edits)}")

        # a document is answered plainly, with no cookie talk anywhere
        state.push(message(42, 42, document={
            "file_id": "doc-1", "file_name": "notes.txt",
            "mime_type": "text/plain", "file_size": 120}))
        state.wait_for(lambda s: any("لينك" in t for _, t in s.texts), 30, "document reply")
        state.push(message(42, 42, "/help"))
        state.wait_for(lambda s: any("الأوامر" in t for _, t in s.texts), 30, "/help")
        with state.lock:
            all_text = " ".join(t for _, t in state.texts)
        assert "كوكيز" not in all_text and "cookie" not in all_text.lower(), "cookie talk leaked into the UI"
        print("PASS  no cookie instructions anywhere in the interface")

        # /stats shows the counter
        state.push(message(42, 42, "/stats"))
        state.wait_for(lambda s: any("الفيديوهات: 1" in t for _, t in s.texts), 30, "/stats")
        print("PASS  usage counter increments")
    finally:
        proc.terminate()
        try:
            out, _ = proc.communicate(timeout=10)
        except subprocess.TimeoutExpired:
            proc.kill()
            out = ""
        httpd.shutdown()
        if out and "Traceback" in out:
            print("---- bot log ----")
            print(out[-3000:])
            raise AssertionError("bot logged a traceback")


if __name__ == "__main__":
    scenario_happy_path()
    print("\nE2E PASSED (real link, real download, real upload path)")
