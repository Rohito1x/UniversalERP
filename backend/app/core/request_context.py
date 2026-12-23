"""Per-request execution context stored safely in contextvars."""

from __future__ import annotations

from contextvars import ContextVar

request_id_var: ContextVar[str | None] = ContextVar("request_id", default=None)
tenant_id_var: ContextVar[str | None] = ContextVar("tenant_id", default=None)


def get_request_id() -> str | None:
    return request_id_var.get()


def set_request_id(request_id: str | None) -> None:
    request_id_var.set(request_id)


def get_bound_tenant_id() -> str | None:
    return tenant_id_var.get()


def set_bound_tenant_id(tenant_id: str | None) -> None:
    tenant_id_var.set(tenant_id)
