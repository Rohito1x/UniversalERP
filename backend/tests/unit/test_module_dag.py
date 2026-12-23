"""Unit tests for module DAG cycle detection, transitive ordering, plan ranking & config guard."""

from __future__ import annotations

import uuid

import pytest

from app.core.exceptions import AppError
from app.modules.service import (
    collect_transitive_dependencies,
    detect_dependency_cycle,
    is_plan_sufficient,
    validate_safe_configuration,
)


def test_dag_cycle_detection_and_transitive_order() -> None:
    a, b, c, d = uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    acyclic = {a: [b], b: [c], c: [d], d: []}
    assert detect_dependency_cycle(acyclic) is None

    ordered = collect_transitive_dependencies(a, acyclic)
    # Post-order: deepest dependency comes first so activations proceed bottom-up!
    assert ordered == [d, c, b]

    cyclic = {a: [b], b: [c], c: [a]}
    cycle = detect_dependency_cycle(cyclic)
    assert cycle is not None
    assert len(cycle) >= 4
    assert cycle[0] == cycle[-1]

    with pytest.raises(ValueError, match="Circular dependency"):
        collect_transitive_dependencies(a, cyclic)


def test_plan_tier_entitlement_ranking() -> None:
    assert is_plan_sufficient("free", "free") is True
    assert is_plan_sufficient("free", "starter") is False
    assert is_plan_sufficient("starter", "free") is True
    assert is_plan_sufficient("starter", "professional") is False
    assert is_plan_sufficient("professional", "starter") is True
    assert is_plan_sufficient("enterprise", "professional") is True
    assert is_plan_sufficient("custom", "enterprise") is True
    assert is_plan_sufficient("free", "unknown_tier") is False


def test_safe_module_configuration_rejects_dangerous_keys_and_deep_nesting() -> None:
    assert validate_safe_configuration({"receipt_width_mm": 80, "auto_print": True}) == {
        "receipt_width_mm": 80,
        "auto_print": True,
    }
    with pytest.raises(AppError):
        validate_safe_configuration({"__proto__": {"polluted": True}})
    with pytest.raises(AppError):
        validate_safe_configuration({"nested": {"a": {"b": {"c": {"d": 1}}}}})
    with pytest.raises(AppError):
        validate_safe_configuration({"blob": "x" * 20_000})
