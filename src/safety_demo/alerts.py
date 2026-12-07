"""Optional asynchronous Telegram bot alerts with annotated snapshots."""

from __future__ import annotations

import threading
from pathlib import Path

import requests


class TelegramAlerter:
    """Sends non-blocking Telegram photo alerts using .env credentials."""

    def __init__(self, bot_token: str, chat_id: str, enabled: bool = False) -> None:
        self.bot_token = bot_token.strip()
        self.chat_id = chat_id.strip()
        self.enabled = enabled and bool(self.bot_token and self.chat_id)
        self.last_error: str | None = None

    @property
    def is_configured(self) -> bool:
        return bool(self.bot_token and self.chat_id)

    def send_alert_async(self, snapshot_path: Path, caption: str) -> None:
        if not self.enabled or not self.is_configured:
            return
        t = threading.Thread(
            target=self._send_sync,
            args=(snapshot_path, caption),
            daemon=True,
        )
        t.start()

    def _send_sync(self, snapshot_path: Path, caption: str) -> None:
        url = f"https://api.telegram.org/bot{self.bot_token}/sendPhoto"
        try:
            with open(snapshot_path, "rb") as f:
                resp = requests.post(
                    url,
                    data={"chat_id": self.chat_id, "caption": caption},
                    files={"photo": f},
                    timeout=10,
                )
            if not resp.ok:
                self.last_error = f"Telegram API {resp.status_code}: {resp.text[:120]}"
            else:
                self.last_error = None
        except Exception as exc:
            self.last_error = f"Telegram send failed: {exc}"
