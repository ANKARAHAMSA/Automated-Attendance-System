"""Telegram messages, sent in the background so a slow network never holds up the door."""

import logging
from concurrent.futures import ThreadPoolExecutor

import httpx

from attendance.config import Config

log = logging.getLogger(__name__)
# httpx logs full request addresses, and Telegram puts the bot token in the address.
logging.getLogger("httpx").setLevel(logging.WARNING)


class NotifyError(RuntimeError):
    pass


class Telegram:
    def __init__(self, config: Config, client: httpx.Client | None = None):
        self._config = config
        self._client = client or httpx.Client(timeout=15)
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="telegram")
        self.last_error: str | None = None

    @property
    def ready(self) -> bool:
        return self._config.telegram_ready

    def send(self, text: str, photo: bytes | None = None) -> None:
        """Sends now, or raises NotifyError with a message that never contains the token."""
        token = self._config.telegram_token.get_secret_value()
        chat = {"chat_id": self._config.telegram_chat_id}
        base = f"https://api.telegram.org/bot{token}"
        try:
            if photo:
                files = {"photo": ("photo.jpg", photo, "image/jpeg")}
                data = {**chat, "caption": text}
                response = self._client.post(f"{base}/sendPhoto", data=data, files=files)
            else:
                response = self._client.post(f"{base}/sendMessage", data={**chat, "text": text})
        except httpx.HTTPError as error:
            self.last_error = f"Could not reach Telegram ({type(error).__name__})."
            raise NotifyError(self.last_error) from None
        if response.status_code != 200:
            try:
                reason = response.json().get("description", "")
            except ValueError:
                reason = ""
            self.last_error = f"Telegram refused the message ({response.status_code} {reason})."
            raise NotifyError(self.last_error)
        self.last_error = None

    def queue(self, text: str, photo: bytes | None = None) -> None:
        if self.ready:
            self._pool.submit(self._send_quietly, text, photo)

    def _send_quietly(self, text: str, photo: bytes | None) -> None:
        try:
            self.send(text, photo)
        except NotifyError as error:
            log.warning("%s", error)

    def close(self) -> None:
        self._pool.shutdown(wait=False, cancel_futures=True)
        self._client.close()
