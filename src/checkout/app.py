"""The checkout API: take an order, charge it, confirm it by e-mail."""

from __future__ import annotations

import threading
import uuid
from collections.abc import Callable
from typing import Annotated, Literal

from fastapi import FastAPI, Path
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from checkout.neighbours import (
    CardDeclinedError,
    EmailClient,
    EmailUnavailableError,
    PaymentClient,
    PaymentUnavailableError,
)
from checkout.outbox import Outbox, PendingEmail


class OrderRequest(BaseModel):
    email: Annotated[str, Field(pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$", max_length=254)]
    amount_cents: Annotated[int, Field(gt=0, le=1_000_000)]
    currency: Annotated[str, Field(pattern=r"^[A-Z]{3}$")]
    card_token: Annotated[str, Field(min_length=1, max_length=100)]


class Order(BaseModel):
    order_id: str
    status: Literal["paid"]
    charge_id: str
    amount_cents: int
    currency: str
    confirmation: Literal["sent", "pending"]


def error(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"error": {"code": code, "message": message}})


def confirmation_email(order: Order, to: str) -> PendingEmail:
    amount = f"{order.amount_cents / 100:.2f} {order.currency}"
    return PendingEmail(
        order_id=order.order_id,
        to=to,
        subject=f"Order {order.order_id} confirmed",
        text=f"We received your payment of {amount}. Thank you for your order.",
    )


def create_app(
    payment: PaymentClient,
    email: EmailClient,
    *,
    outbox: Outbox | None = None,
    new_id: Callable[[], str] = lambda: uuid.uuid4().hex,
) -> FastAPI:
    app = FastAPI(title="checkout")
    app.state.outbox = outbox = outbox or Outbox()
    orders: dict[str, Order] = {}
    lock = threading.Lock()

    @app.post("/orders", status_code=201, response_model=Order)
    def place_order(request: OrderRequest) -> Order | JSONResponse:
        order_id = new_id()
        try:
            charge = payment.charge(
                idempotency_key=f"order-{order_id}",
                amount_cents=request.amount_cents,
                currency=request.currency,
                card_token=request.card_token,
            )
        except CardDeclinedError as declined:
            return error(402, "card_declined", f"The card was declined ({declined.reason}).")
        except PaymentUnavailableError:
            return error(503, "payment_unavailable", "Payment is not available; try again later.")

        order = Order(
            order_id=order_id,
            status="paid",
            charge_id=charge.id,
            amount_cents=charge.amount_cents,
            currency=charge.currency,
            confirmation="pending",
        )
        message = confirmation_email(order, request.email)
        try:
            email.send(to=message.to, subject=message.subject, text=message.text)
            order = order.model_copy(update={"confirmation": "sent"})
        except EmailUnavailableError:
            outbox.add(message)
        with lock:
            orders[order_id] = order
        return order

    @app.get("/orders/{order_id}", response_model=Order)
    def get_order(order_id: Annotated[str, Path(max_length=64)]) -> Order | JSONResponse:
        with lock:
            order = orders.get(order_id)
        if order is None:
            return error(404, "order_not_found", "No order with this id.")
        if any(p.order_id == order_id for p in outbox.pending()):
            return order.model_copy(update={"confirmation": "pending"})
        return order.model_copy(update={"confirmation": "sent"})

    return app
