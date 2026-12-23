"""Super Admin CRUD for the global module registry, dependency DAG, and industry mappings."""

from __future__ import annotations

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth.models import User
from app.business.models import Industry
from app.core.exceptions import AppError
from app.database.tenant_context import (
    clear_platform_admin_context,
    set_platform_admin_context,
)
from app.modules.models import (
    IndustryModuleDefault,
    ModuleDependency,
    ModuleRegistry,
    TenantModule,
)
from app.modules.schemas import (
    AdminCreateIndustryRequest,
    AdminCreateModuleRequest,
    AdminModuleDependencyIn,
    AdminModuleDetailOut,
    AdminUpdateIndustryRequest,
    AdminUpdateModuleRequest,
    IndustryRegistryOut,
)
from app.modules.service import (
    _build_catalog_item,
    _load_registry_graph,
    detect_dependency_cycle,
    invalidate_system_catalog_cache,
    validate_safe_configuration,
)


def _replace_module_dependencies(
    session: Session,
    *,
    module_id: uuid.UUID,
    deps: list[AdminModuleDependencyIn],
) -> None:
    by_id, by_key, forward_deps, _ = _load_registry_graph(session)

    new_pairs: list[tuple[uuid.UUID, str]] = []
    for item in deps:
        dep_mod = by_key.get(item.dependency_module_key.strip().lower())
        if dep_mod is None:
            raise AppError(
                code="DEPENDENCY_NOT_FOUND",
                message=f"Dependency module '{item.dependency_module_key}' does not exist.",
                status_code=400,
            )
        if dep_mod.id == module_id:
            raise AppError(
                code="SELF_DEPENDENCY_FORBIDDEN",
                message="A module cannot depend on itself.",
                status_code=400,
            )
        new_pairs.append((dep_mod.id, item.dependency_type))

    # Build proposed graph to reject cycles before mutating DB!
    proposed: dict[uuid.UUID, list[uuid.UUID]] = {
        mid: [did for did, dtype in lst if dtype == "required"] for mid, lst in forward_deps.items()
    }
    proposed[module_id] = [did for did, dtype in new_pairs if dtype == "required"]
    cycle = detect_dependency_cycle(proposed)
    if cycle is not None:
        names = [by_id[cid].module_key for cid in cycle if cid in by_id]
        raise AppError(
            code="DEPENDENCY_CYCLE_DETECTED",
            message=f"Circular module dependency rejected: {' -> '.join(names)}",
            status_code=400,
        )

    existing_rows = (
        session.execute(select(ModuleDependency).where(ModuleDependency.module_id == module_id))
        .scalars()
        .all()
    )
    for r in existing_rows:
        session.delete(r)
    session.flush()

    seen: set[uuid.UUID] = set()
    for dep_id, dep_type in new_pairs:
        if dep_id in seen:
            continue
        seen.add(dep_id)
        session.add(
            ModuleDependency(
                module_id=module_id,
                dependency_module_id=dep_id,
                dependency_type=dep_type,
            )
        )
    session.flush()


def list_modules_admin(session: Session, *, admin: User) -> list[AdminModuleDetailOut]:
    set_platform_admin_context(session, admin.id)
    try:
        by_id, _, forward_deps, reverse_req = _load_registry_graph(session)
        counts_rows = session.execute(
            select(TenantModule.module_id, func.count(TenantModule.id))
            .where(TenantModule.status == "active")
            .group_by(TenantModule.module_id)
        ).all()
        counts = {mid: int(cnt) for mid, cnt in counts_rows}
        out: list[AdminModuleDetailOut] = []
        for mod in by_id.values():
            base = _build_catalog_item(
                mod, by_id=by_id, forward_deps=forward_deps, reverse_req=reverse_req
            )
            out.append(
                AdminModuleDetailOut(**base.model_dump(), active_tenant_count=counts.get(mod.id, 0))
            )
        return out
    finally:
        clear_platform_admin_context(session)


def create_module_admin(
    session: Session, *, admin: User, payload: AdminCreateModuleRequest
) -> AdminModuleDetailOut:
    set_platform_admin_context(session, admin.id)
    try:
        dup = session.execute(
            select(ModuleRegistry).where(ModuleRegistry.module_key == payload.module_key)
        ).scalar_one_or_none()
        if dup is not None:
            raise AppError(
                code="MODULE_KEY_EXISTS",
                message=f"Module key '{payload.module_key}' already exists.",
                status_code=409,
            )
        safe_schema = validate_safe_configuration(payload.configuration_schema)
        mod = ModuleRegistry(
            module_key=payload.module_key,
            module_name=payload.module_name.strip(),
            description=payload.description.strip(),
            category=payload.category.strip().lower(),
            version=payload.version.strip(),
            is_core=payload.is_core,
            is_active=payload.is_active,
            min_plan_tier=payload.min_plan_tier,
            route_path=payload.route_path,
            icon_name=payload.icon_name,
            nav_group=payload.nav_group,
            sort_order=payload.sort_order,
            required_permission=payload.required_permission,
            configuration_schema=safe_schema,
        )
        session.add(mod)
        session.flush()
        if payload.dependencies:
            _replace_module_dependencies(session, module_id=mod.id, deps=payload.dependencies)

        by_id, _, forward_deps, reverse_req = _load_registry_graph(session)
        base = _build_catalog_item(
            mod, by_id=by_id, forward_deps=forward_deps, reverse_req=reverse_req
        )
        out = AdminModuleDetailOut(**base.model_dump(), active_tenant_count=0)
        session.commit()
        invalidate_system_catalog_cache()
        return out
    finally:
        clear_platform_admin_context(session)


def update_module_admin(
    session: Session,
    *,
    admin: User,
    module_id: uuid.UUID,
    payload: AdminUpdateModuleRequest,
) -> AdminModuleDetailOut:
    set_platform_admin_context(session, admin.id)
    try:
        mod = session.get(ModuleRegistry, module_id)
        if mod is None:
            raise AppError(code="MODULE_NOT_FOUND", message="Module not found.", status_code=404)

        if payload.module_name is not None:
            mod.module_name = payload.module_name.strip()
        if payload.description is not None:
            mod.description = payload.description.strip()
        if payload.category is not None:
            mod.category = payload.category.strip().lower()
        if payload.version is not None:
            mod.version = payload.version.strip()
        if payload.is_core is not None:
            mod.is_core = payload.is_core
        if payload.is_active is not None:
            mod.is_active = payload.is_active
        if payload.min_plan_tier is not None:
            mod.min_plan_tier = payload.min_plan_tier
        if payload.route_path is not None:
            mod.route_path = payload.route_path
        if payload.icon_name is not None:
            mod.icon_name = payload.icon_name
        if payload.nav_group is not None:
            mod.nav_group = payload.nav_group
        if payload.sort_order is not None:
            mod.sort_order = payload.sort_order
        if payload.required_permission is not None:
            mod.required_permission = payload.required_permission
        if payload.configuration_schema is not None:
            mod.configuration_schema = validate_safe_configuration(payload.configuration_schema)
        session.flush()

        if payload.dependencies is not None:
            _replace_module_dependencies(session, module_id=mod.id, deps=payload.dependencies)

        active_count = int(
            session.execute(
                select(func.count(TenantModule.id)).where(
                    TenantModule.module_id == mod.id, TenantModule.status == "active"
                )
            ).scalar_one()
        )
        by_id, _, forward_deps, reverse_req = _load_registry_graph(session)
        base = _build_catalog_item(
            mod, by_id=by_id, forward_deps=forward_deps, reverse_req=reverse_req
        )
        out = AdminModuleDetailOut(**base.model_dump(), active_tenant_count=active_count)
        session.commit()
        invalidate_system_catalog_cache()
        return out
    finally:
        clear_platform_admin_context(session)


def list_industries_admin(session: Session, *, admin: User) -> list[IndustryRegistryOut]:
    set_platform_admin_context(session, admin.id)
    try:
        inds = session.execute(select(Industry).order_by(Industry.name.asc())).scalars().all()
        defs = session.execute(
            select(IndustryModuleDefault.industry_id, ModuleRegistry.module_key)
            .join(ModuleRegistry, ModuleRegistry.id == IndustryModuleDefault.module_id)
            .where(IndustryModuleDefault.is_default.is_(True))
        ).all()
        keys_by_ind: dict[uuid.UUID, list[str]] = {}
        for iid, mk in defs:
            keys_by_ind.setdefault(iid, []).append(mk)
        return [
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
    finally:
        clear_platform_admin_context(session)


def _sync_industry_defaults(
    session: Session, *, industry: Industry, module_keys: list[str]
) -> list[str]:
    clean_keys = list(dict.fromkeys(k.strip().lower() for k in module_keys if k.strip()))
    mods = (
        session.execute(select(ModuleRegistry).where(ModuleRegistry.module_key.in_(clean_keys)))
        .scalars()
        .all()
        if clean_keys
        else []
    )
    found_keys = {m.module_key for m in mods}
    missing = [k for k in clean_keys if k not in found_keys]
    if missing:
        raise AppError(
            code="MODULE_NOT_FOUND",
            message=f"Unknown module keys: {', '.join(missing)}",
            status_code=400,
        )

    old_rows = (
        session.execute(
            select(IndustryModuleDefault).where(IndustryModuleDefault.industry_id == industry.id)
        )
        .scalars()
        .all()
    )
    for r in old_rows:
        session.delete(r)
    session.flush()

    for m in mods:
        session.add(
            IndustryModuleDefault(
                industry_id=industry.id,
                module_id=m.id,
                is_default=True,
                is_required=False,
            )
        )
    industry.default_modules = sorted(found_keys)
    session.flush()
    return sorted(found_keys)


def create_industry_admin(
    session: Session, *, admin: User, payload: AdminCreateIndustryRequest
) -> IndustryRegistryOut:
    set_platform_admin_context(session, admin.id)
    try:
        dup = session.execute(
            select(Industry).where(Industry.slug == payload.industry_key)
        ).scalar_one_or_none()
        if dup is not None:
            raise AppError(
                code="INDUSTRY_KEY_EXISTS",
                message=f"Industry key '{payload.industry_key}' already exists.",
                status_code=409,
            )
        ind = Industry(
            slug=payload.industry_key,
            name=payload.industry_name.strip(),
            description=payload.description.strip() if payload.description else None,
            is_active=payload.is_active,
            default_modules=[],
        )
        session.add(ind)
        session.flush()
        mapped_keys = _sync_industry_defaults(
            session, industry=ind, module_keys=payload.default_module_keys
        )
        session.refresh(ind)
        out = IndustryRegistryOut(
            id=ind.id,
            industry_key=ind.slug,
            industry_name=ind.name,
            description=ind.description,
            is_active=ind.is_active,
            default_module_keys=mapped_keys,
            created_at=ind.created_at,
            updated_at=ind.updated_at,
        )
        session.commit()
        invalidate_system_catalog_cache()
        return out
    finally:
        clear_platform_admin_context(session)


def update_industry_admin(
    session: Session,
    *,
    admin: User,
    industry_id: uuid.UUID,
    payload: AdminUpdateIndustryRequest,
) -> IndustryRegistryOut:
    set_platform_admin_context(session, admin.id)
    try:
        ind = session.get(Industry, industry_id)
        if ind is None:
            raise AppError(
                code="INDUSTRY_NOT_FOUND", message="Industry not found.", status_code=404
            )
        if payload.industry_name is not None:
            ind.name = payload.industry_name.strip()
        if payload.description is not None:
            ind.description = payload.description.strip()
        if payload.is_active is not None:
            ind.is_active = payload.is_active
        session.flush()

        if payload.default_module_keys is not None:
            mapped_keys = _sync_industry_defaults(
                session, industry=ind, module_keys=payload.default_module_keys
            )
        else:
            mapped_keys = sorted(
                session.execute(
                    select(ModuleRegistry.module_key)
                    .join(
                        IndustryModuleDefault,
                        IndustryModuleDefault.module_id == ModuleRegistry.id,
                    )
                    .where(
                        IndustryModuleDefault.industry_id == ind.id,
                        IndustryModuleDefault.is_default.is_(True),
                    )
                )
                .scalars()
                .all()
            )
        session.refresh(ind)
        out = IndustryRegistryOut(
            id=ind.id,
            industry_key=ind.slug,
            industry_name=ind.name,
            description=ind.description,
            is_active=ind.is_active,
            default_module_keys=mapped_keys,
            created_at=ind.created_at,
            updated_at=ind.updated_at,
        )
        session.commit()
        invalidate_system_catalog_cache()
        return out
    finally:
        clear_platform_admin_context(session)
