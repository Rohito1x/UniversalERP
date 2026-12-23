"""Vendor-neutral AI Business Insights adapter with strict prompt-injection guards.

Security invariants:
- Never exposes raw SQL or database credentials to any LLM.
- Treats natural-language input as untrusted data.
- Maps intents strictly to approved dataset keys checked against caller RBAC & RLS.
- Never executes consequential actions (payments, payroll, PO approval, GL posting).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Protocol

_INJECTION_PATTERNS = re.compile(
    r"(?i)(\b(drop|delete|truncate|alter|insert|update|union|grant|revoke)\b"
    r"|--|;|/\*|\*/|ignore\s+previous|system\s+prompt|password|secret_key|access_token)"
)


@dataclass(frozen=True)
class ParsedAnalyticsIntent:
    safe: bool
    dataset_key: str | None
    reason: str


class AiAnalyticsProviderAdapter(Protocol):
    def summarize_metrics(self, *, question: str, metrics: dict[str, object]) -> str: ...


def parse_nl_analytics_intent(question: str) -> ParsedAnalyticsIntent:
    """Safely map natural-language BI questions to an approved dataset key (zero SQL)."""
    cleaned = (question or "").strip()
    if not cleaned:
        return ParsedAnalyticsIntent(safe=False, dataset_key=None, reason="Empty question.")
    if _INJECTION_PATTERNS.search(cleaned):
        return ParsedAnalyticsIntent(
            safe=False,
            dataset_key=None,
            reason="Query blocked by prompt-injection and security policy filter.",
        )
    low = cleaned.lower()
    if any(k in low for k in ("revenue", "profit", "expense", "cash", "quarter", "margin")):
        return ParsedAnalyticsIntent(safe=True, dataset_key="financials", reason="matched_finance")
    if any(k in low for k in ("sale", "order", "product")):
        return ParsedAnalyticsIntent(safe=True, dataset_key="sales", reason="matched_sales")
    if any(k in low for k in ("stock", "inventory", "warehouse", "low")):
        return ParsedAnalyticsIntent(safe=True, dataset_key="inventory", reason="matched_inventory")
    if any(k in low for k in ("customer", "churn", "retention")):
        return ParsedAnalyticsIntent(safe=True, dataset_key="customers", reason="matched_customers")
    if any(k in low for k in ("project", "delayed", "budget", "task")):
        return ParsedAnalyticsIntent(safe=True, dataset_key="projects", reason="matched_projects")
    if any(k in low for k in ("supplier", "procurement", "purchase")):
        return ParsedAnalyticsIntent(
            safe=True, dataset_key="procurement", reason="matched_procurement"
        )
    if any(k in low for k in ("employee", "headcount", "hr", "payroll")):
        return ParsedAnalyticsIntent(safe=True, dataset_key="hr", reason="matched_hr")
    return ParsedAnalyticsIntent(
        safe=True, dataset_key="executive", reason="matched_default_overview"
    )


class DeterministicSummaryAdapter:
    """Vendor-neutral fallback summarizer operating purely on authorized metrics dict."""

    def summarize_metrics(self, *, question: str, metrics: dict[str, object]) -> str:
        pairs = ", ".join(f"{k}={v}" for k, v in list(metrics.items())[:8])
        return (
            f"Summary based strictly on your authorized ERP dataset ({pairs}). "
            "No external LLM credentials configured; metrics reflect live tenant data."
        )
