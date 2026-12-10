"""E-mails that could not be handed over yet. An order never fails because of its e-mail: the
e-mail waits here and a worker sends it again later."""

from __future__ import annotations

import threading
from dataclasses import dataclass

from checkout.neighbours import EmailClient, EmailUnavailableError


@dataclass(frozen=True)
class PendingEmail:
    order_id: str
    to: str
    subject: str
    text: str


class Outbox:
    def __init__(self) -> None:
        self._items: dict[str, PendingEmail] = {}
        self._lock = threading.Lock()

    def add(self, email: PendingEmail) -> None:
        with self._lock:
            self._items[email.order_id] = email

    def pending(self) -> list[PendingEmail]:
        with self._lock:
            return list(self._items.values())

    def flush(self, client: EmailClient) -> list[str]:
        """Tries every waiting e-mail once; returns the order ids whose e-mail went out."""
        sent = []
        for email in self.pending():
            try:
                client.send(to=email.to, subject=email.subject, text=email.text)
            except EmailUnavailableError:
                continue
            with self._lock:
                self._items.pop(email.order_id, None)
            sent.append(email.order_id)
        return sent
