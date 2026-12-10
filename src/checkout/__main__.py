"""Runs checkout against the neighbours named by PAYMENT_URL and EMAIL_URL."""

import os

import uvicorn

from checkout.app import create_app
from checkout.neighbours import EmailClient, PaymentClient

app = create_app(
    PaymentClient(os.environ.get("PAYMENT_URL", "http://localhost:8081")),
    EmailClient(os.environ.get("EMAIL_URL", "http://localhost:8082")),
)

if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=int(os.environ.get("PORT", "8000")))
