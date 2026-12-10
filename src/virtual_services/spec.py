"""Keeps a virtual service honest: what it answers, and what it is sent, must fit the
neighbour's OpenAPI file. A stub that answers something the real service never would gives
green tests and a broken product.

OpenAPI 3.1 schemas are JSON Schema 2020-12, so ``jsonschema`` checks the bodies. Local
``$ref``s (``#/components/...``) resolve because the components travel with every schema.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import yaml
from jsonschema import Draft202012Validator

Json = dict[str, Any]

# Headers every HTTP answer may carry without the specification naming them.
ALWAYS_ALLOWED_HEADERS = frozenset({"content-type", "content-length", "date"})


class SpecViolationError(AssertionError):
    """A stub or a request does not fit the neighbour's specification."""


class Spec:
    def __init__(self, path: Path) -> None:
        self.name = path.stem
        self.document: Json = yaml.safe_load(path.read_text(encoding="utf-8"))

    def _operation(self, path: str, method: str) -> Json | None:
        operation = self.document["paths"].get(path, {}).get(method.lower())
        return operation if isinstance(operation, dict) else None

    def _schema_problems(self, schema: Json, value: Any, what: str) -> list[str]:
        root = {**schema, "components": self.document.get("components", {})}
        validator = Draft202012Validator(root)
        return [
            f"{what}: {error.message} at {'/'.join(map(str, error.absolute_path)) or 'top'}"
            for error in sorted(validator.iter_errors(value), key=lambda e: list(e.path))
        ]

    def response_problems(
        self, path: str, method: str, status: int, body: Any, headers: dict[str, str]
    ) -> list[str]:
        operation = self._operation(path, method)
        if operation is None:
            return [f"{method} {path} is not in {self.name}"]
        declared = operation["responses"].get(str(status))
        if declared is None:
            return [f"{method} {path} never answers {status} in {self.name}"]
        problems = [
            f"header {name} is not declared for {status}"
            for name in headers
            if name.lower() not in ALWAYS_ALLOWED_HEADERS
            and name.lower() not in {h.lower() for h in declared.get("headers", {})}
        ]
        content = declared.get("content", {}).get("application/json")
        if body is not None and content is None:
            problems.append(f"{status} has no body in {self.name}")
        elif content is not None:
            problems += self._schema_problems(content["schema"], body, f"{status} body")
        return problems

    def request_problems(
        self, path: str, method: str, body: Any, headers: dict[str, str]
    ) -> list[str]:
        operation = self._operation(path, method)
        if operation is None:
            return [f"{method} {path} is not in {self.name}"]
        sent = {name.lower() for name in headers}
        problems = [
            f"required header {p['name']} is missing"
            for p in operation.get("parameters", [])
            if p["in"] == "header" and p.get("required") and p["name"].lower() not in sent
        ]
        content = operation.get("requestBody", {}).get("content", {}).get("application/json")
        if content is not None:
            problems += self._schema_problems(content["schema"], body, "request body")
        return problems


def body_of(text: str | None) -> Any:
    """A recorded body as JSON, or the raw text when it is not JSON."""
    if not text:
        return None
    try:
        return json.loads(text)
    except ValueError:
        return text
