"""Universal module registry, DAG dependency resolver, and tenant activation engine."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit.service import record_tenant_event
from app.business.models import Industry
from app.core.exceptions import AppError
from app.core.logging import get_logger
from app.database.redis import build_system_key, build_tenant_key, get_redis_client
from app.modules.models import (
    PLAN_RANK,
    IndustryModuleDefault,
    ModuleActivationHistory,
    ModuleDependency,
    ModuleRegistry,
    TenantIndustry,
    TenantModule,
)
from app.modules.schemas import (
    ActiveModulesResponse,
    IndustryRegistryOut,
    IndustryWithModulesOut,
    ModuleActionResponse,
    ModuleCatalogItem,
    ModuleConfigurationResponse,
    ModuleDependencyOut,
    NavigationItemOut,
)
from app.tenants.models import Tenant
from app.tenants.service import resolve_authorized_tenant

logger = get_logger("app.modules.service")

_CACHE_TTL_SECONDS = 300
_CATALOG_TTL_SECONDS = 120
_FORBIDDEN_CONFIG_KEYS = {"__proto__", "prototype", "constructor", "__class__", "__globals__"}
_MAX_CONFIG_BYTES = 16_384
_MAX_CONFIG_DEPTH = 4

ROLE_PERMISSIONS: dict[str, list[str]] = {
    "owner": [
        "workspace:manage",
        "branding:read",
        "branding:write",
        "modules:read",
        "modules:write",
        "members:read",
        "members:write",
        "settings:write",
    ],
    "admin": [
        "branding:read",
        "branding:write",
        "modules:read",
        "modules:write",
        "members:read",
        "members:write",
        "settings:write",
    ],
    "manager": ["branding:read", "modules:read", "members:read"],
    "member": ["branding:read", "modules:read"],
    "viewer": ["branding:read", "modules:read"],
}


def _utc_now() -> datetime:
    return datetime.now(tz=UTC)


def is_plan_sufficient(tenant_plan: str, required_plan: str) -> bool:
    return PLAN_RANK.get(tenant_plan, 0) >= PLAN_RANK.get(required_plan, 999)


def detect_dependency_cycle(edges: dict[uuid.UUID, list[uuid.UUID]]) -> list[uuid.UUID] | None:
    """Return a cycle path of module IDs if a cycle exists in ``edges`` (DFS 3-color)."""
    # 0 = unvisited, 1 = visiting, 2 = visited
    state: dict[uuid.UUID, int] = {}
    stack: list[uuid.UUID] = []

    def dfs(node: uuid.UUID) -> list[uuid.UUID] | None:
        state[node] = 1
        stack.append(node)
        for nxt in edges.get(node, []):
            nxt_state = state.get(nxt, 0)
            if nxt_state == 1:
                idx = stack.index(nxt)
                return [*stack[idx:], nxt]
            if nxt_state == 0:
                found = dfs(nxt)
                if found is not None:
                    return found
        stack.pop()
        state[node] = 2
        return None

    for start in edges:
        if state.get(start, 0) == 0:
            cycle = dfs(start)
            if cycle is not None:
                return cycle
    return None


def collect_transitive_dependencies(
    root_id: uuid.UUID,
    required_edges: dict[uuid.UUID, list[uuid.UUID]],
) -> list[uuid.UUID]:
    """Return required dependencies in post-order (dependencies before dependents)."""
    cycle = detect_dependency_cycle(required_edges)
    if cycle is not None:
        raise ValueError("Circular dependency detected in module registry.")

    ordered: list[uuid.UUID] = []
    visited: set[uuid.UUID] = set()

    def walk(node: uuid.UUID) -> None:
        for dep in required_edges.get(node, []):
            if dep not in visited:
                visited.add(dep)
                walk(dep)
                ordered.append(dep)

    walk(root_id)
    return ordered


def validate_safe_configuration(config: dict[str, Any]) -> dict[str, Any]:
    """Reject prototype-pollution keys, overly deep structures, and oversized JSON payloads."""

    def _walk(obj: Any, depth: int) -> None:
        if depth > _MAX_CONFIG_DEPTH:
            raise AppError(
                code="INVALID_MODULE_CONFIG",
                message=f"Module configuration nesting cannot exceed {_MAX_CONFIG_DEPTH} levels.",
                status_code=400,
            )
        if isinstance(obj, dict):
            for k, v in obj.items():
                if not isinstance(k, str) or k in _FORBIDDEN_CONFIG_KEYS:
                    raise AppError(
                        code="INVALID_MODULE_CONFIG",
                        message="Module configuration contains a forbidden key.",
                        status_code=400,
                    )
                _walk(v, depth + 1)
        elif isinstance(obj, list):
            for item in obj:
                _walk(item, depth + 1)
        elif obj is not None and not isinstance(obj, (str, int, float, bool)):
            raise AppError(
                code="INVALID_MODULE_CONFIG",
                message="Module configuration values must be JSON primitives.",
                status_code=400,
            )

    _walk(config, 0)
    serialized = json.dumps(config, separators=(",", ":"))
    if len(serialized.encode("utf-8")) > _MAX_CONFIG_BYTES:
        raise AppError(
            code="INVALID_MODULE_CONFIG",
            message=f"Module configuration exceeds {_MAX_CONFIG_BYTES} bytes.",
            status_code=400,
        )
    return config


def _require_module_admin(membership_role: str) -> None:
    if membership_role not in ("owner", "admin"):
        raise AppError(
            code="MODULE_ADMIN_REQUIRED",
            message="Only workspace owners or admins can manage module activations.",
            status_code=status.HTTP_403_FORBIDDEN,
        )


def _get_tenant_cache_version(tenant_id: uuid.UUID) -> int:
    try:
        raw = get_redis_client().get(build_tenant_key(tenant_id, "modules", "version"))
        return int(raw) if raw else 1
    except Exception:
        return 1


def invalidate_tenant_modules_cache(tenant_id: uuid.UUID) -> None:
    """Bump tenant-scoped module cache version counter (zero cross-tenant leakage)."""
    try:
        client = get_redis_client()
        ver_key = build_tenant_key(tenant_id, "modules", "version")
        new_ver = client.incr(ver_key)
        client.expire(ver_key, _CACHE_TTL_SECONDS * 4)
        old_ver = max(1, new_ver - 1)
        client.delete(
            build_tenant_key(tenant_id, "modules", f"active_v{old_ver}"),
            build_tenant_key(tenant_id, "modules", f"nav_v{old_ver}"),
        )
    except Exception as exc:
        logger.warning("modules_cache_invalidate_skipped", exc_type=type(exc).__name__)


def invalidate_system_catalog_cache() -> None:
    try:
        get_redis_client().delete(build_system_key("industries", "catalog"))
    except Exception as exc:
        logger.warning("system_catalog_cache_invalidate_skipped", exc_type=type(exc).__name__)


def _load_registry_graph(
    session: Session,
) -> tuple[
    dict[uuid.UUID, ModuleRegistry],
    dict[str, ModuleRegistry],
    dict[uuid.UUID, list[tuple[uuid.UUID, str]]],
    dict[uuid.UUID, list[uuid.UUID]],
]:
    mods = list(
        session.execute(
            select(ModuleRegistry).order_by(
                ModuleRegistry.sort_order.asc(), ModuleRegistry.module_name.asc()
            )
        )
        .scalars()
        .all()
    )
    by_id = {m.id: m for m in mods}
    by_key = {m.module_key: m for m in mods}
    deps = session.execute(select(ModuleDependency)).scalars().all()
    forward_deps: dict[uuid.UUID, list[tuple[uuid.UUID, str]]] = {}
    reverse_req: dict[uuid.UUID, list[uuid.UUID]] = {}
    for d in deps:
        forward_deps.setdefault(d.module_id, []).append((d.dependency_module_id, d.dependency_type))
        if d.dependency_type == "required":
            reverse_req.setdefault(d.dependency_module_id, []).append(d.module_id)
    return by_id, by_key, forward_deps, reverse_req


def _build_catalog_item(
    mod: ModuleRegistry,
    *,
    by_id: dict[uuid.UUID, ModuleRegistry],
    forward_deps: dict[uuid.UUID, list[tuple[uuid.UUID, str]]],
    reverse_req: dict[uuid.UUID, list[uuid.UUID]],
    tenant_mods_by_id: dict[uuid.UUID, TenantModule] | None = None,
    recommended_ids: set[uuid.UUID] | None = None,
    tenant_plan: str | None = None,
) -> ModuleCatalogItem:
    tm = tenant_mods_by_id.get(mod.id) if tenant_mods_by_id else None
    active_ids = (
        {mid for mid, row in tenant_mods_by_id.items() if row.status == "active"}
        if tenant_mods_by_id
        else set()
    )
    dep_items: list[ModuleDependencyOut] = []
    for dep_id, dep_type in forward_deps.get(mod.id, []):
        dep_mod = by_id.get(dep_id)
        if dep_mod is None:
            continue
        dep_items.append(
            ModuleDependencyOut(
                module_key=dep_mod.module_key,
                module_name=dep_mod.module_name,
                dependency_type=dep_type,  # type: ignore[arg-type]
                min_plan_tier=dep_mod.min_plan_tier,  # type: ignore[arg-type]
                is_activated=dep_id in active_ids,
            )
        )
    dependents = [by_id[rid].module_key for rid in reverse_req.get(mod.id, []) if rid in by_id]
    return ModuleCatalogItem(
        id=mod.id,
        module_key=mod.module_key,
        module_name=mod.module_name,
        description=mod.description,
        category=mod.category,
        version=mod.version,
        is_core=mod.is_core,
        is_active=mod.is_active,
        min_plan_tier=mod.min_plan_tier,  # type: ignore[arg-type]
        route_path=mod.route_path,
        icon_name=mod.icon_name,
        nav_group=mod.nav_group,
        sort_order=mod.sort_order,
        required_permission=mod.required_permission,
        configuration_schema=dict(mod.configuration_schema or {}),
        dependencies=dep_items,
        dependents=sorted(dependents),
        tenant_status=tm.status if tm is not None else "inactive",  # type: ignore[arg-type]
        activation_source=tm.activation_source if tm is not None else None,
        is_recommended_for_industry=bool(recommended_ids and mod.id in recommended_ids),
        is_plan_eligible=is_plan_sufficient(tenant_plan, mod.min_plan_tier)
        if tenant_plan
        else True,
        activated_at=tm.activated_at if tm is not None else None,
        deactivated_at=tm.deactivated_at if tm is not None else None,
    )


def _get_tenant_industry_context(
    session: Session, tenant_id: uuid.UUID
) -> tuple[list[dict[str, Any]], set[uuid.UUID]]:
    rows = session.execute(
        select(TenantIndustry, Industry)
        .join(Industry, Industry.id == TenantIndustry.industry_id)
        .where(TenantIndustry.tenant_id == tenant_id)
        .order_by(TenantIndustry.is_primary.desc(), Industry.name.asc())
    ).all()
    industries_out = [
        {
            "id": str(ind.id),
            "industry_key": ind.slug,
            "industry_name": ind.name,
            "is_primary": ti.is_primary,
        }
        for ti, ind in rows
    ]
    ind_ids = [ind.id for _, ind in rows]
    recommended_mod_ids: set[uuid.UUID] = set()
    if ind_ids:
        defs = (
            session.execute(
                select(IndustryModuleDefault.module_id).where(
                    IndustryModuleDefault.industry_id.in_(ind_ids),
                    IndustryModuleDefault.is_default.is_(True),
                )
            )
            .scalars()
            .all()
        )
        recommended_mod_ids = set(defs)
    return industries_out, recommended_mod_ids


def auto_activate_for_tenant(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    industry_ids: list[uuid.UUID],
    actor_user_id: uuid.UUID | None = None,
) -> dict[str, Any]:
    """Atomically initialize tenant industries and activate eligible core/default modules.

    Executes inside the caller's transaction (does NOT commit). Respects plan entitlements
    and topological dependency ordering — never silently activates a paid module!
    """
    tenant = session.get(Tenant, tenant_id)
    if tenant is None:
        raise AppError(code="TENANT_NOT_FOUND", message="Tenant not found.", status_code=404)

    # Deduplicate preserving order (first industry is primary).
    ordered_ind_ids: list[uuid.UUID] = []
    for iid in industry_ids:
        if iid not in ordered_ind_ids:
            ordered_ind_ids.append(iid)

    existing_ti = {
        row.industry_id: row
        for row in session.execute(
            select(TenantIndustry).where(TenantIndustry.tenant_id == tenant_id)
        )
        .scalars()
        .all()
    }
    for idx, iid in enumerate(ordered_ind_ids):
        ind_row = session.get(Industry, iid)
        if ind_row is None or not ind_row.is_active:
            continue
        if iid in existing_ti:
            existing_ti[iid].is_primary = idx == 0
        else:
            session.add(
                TenantIndustry(
                    tenant_id=tenant_id,
                    industry_id=iid,
                    is_primary=(idx == 0),
                )
            )
    session.flush()

    by_id, _, forward_deps, _ = _load_registry_graph(session)
    required_edges: dict[uuid.UUID, list[uuid.UUID]] = {
        mid: [did for did, dtype in lst if dtype == "required"] for mid, lst in forward_deps.items()
    }

    # Candidate module IDs: all active core modules + all default modules for selected industries.
    candidate_sources: dict[uuid.UUID, str] = {}
    for mid, mod in by_id.items():
        if mod.is_active and mod.is_core:
            candidate_sources[mid] = "core_default"

    if ordered_ind_ids:
        ind_defaults = (
            session.execute(
                select(IndustryModuleDefault).where(
                    IndustryModuleDefault.industry_id.in_(ordered_ind_ids),
                    IndustryModuleDefault.is_default.is_(True),
                )
            )
            .scalars()
            .all()
        )
        for d in ind_defaults:
            mod = by_id.get(d.module_id)
            if mod is not None and mod.is_active:
                candidate_sources.setdefault(d.module_id, "auto_industry")

    existing_tm = {
        tm.module_id: tm
        for tm in session.execute(select(TenantModule).where(TenantModule.tenant_id == tenant_id))
        .scalars()
        .all()
    }
    activated_ids: set[uuid.UUID] = {
        mid for mid, tm in existing_tm.items() if tm.status == "active"
    }
    activated_keys: list[str] = []
    skipped: list[dict[str, str]] = []
    now = _utc_now()

    def _ensure_module(mid: uuid.UUID, source: str) -> bool:
        if mid in activated_ids:
            return True
        mod = by_id.get(mid)
        if mod is None or not mod.is_active:
            return False
        if not is_plan_sufficient(tenant.plan_tier, mod.min_plan_tier):
            skipped.append(
                {
                    "module_key": mod.module_key,
                    "reason": "plan_tier_required",
                    "min_plan_tier": mod.min_plan_tier,
                }
            )
            return False

        # Resolve required dependencies first (post-order).
        deps = collect_transitive_dependencies(mid, required_edges)
        for dep_id in deps:
            if not _ensure_module(dep_id, "auto_dependency"):
                dep_mod = by_id.get(dep_id)
                skipped.append(
                    {
                        "module_key": mod.module_key,
                        "reason": "dependency_plan_blocked",
                        "dependency": dep_mod.module_key if dep_mod else str(dep_id),
                    }
                )
                return False

        tm = existing_tm.get(mid)
        prev_status: str | None = tm.status if tm is not None else None
        if tm is None:
            tm = TenantModule(
                tenant_id=tenant_id,
                module_id=mid,
                status="active",
                activation_source=source,
                activated_by=actor_user_id,
                activated_at=now,
                configuration={},
            )
            session.add(tm)
            existing_tm[mid] = tm
        else:
            tm.status = "active"
            tm.activation_source = source
            tm.activated_by = actor_user_id
            tm.activated_at = now
            tm.deactivated_at = None

        session.add(
            ModuleActivationHistory(
                tenant_id=tenant_id,
                module_id=mid,
                previous_status=prev_status,
                new_status="active",
                performed_by=actor_user_id,
                reason=f"Automatic activation ({source})",
            )
        )
        activated_ids.add(mid)
        activated_keys.append(mod.module_key)
        return True

    # Core modules first, then industry defaults
    ordered_candidates = sorted(
        candidate_sources.items(),
        key=lambda item: (0 if item[1] == "core_default" else 1, by_id[item[0]].sort_order),
    )
    for mid, source in ordered_candidates:
        _ensure_module(mid, source)

    session.flush()
    record_tenant_event(
        session,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        action="modules.auto_initialized",
        resource_type="tenant_modules",
        resource_id=str(tenant_id),
        metadata={
            "activated": activated_keys,
            "skipped_count": len(skipped),
            "plan_tier": tenant.plan_tier,
        },
    )
    return {"activated": activated_keys, "skipped": skipped}


def _build_navigation(items: list[ModuleCatalogItem]) -> list[NavigationItemOut]:
    nav: list[NavigationItemOut] = []
    for item in items:
        if item.tenant_status != "active" or not item.route_path:
            continue
        nav.append(
            NavigationItemOut(
                module_key=item.module_key,
                label=item.module_name,
                route_path=item.route_path,
                icon_name=item.icon_name,
                nav_group=item.nav_group or "Modules",
                sort_order=item.sort_order,
                required_permission=item.required_permission,
            )
        )
    nav.sort(key=lambda n: (n.sort_order, n.label))
    return nav


def list_tenant_modules(
    session: Session,
    *,
    user_id: uuid.UUID,
    tenant_id: uuid.UUID,
    filter_mode: str = "all",
) -> list[ModuleCatalogItem]:
    tenant, _ = resolve_authorized_tenant(session, user_id=user_id, tenant_id=tenant_id)
    by_id, _, forward_deps, reverse_req = _load_registry_graph(session)
    tenant_mods = {
        tm.module_id: tm
        for tm in session.execute(select(TenantModule).where(TenantModule.tenant_id == tenant_id))
        .scalars()
        .all()
    }
    _, recommended_ids = _get_tenant_industry_context(session, tenant_id)

    # Restrict catalog strictly to modules allowed by the tenant's active primary platform
    from app.platforms.service import (
        get_allowed_module_keys_for_platform,
        get_primary_platform_for_tenant,
    )

    try:
        _, primary_platform = get_primary_platform_for_tenant(session, tenant_id)
        platform_allowed_keys: set[str] = get_allowed_module_keys_for_platform(
            session, primary_platform.id
        )
    except AppError:
        platform_allowed_keys = set()

    items: list[ModuleCatalogItem] = []
    for mod in by_id.values():
        if not mod.is_active and mod.id not in tenant_mods:
            continue
        if mod.module_key not in platform_allowed_keys:
            continue
        built = _build_catalog_item(
            mod,
            by_id=by_id,
            forward_deps=forward_deps,
            reverse_req=reverse_req,
            tenant_mods_by_id=tenant_mods,
            recommended_ids=recommended_ids,
            tenant_plan=tenant.plan_tier,
        )
        if filter_mode == "available" and built.tenant_status == "active":
            continue
        if filter_mode == "active" and built.tenant_status != "active":
            continue
        items.append(built)
    return items


def get_active_modules_payload(
    session: Session,
    *,
    user_id: uuid.UUID,
    tenant_id: uuid.UUID,
) -> ActiveModulesResponse:
    """Return active modules, dynamic sidebar navigation, industries & role permissions.

    Safe for both Next.js and Flutter clients. Uses tenant-scoped versioned Redis cache.
    """
    tenant, membership = resolve_authorized_tenant(session, user_id=user_id, tenant_id=tenant_id)
    ver = _get_tenant_cache_version(tenant_id)
    cache_key = build_tenant_key(tenant_id, "modules", f"active_v{ver}")
    role_perms = ROLE_PERMISSIONS.get(membership.membership_role, ["branding:read", "modules:read"])

    try:
        cached_raw = get_redis_client().get(cache_key)
        if cached_raw:
            payload = ActiveModulesResponse.model_validate(json.loads(cached_raw))
            # Always recompute caller's live role/permissions instead of caching across roles!
            return payload.model_copy(
                update={
                    "membership_role": membership.membership_role,
                    "permissions": role_perms,
                }
            )
    except Exception as exc:
        logger.warning("modules_cache_read_skipped", exc_type=type(exc).__name__)

    by_id, _, forward_deps, reverse_req = _load_registry_graph(session)
    tenant_mods = {
        tm.module_id: tm
        for tm in session.execute(select(TenantModule).where(TenantModule.tenant_id == tenant_id))
        .scalars()
        .all()
    }
    industries_out, recommended_ids = _get_tenant_industry_context(session, tenant_id)
    from app.platforms.service import (
        get_allowed_module_keys_for_platform,
        get_primary_platform_for_tenant,
    )

    try:
        _, primary_platform = get_primary_platform_for_tenant(session, tenant_id)
        platform_allowed_keys: set[str] = get_allowed_module_keys_for_platform(
            session, primary_platform.id
        )
    except AppError:
        platform_allowed_keys = set()

    active_items = [
        _build_catalog_item(
            mod,
            by_id=by_id,
            forward_deps=forward_deps,
            reverse_req=reverse_req,
            tenant_mods_by_id=tenant_mods,
            recommended_ids=recommended_ids,
            tenant_plan=tenant.plan_tier,
        )
        for mod in by_id.values()
        if mod.id in tenant_mods
        and tenant_mods[mod.id].status == "active"
        and mod.module_key in platform_allowed_keys
    ]
    nav = _build_navigation(active_items)

    response = ActiveModulesResponse(
        tenant_id=tenant_id,
        plan_tier=tenant.plan_tier,
        membership_role=membership.membership_role,
        permissions=role_perms,
        industries=industries_out,
        modules=active_items,
        navigation=nav,
        version=ver,
    )
    session.commit()
    try:
        get_redis_client().setex(cache_key, _CACHE_TTL_SECONDS, response.model_dump_json())
    except Exception as exc:
        logger.warning("modules_cache_write_skipped", exc_type=type(exc).__name__)
    return response


def activate_tenant_module(
    session: Session,
    *,
    user_id: uuid.UUID,
    tenant_id: uuid.UUID,
    module_key: str,
    reason: str | None = None,
) -> ModuleActionResponse:
    """Transaction-safe, idempotent DAG module activation enforcing plan entitlements."""
    tenant, membership = resolve_authorized_tenant(session, user_id=user_id, tenant_id=tenant_id)
    _require_module_admin(membership.membership_role)

    by_id, by_key, forward_deps, reverse_req = _load_registry_graph(session)
    target = by_key.get(module_key.strip().lower())
    if target is None or not target.is_active:
        raise AppError(
            code="MODULE_NOT_FOUND",
            message=f"Module '{module_key}' was not found or is disabled globally.",
            status_code=404,
        )

    # Strict platform gate: business owners cannot activate unrelated industry modules
    from app.platforms.service import assert_module_allowed_for_platform

    assert_module_allowed_for_platform(
        session, tenant_id=tenant.id, module_key=target.module_key, user_id=user_id
    )

    required_edges: dict[uuid.UUID, list[uuid.UUID]] = {
        mid: [did for did, dtype in lst if dtype == "required"] for mid, lst in forward_deps.items()
    }
    dep_ids = collect_transitive_dependencies(target.id, required_edges)

    existing_tm = {
        tm.module_id: tm
        for tm in session.execute(
            select(TenantModule).where(TenantModule.tenant_id == tenant_id).with_for_update()
        )
        .scalars()
        .all()
    }

    # Check plan eligibility across target and every NOT-YET-ACTIVE required dependency.
    to_activate: list[tuple[ModuleRegistry, str]] = []
    ineligible: list[dict[str, str]] = []

    for dep_id in dep_ids:
        dep_mod = by_id.get(dep_id)
        if dep_mod is None or not dep_mod.is_active:
            raise AppError(
                code="DEPENDENCY_UNAVAILABLE",
                message="A required dependency module is currently unavailable.",
                status_code=409,
            )
        cur = existing_tm.get(dep_id)
        if cur is not None and cur.status == "active":
            continue
        if not is_plan_sufficient(tenant.plan_tier, dep_mod.min_plan_tier):
            ineligible.append(
                {
                    "field": "plan_tier",
                    "message": (
                        f"Dependency '{dep_mod.module_name}' requires plan "
                        f"'{dep_mod.min_plan_tier}' (current: '{tenant.plan_tier}')."
                    ),
                }
            )
        else:
            to_activate.append((dep_mod, "auto_dependency"))

    target_cur = existing_tm.get(target.id)
    if not (target_cur is not None and target_cur.status == "active"):
        if not is_plan_sufficient(tenant.plan_tier, target.min_plan_tier):
            ineligible.append(
                {
                    "field": "plan_tier",
                    "message": (
                        f"Module '{target.module_name}' requires plan "
                        f"'{target.min_plan_tier}' (current: '{tenant.plan_tier}')."
                    ),
                }
            )
        else:
            to_activate.append((target, "manual"))

    if ineligible:
        raise AppError(
            code="PLAN_UPGRADE_REQUIRED",
            message="Current subscription plan does not include this module or its dependencies.",
            status_code=status.HTTP_403_FORBIDDEN,
            details=ineligible,
        )

    auto_activated: list[str] = []
    now = _utc_now()
    for mod, src in to_activate:
        tm = existing_tm.get(mod.id)
        prev_status = tm.status if tm is not None else None
        if tm is None:
            tm = TenantModule(
                tenant_id=tenant_id,
                module_id=mod.id,
                status="active",
                activation_source=src,
                activated_by=user_id,
                activated_at=now,
                configuration={},
            )
            session.add(tm)
            existing_tm[mod.id] = tm
        else:
            tm.status = "active"
            tm.activation_source = src
            tm.activated_by = user_id
            tm.activated_at = now
            tm.deactivated_at = None

        if src == "auto_dependency":
            auto_activated.append(mod.module_key)
        session.add(
            ModuleActivationHistory(
                tenant_id=tenant_id,
                module_id=mod.id,
                previous_status=prev_status,
                new_status="active",
                performed_by=user_id,
                reason=reason
                or (
                    f"Auto-activated required dependency of {target.module_key}"
                    if src == "auto_dependency"
                    else "Activated by workspace admin"
                ),
            )
        )

    if to_activate:
        record_tenant_event(
            session,
            tenant_id=tenant_id,
            actor_user_id=user_id,
            action="module.activated",
            resource_type="tenant_module",
            resource_id=target.module_key,
            metadata={"auto_activated_dependencies": auto_activated},
        )
    session.flush()
    _, recommended_ids = _get_tenant_industry_context(session, tenant_id)
    built = _build_catalog_item(
        target,
        by_id=by_id,
        forward_deps=forward_deps,
        reverse_req=reverse_req,
        tenant_mods_by_id=existing_tm,
        recommended_ids=recommended_ids,
        tenant_plan=tenant.plan_tier,
    )
    session.commit()
    if to_activate:
        invalidate_tenant_modules_cache(tenant_id)
    msg = (
        f"'{target.module_name}' activated."
        if to_activate
        else f"'{target.module_name}' is already active."
    )
    return ModuleActionResponse(
        module=built,
        auto_activated_dependencies=auto_activated,
        message=msg,
    )


def deactivate_tenant_module(
    session: Session,
    *,
    user_id: uuid.UUID,
    tenant_id: uuid.UUID,
    module_key: str,
    reason: str | None = None,
) -> ModuleActionResponse:
    """Deactivate a module only when no active required dependent relies on it.

    Preserves tenant_modules row and configuration JSONB so zero historical data is lost.
    """
    tenant, membership = resolve_authorized_tenant(session, user_id=user_id, tenant_id=tenant_id)
    _require_module_admin(membership.membership_role)

    by_id, by_key, forward_deps, reverse_req = _load_registry_graph(session)
    target = by_key.get(module_key.strip().lower())
    if target is None:
        raise AppError(
            code="MODULE_NOT_FOUND",
            message=f"Module '{module_key}' was not found.",
            status_code=404,
        )
    if target.is_core:
        raise AppError(
            code="CORE_MODULE_LOCKED",
            message=f"Core module '{target.module_name}' cannot be deactivated.",
            status_code=status.HTTP_409_CONFLICT,
        )

    existing_tm = {
        tm.module_id: tm
        for tm in session.execute(
            select(TenantModule).where(TenantModule.tenant_id == tenant_id).with_for_update()
        )
        .scalars()
        .all()
    }
    tm = existing_tm.get(target.id)
    if tm is None or tm.status != "active":
        _, recommended_ids = _get_tenant_industry_context(session, tenant_id)
        built = _build_catalog_item(
            target,
            by_id=by_id,
            forward_deps=forward_deps,
            reverse_req=reverse_req,
            tenant_mods_by_id=existing_tm,
            recommended_ids=recommended_ids,
            tenant_plan=tenant.plan_tier,
        )
        return ModuleActionResponse(
            module=built,
            message=f"'{target.module_name}' is already inactive.",
        )

    blocking = [
        by_id[dep_id].module_key
        for dep_id in reverse_req.get(target.id, [])
        if dep_id in existing_tm and existing_tm[dep_id].status == "active"
    ]
    if blocking:
        blocking_names = [by_key[k].module_name for k in sorted(blocking)]
        raise AppError(
            code="MODULE_HAS_ACTIVE_DEPENDENTS",
            message=(
                f"Cannot deactivate '{target.module_name}' while active modules depend on it: "
                + ", ".join(blocking_names)
            ),
            status_code=status.HTTP_409_CONFLICT,
            details=[{"field": "dependents", "message": k} for k in sorted(blocking)],
        )

    tm.status = "inactive"
    tm.deactivated_at = _utc_now()
    session.add(
        ModuleActivationHistory(
            tenant_id=tenant_id,
            module_id=target.id,
            previous_status="active",
            new_status="inactive",
            performed_by=user_id,
            reason=reason or "Deactivated by workspace admin (historical data preserved)",
        )
    )
    record_tenant_event(
        session,
        tenant_id=tenant_id,
        actor_user_id=user_id,
        action="module.deactivated",
        resource_type="tenant_module",
        resource_id=target.module_key,
        metadata={"reason": reason},
    )
    session.flush()
    _, recommended_ids = _get_tenant_industry_context(session, tenant_id)
    built = _build_catalog_item(
        target,
        by_id=by_id,
        forward_deps=forward_deps,
        reverse_req=reverse_req,
        tenant_mods_by_id=existing_tm,
        recommended_ids=recommended_ids,
        tenant_plan=tenant.plan_tier,
    )
    session.commit()
    invalidate_tenant_modules_cache(tenant_id)
    return ModuleActionResponse(
        module=built,
        affected_dependents=[],
        message=f"'{target.module_name}' deactivated. Historical data and configuration preserved.",
    )


def get_module_configuration(
    session: Session,
    *,
    user_id: uuid.UUID,
    tenant_id: uuid.UUID,
    module_key: str,
) -> ModuleConfigurationResponse:
    resolve_authorized_tenant(session, user_id=user_id, tenant_id=tenant_id)
    mod = session.execute(
        select(ModuleRegistry).where(ModuleRegistry.module_key == module_key.strip().lower())
    ).scalar_one_or_none()
    if mod is None:
        raise AppError(code="MODULE_NOT_FOUND", message="Module not found.", status_code=404)
    tm = session.execute(
        select(TenantModule).where(
            TenantModule.tenant_id == tenant_id, TenantModule.module_id == mod.id
        )
    ).scalar_one_or_none()
    return ModuleConfigurationResponse(
        tenant_id=tenant_id,
        module_key=mod.module_key,
        status=tm.status if tm else "inactive",
        configuration=dict(tm.configuration or {}) if tm else {},
        configuration_schema=dict(mod.configuration_schema or {}),
    )


def update_module_configuration(
    session: Session,
    *,
    user_id: uuid.UUID,
    tenant_id: uuid.UUID,
    module_key: str,
    configuration: dict[str, Any],
) -> ModuleConfigurationResponse:
    _, membership = resolve_authorized_tenant(session, user_id=user_id, tenant_id=tenant_id)
    _require_module_admin(membership.membership_role)
    safe_config = validate_safe_configuration(configuration)

    mod = session.execute(
        select(ModuleRegistry).where(ModuleRegistry.module_key == module_key.strip().lower())
    ).scalar_one_or_none()
    if mod is None:
        raise AppError(code="MODULE_NOT_FOUND", message="Module not found.", status_code=404)
    tm = session.execute(
        select(TenantModule)
        .where(TenantModule.tenant_id == tenant_id, TenantModule.module_id == mod.id)
        .with_for_update()
    ).scalar_one_or_none()
    if tm is None or tm.status != "active":
        raise AppError(
            code="MODULE_NOT_ACTIVE",
            message=f"Activate '{mod.module_name}' before updating its configuration.",
            status_code=409,
        )
    tm.configuration = safe_config
    record_tenant_event(
        session,
        tenant_id=tenant_id,
        actor_user_id=user_id,
        action="module.configured",
        resource_type="tenant_module",
        resource_id=mod.module_key,
    )
    session.commit()
    invalidate_tenant_modules_cache(tenant_id)
    return ModuleConfigurationResponse(
        tenant_id=tenant_id,
        module_key=mod.module_key,
        status=tm.status,
        configuration=dict(tm.configuration),
        configuration_schema=dict(mod.configuration_schema or {}),
    )


def list_industries_public(session: Session) -> list[IndustryRegistryOut]:
    cache_key = build_system_key("industries", "catalog")
    try:
        cached = get_redis_client().get(cache_key)
        if cached:
            return [IndustryRegistryOut.model_validate(item) for item in json.loads(cached)]
    except Exception as exc:
        logger.warning("industry_catalog_cache_read_skipped", exc_type=type(exc).__name__)

    inds = (
        session.execute(
            select(Industry).where(Industry.is_active.is_(True)).order_by(Industry.name.asc())
        )
        .scalars()
        .all()
    )
    defs = session.execute(
        select(IndustryModuleDefault.industry_id, ModuleRegistry.module_key)
        .join(ModuleRegistry, ModuleRegistry.id == IndustryModuleDefault.module_id)
        .where(IndustryModuleDefault.is_default.is_(True))
    ).all()
    keys_by_ind: dict[uuid.UUID, list[str]] = {}
    for iid, mk in defs:
        keys_by_ind.setdefault(iid, []).append(mk)

    out = [
        IndustryRegistryOut(
            id=ind.id,
            industry_key=ind.slug,
            industry_name=ind.name,
            description=ind.description,
            is_active=ind.is_active,
            default_module_keys=sorted(keys_by_ind.get(ind.id, [])),
            created_at=ind.created_at,
            updated_at=ind.updated_at,
        )
        for ind in inds
    ]
    try:
        get_redis_client().setex(
            cache_key,
            _CATALOG_TTL_SECONDS,
            json.dumps([item.model_dump(mode="json") for item in out]),
        )
    except Exception as exc:
        logger.warning("industry_catalog_cache_write_skipped", exc_type=type(exc).__name__)
    return out


def get_industry_detail(session: Session, industry_key: str) -> IndustryWithModulesOut:
    ind = session.execute(
        select(Industry).where(Industry.slug == industry_key.strip().lower())
    ).scalar_one_or_none()
    if ind is None:
        raise AppError(
            code="INDUSTRY_NOT_FOUND",
            message=f"Industry '{industry_key}' not found.",
            status_code=404,
        )
    by_id, _, forward_deps, reverse_req = _load_registry_graph(session)
    def_ids = list(
        session.execute(
            select(IndustryModuleDefault.module_id).where(
                IndustryModuleDefault.industry_id == ind.id,
                IndustryModuleDefault.is_default.is_(True),
            )
        )
        .scalars()
        .all()
    )
    modules = [
        _build_catalog_item(
            by_id[mid], by_id=by_id, forward_deps=forward_deps, reverse_req=reverse_req
        )
        for mid in def_ids
        if mid in by_id
    ]
    modules.sort(key=lambda m: (m.sort_order, m.module_name))
    return IndustryWithModulesOut(
        id=ind.id,
        industry_key=ind.slug,
        industry_name=ind.name,
        description=ind.description,
        is_active=ind.is_active,
        default_module_keys=[m.module_key for m in modules],
        modules=modules,
        created_at=ind.created_at,
        updated_at=ind.updated_at,
    )
