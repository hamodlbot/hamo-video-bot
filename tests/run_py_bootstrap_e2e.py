"""Test the laptop starter (run.py) against the fake Telegram API.

This is the privacy test: an unpaired bot must answer nobody, not even with a
refusal, and the pairing code must bind the bot to the first id that sends it.

    python tests/run_py_bootstrap_e2e.py
"""

import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

import mock_telegram_e2e as mock  # noqa: E402

FAKE_TOKEN = "123456:" + "A" * 35
PAIRING_CODE = "TEST23"


def main():
    state = mock.State()
    httpd, port = mock.start_mock(state)
    config_path = os.path.join(ROOT, "config.env")
    with open(config_path, "w", encoding="utf-8") as handle:
        handle.write(f"BOT_TOKEN={FAKE_TOKEN}\nPAIRING_CODE={PAIRING_CODE}\n")

    env = dict(os.environ)
    env.update({
        "TELEGRAM_API_BASE": f"http://127.0.0.1:{port}",
        "PYTHONUNBUFFERED": "1",
        "PYTHONPATH": ROOT,
    })
    for key in ("BOT_TOKEN", "ALLOWED_USER_IDS", "DATA_DIR", "PAIRING_MODE", "PAIRING_CODE"):
        env.pop(key, None)

    proc = subprocess.Popen(
        [sys.executable, os.path.join(ROOT, "run.py")],
        cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
    )
    try:
        state.me_called.wait(60)
        assert state.me_called.is_set(), "run.py never reached Telegram"
        time.sleep(3)

        # 1) a stranger writing to an unpaired bot gets nothing at all
        state.push(mock.message(56, 56, "https://youtu.be/dQw4w9WgXcQ"))
        state.push(mock.message(56, 56, "/start"))
        time.sleep(4)
        with state.lock:
            answered = list(state.texts)
        assert not answered, f"unpaired bot replied to a stranger: {answered[:2]}"
        print("PASS  unpaired bot answered a stranger with silence")

        # 2) the pairing code claims it
        state.push(mock.message(55, 55, PAIRING_CODE))
        state.wait_for(lambda s: any("البوت بقى بتاعك" in t for _, t in s.texts), 60, "claim")
        print("PASS  pairing code bound the bot to the first id that sent it")

        # 3) the owner works
        state.push(mock.message(55, 55, "/id"))
        state.wait_for(lambda s: any("55" in t for _, t in s.texts), 30, "/id")
        print("PASS  owner gets normal replies")

        # 4) everybody else is refused, and told nothing about pairing
        before = len(state.texts)
        state.push(mock.message(56, 56, PAIRING_CODE))
        state.wait_for(lambda s: len(s.texts) > before, 30, "refusal")
        with state.lock:
            reply = state.texts[-1][1]
        assert "56" in reply and "مش مسموح" in reply, reply
        assert PAIRING_CODE not in reply
        print("PASS  a stranger is refused, even with the old code")
    finally:
        proc.terminate()
        try:
            out, _ = proc.communicate(timeout=15)
        except subprocess.TimeoutExpired:
            proc.kill()
            out = ""
        httpd.shutdown()
        os.remove(config_path)
        print("---- starter output ----")
        print("\n".join((out or "").splitlines()[:26]))
        assert "PAIRING CODE:   " + PAIRING_CODE in (out or ""), "starter did not print the pairing code"
        assert "Traceback" not in (out or ""), "starter logged a traceback"
    print("\nSTARTER + PRIVACY TEST PASSED")


if __name__ == "__main__":
    main()
