"""Centralized Industry Access Control Layer & Platform Lifecycle Service.

Every authenticated tenant/module request passes through this layer to verify:
1. Active user status and active tenant membership
2. Active tenant status
3. Tenant's active primary platform & global platform active flag
4. Explicit user platform access (rejects revoked/suspended)
5. Subscription status (rejects cancelled/expired/paused when subscribed)
6. Module eligibility mapped in platform_modules for that primary platform
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import status
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.auth.models import User, UserSession
from app.auth.security import create_access_token
from app.core.config import get_settings
from app.core.exceptions import AppError
from app.core.logging import get_logger
from app.database.redis import build_tenant_key, get_redis_client
from app.database.tenant_context import (
    set_platform_admin_context,
    set_tenant_context,
    set_user_context,
)
from app.modules.models import ModuleActivationHistory, ModuleRegistry, TenantModule
from app.platforms.catalog import INDUSTRY_SLUG_TO_PLATFORM_CODE, PROTECTED_INDUSTRY_ROUTES
from app.platforms.models import (
    IndustryPlatform,
    PlatformAccessAuditLog,
    PlatformChangeRequest,
    PlatformModule,
    TenantPlatformConfiguration,
    UserPlatformAccess,
)
from app.platforms.schemas import (
    PlatformAuditLogOut,
    PlatformChangeImpactOut,
    PlatformChangeRequestOut,
    PlatformContextOut,
    PlatformCreateRequest,
    PlatformModuleMappingOut,
    PlatformModulesBulkUpdateRequest,
    PlatformSummaryOut,
    PlatformUpdateRequest,
    SelectPlatformResponse,
    UserPlatformMembershipOut,
)
from app.subscriptions.models import TenantSubscription
from app.tenants.models import Tenant, TenantUser
from app.tenants.service import resolve_authorized_tenant

logger = get_logger("app.platforms.service")

_INACTIVE_SUBSCRIPTION_STATUSES = frozenset({"cancelled", "expired", "paused"})


def _utc_now() -> datetime:
    return datetime.now(tz=UTC)


def _to_platform_summary(p: IndustryPlatform) -> PlatformSummaryOut:
    return PlatformSummaryOut(
        id=p.id,
        platform_code=p.platform_code,
        platform_name=p.platform_name,
        description=p.description,
        icon=p.icon,
        industry_id=p.industry_id,
        dashboard_route=p.dashboard_route,
        theme_accent=p.theme_accent,
        is_active=p.is_active,
        sort_order=p.sort_order,
        configuration=p.configuration or {},
    )


def invalidate_tenant_platform_cache(tenant_id: uuid.UUID) -> None:
    """Clear cached platform and module context so changes take effect immediately."""
    try:
        r = get_redis_client()
        r.delete(build_tenant_key(tenant_id, "platform", "context"))
        ver_key = build_tenant_key(tenant_id, "modules", "version")
        old_ver = r.get(ver_key)
        r.incr(ver_key)
        if old_ver:
            r.delete(
                build_tenant_key(tenant_id, "modules", f"active_v{old_ver}"),
                build_tenant_key(tenant_id, "modules", f"nav_v{old_ver}"),
            )
    except Exception as exc:
        logger.warning("platform_cache_invalidate_skipped", exc_type=type(exc).__name__)


def record_platform_audit(
    session: Session,
    *,
    user_id: uuid.UUID | None,
    tenant_id: uuid.UUID | None,
    previous_platform_id: uuid.UUID | None = None,
    selected_platform_id: uuid.UUID | None = None,
    action: str,
    outcome: str = "allowed",
    reason: str | None = None,
    ip_address: str | None = None,
    device_info: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> None:
    """Append an immutable audit log entry for platform access/routing events."""
    session.add(
        PlatformAccessAuditLog(
            user_id=user_id,
            tenant_id=tenant_id,
            previous_platform_id=previous_platform_id,
            selected_platform_id=selected_platform_id,
            action=action[:64],
            outcome=outcome,
            reason=reason[:500] if reason else None,
            ip_address=ip_address[:64] if ip_address else None,
            device_info=device_info[:300] if device_info else None,
            metadata_json=metadata or {},
        )
    )


def list_public_platforms(session: Session) -> list[PlatformSummaryOut]:
    rows = session.scalars(
        select(IndustryPlatform)
        .where(IndustryPlatform.is_active.is_(True))
        .order_by(IndustryPlatform.sort_order, IndustryPlatform.platform_name)
    ).all()
    return [_to_platform_summary(p) for p in rows]


def get_primary_platform_for_tenant(
    session: Session,
    tenant_id: uuid.UUID,
) -> tuple[TenantPlatformConfiguration, IndustryPlatform]:
    """Return the active primary platform config & platform row, or raise fail-closed 403."""
    row = session.execute(
        select(TenantPlatformConfiguration, IndustryPlatform)
        .join(IndustryPlatform, IndustryPlatform.id == TenantPlatformConfiguration.platform_id)
        .where(
            TenantPlatformConfiguration.tenant_id == tenant_id,
            TenantPlatformConfiguration.is_primary.is_(True),
            TenantPlatformConfiguration.activation_status == "active",
        )
        .limit(1)
    ).first()
    if row is None:
        raise AppError(
            code="PLATFORM_NOT_CONFIGURED",
            message="No active primary industry platform is configured for this workspace.",
            status_code=status.HTTP_403_FORBIDDEN,
        )
    cfg, platform = row[0], row[1]
    if not platform.is_active:
        raise AppError(
            code="PLATFORM_DISABLED",
            message=f"The '{platform.platform_name}' platform is currently disabled.",
            status_code=status.HTTP_403_FORBIDDEN,
        )
    return cfg, platform


def get_allowed_module_keys_for_platform(session: Session, platform_id: uuid.UUID) -> set[str]:
    rows = (
        session.execute(
            select(ModuleRegistry.module_key)
            .join(PlatformModule, PlatformModule.module_id == ModuleRegistry.id)
            .where(
                PlatformModule.platform_id == platform_id,
                PlatformModule.is_enabled.is_(True),
                ModuleRegistry.is_active.is_(True),
            )
        )
        .scalars()
        .all()
    )
    return set(rows)


def check_subscription_allows_platform(session: Session, tenant_id: uuid.UUID) -> str | None:
    """Return latest subscription status, raising 402 if explicitly cancelled/expired/paused."""
    sub = session.execute(
        select(TenantSubscription)
        .where(TenantSubscription.tenant_id == tenant_id)
        .order_by(desc(TenantSubscription.current_period_end))
        .limit(1)
    ).scalar_one_or_none()
    if sub is None:
        return None
    if sub.status in _INACTIVE_SUBSCRIPTION_STATUSES:
        raise AppError(
            code="SUBSCRIPTION_INACTIVE",
            message=(
                f"Workspace subscription is '{sub.status}'. "
                "Renew your subscription to continue accessing this platform."
            ),
            status_code=status.HTTP_402_PAYMENT_REQUIRED,
        )
    return sub.status


def assert_user_platform_access(
    session: Session,
    *,
    user_id: uuid.UUID,
    tenant_id: uuid.UUID,
    platform_id: uuid.UUID,
) -> None:
    """Verify the user has explicit active access to this tenant's primary platform."""
    upa = session.execute(
        select(UserPlatformAccess).where(
            UserPlatformAccess.user_id == user_id,
            UserPlatformAccess.tenant_id == tenant_id,
            UserPlatformAccess.platform_id == platform_id,
        )
    ).scalar_one_or_none()
    if upa is None or upa.access_status != "active":
        state = upa.access_status if upa is not None else "missing"
        raise AppError(
            code="PLATFORM_ACCESS_DENIED",
            message=f"Platform access is {state} for this user and workspace.",
            status_code=status.HTTP_403_FORBIDDEN,
        )


def assert_module_allowed_for_platform(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    module_key: str,
    user_id: uuid.UUID | None = None,
) -> IndustryPlatform:
    """Enforce that ``module_key`` is permitted by the tenant's active primary platform."""
    _, platform = get_primary_platform_for_tenant(session, tenant_id)
    if user_id is not None:
        assert_user_platform_access(
            session, user_id=user_id, tenant_id=tenant_id, platform_id=platform.id
        )
    check_subscription_allows_platform(session, tenant_id)
    allowed = get_allowed_module_keys_for_platform(session, platform.id)
    if module_key not in allowed:
        raise AppError(
            code="PLATFORM_MODULE_FORBIDDEN",
            message=(
                f"Module '{module_key}' is not permitted under the "
                f"'{platform.platform_name}' platform."
            ),
            status_code=status.HTTP_403_FORBIDDEN,
        )
    return platform


def assert_platform_matches_any_module(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    module_keys: tuple[str, ...],
    user_id: uuid.UUID | None = None,
) -> IndustryPlatform:
    """Enforce that at least one module in ``module_keys`` belongs to the tenant's platform."""
    _, platform = get_primary_platform_for_tenant(session, tenant_id)
    if user_id is not None:
        assert_user_platform_access(
            session, user_id=user_id, tenant_id=tenant_id, platform_id=platform.id
        )
    check_subscription_allows_platform(session, tenant_id)
    allowed = get_allowed_module_keys_for_platform(session, platform.id)
    if not any(mk in allowed for mk in module_keys):
        raise AppError(
            code="PLATFORM_MODULE_FORBIDDEN",
            message=(
                f"This industry endpoint is restricted and not available under the "
                f"'{platform.platform_name}' platform."
            ),
            status_code=status.HTTP_403_FORBIDDEN,
        )
    return platform


def _compute_route_lists(
    platform: IndustryPlatform,
    allowed_module_keys: set[str],
    session: Session,
) -> tuple[list[str], list[str]]:
    """Compute allowed & blocked frontend routes strictly from permitted platform modules."""
    mod_routes = (
        session.execute(
            select(ModuleRegistry.route_path).where(
                ModuleRegistry.module_key.in_(allowed_module_keys),
                ModuleRegistry.is_active.is_(True),
                ModuleRegistry.route_path.is_not(None),
            )
        )
        .scalars()
        .all()
    )
    suite_routes = list((platform.configuration or {}).get("suite_routes", []))
    allowed_routes = sorted(
        {
            platform.dashboard_route,
            "/dashboard",
            "/settings/branding",
            "/settings/modules",
            "/settings/platform",
            "/onboarding/status",
            *suite_routes,
            *[r for r in mod_routes if r],
        }
    )
    blocked_industry: list[str] = []
    for prefix, mod_keys in PROTECTED_INDUSTRY_ROUTES.items():
        if not any(mk in allowed_module_keys for mk in mod_keys):
            blocked_industry.append(prefix)
    return allowed_routes, sorted(blocked_industry)


def list_user_platforms(session: Session, user_id: uuid.UUID) -> list[UserPlatformMembershipOut]:
    """Return ONLY active, authorized tenant memberships and their primary platforms."""
    from app.core.erp_deps import ROLE_ERP_PERMISSIONS

    set_user_context(session, user_id)
    memberships = session.execute(
        select(Tenant, TenantUser)
        .join(TenantUser, TenantUser.tenant_id == Tenant.id)
        .where(
            TenantUser.user_id == user_id,
            TenantUser.membership_status == "active",
            Tenant.status == "active",
        )
        .order_by(Tenant.tenant_name)
    ).all()

    results: list[UserPlatformMembershipOut] = []
    for tenant, membership in memberships:
        set_user_context(session, user_id)
        set_tenant_context(session, tenant.id)
        row = session.execute(
            select(TenantPlatformConfiguration, IndustryPlatform, UserPlatformAccess)
            .join(IndustryPlatform, IndustryPlatform.id == TenantPlatformConfiguration.platform_id)
            .join(
                UserPlatformAccess,
                (UserPlatformAccess.tenant_id == TenantPlatformConfiguration.tenant_id)
                & (UserPlatformAccess.platform_id == TenantPlatformConfiguration.platform_id)
                & (UserPlatformAccess.user_id == user_id),
            )
            .where(
                TenantPlatformConfiguration.tenant_id == tenant.id,
                TenantPlatformConfiguration.is_primary.is_(True),
                TenantPlatformConfiguration.activation_status == "active",
                IndustryPlatform.is_active.is_(True),
                UserPlatformAccess.access_status == "active",
            )
            .limit(1)
        ).first()
        if row is None:
            continue
        platform: IndustryPlatform = row[1]
        upa: UserPlatformAccess = row[2]
        perms = sorted(ROLE_ERP_PERMISSIONS.get(membership.membership_role, set()))
        results.append(
            UserPlatformMembershipOut(
                tenant_id=tenant.id,
                tenant_name=tenant.tenant_name,
                tenant_slug=tenant.tenant_slug,
                tenant_status=tenant.status,
                plan_tier=tenant.plan_tier,
                membership_role=membership.membership_role,
                access_status=upa.access_status,
                platform=_to_platform_summary(platform),
                permissions=perms,
            )
        )
    return results


def build_platform_context(
    session: Session,
    *,
    user_id: uuid.UUID,
    tenant_id: uuid.UUID,
) -> PlatformContextOut:
    """Resolve authoritative platform context for the active user + tenant."""
    from app.core.erp_deps import ROLE_ERP_PERMISSIONS

    tenant, membership = resolve_authorized_tenant(session, user_id=user_id, tenant_id=tenant_id)
    _, platform = get_primary_platform_for_tenant(session, tenant.id)
    assert_user_platform_access(
        session, user_id=user_id, tenant_id=tenant.id, platform_id=platform.id
    )
    sub_status = check_subscription_allows_platform(session, tenant.id)
    allowed_keys = get_allowed_module_keys_for_platform(session, platform.id)
    active_keys: list[str] = []
    if allowed_keys:
        active_keys = list(
            session.execute(
                select(ModuleRegistry.module_key)
                .join(TenantModule, TenantModule.module_id == ModuleRegistry.id)
                .where(
                    TenantModule.tenant_id == tenant.id,
                    TenantModule.status == "active",
                    ModuleRegistry.is_active.is_(True),
                    ModuleRegistry.module_key.in_(allowed_keys),
                )
            )
            .scalars()
            .all()
        )
    allowed_routes, blocked_routes = _compute_route_lists(platform, allowed_keys, session)
    perms = sorted(ROLE_ERP_PERMISSIONS.get(membership.membership_role, set()))
    return PlatformContextOut(
        tenant_id=tenant.id,
        tenant_name=tenant.tenant_name,
        tenant_slug=tenant.tenant_slug,
        tenant_status=tenant.status,
        plan_tier=tenant.plan_tier,
        membership_role=membership.membership_role,
        platform=_to_platform_summary(platform),
        allowed_module_keys=sorted(allowed_keys),
        active_module_keys=sorted(set(active_keys)),
        allowed_routes=allowed_routes,
        blocked_industry_routes=blocked_routes,
        permissions=perms,
        subscription_status=sub_status,
    )


def select_or_switch_platform(
    session: Session,
    *,
    user: User,
    user_session: UserSession,
    mfa_verified: bool,
    tenant_id: uuid.UUID,
    platform_id: uuid.UUID | None = None,
    platform_code: str | None = None,
    action: str = "platform_selected",
    ip_address: str | None = None,
    device_info: str | None = None,
) -> SelectPlatformResponse:
    """Server-side validated platform selection/switch bound to the current UserSession."""
    previous_platform_id = user_session.active_platform_id
    set_user_context(session, user.id)
    try:
        tenant, membership = resolve_authorized_tenant(
            session, user_id=user.id, tenant_id=tenant_id
        )
        _, platform = get_primary_platform_for_tenant(session, tenant.id)
        # Reject tampered client-supplied platform_id or platform_code immediately
        if platform_id is not None and platform_id != platform.id:
            record_platform_audit(
                session,
                user_id=user.id,
                tenant_id=tenant.id,
                previous_platform_id=previous_platform_id,
                selected_platform_id=platform_id,
                action=f"{action}_tampered_id",
                outcome="denied",
                reason="Client-supplied platform_id does not match tenant's primary platform.",
                ip_address=ip_address,
                device_info=device_info,
            )
            session.commit()
            raise AppError(
                code="PLATFORM_MISMATCH",
                message="Requested platform is not authorized for this business workspace.",
                status_code=status.HTTP_403_FORBIDDEN,
            )
        if platform_code is not None and platform_code.strip().lower() != platform.platform_code:
            record_platform_audit(
                session,
                user_id=user.id,
                tenant_id=tenant.id,
                previous_platform_id=previous_platform_id,
                selected_platform_id=None,
                action=f"{action}_tampered_code",
                outcome="denied",
                reason=f"Client-supplied platform_code '{platform_code}' rejected.",
                ip_address=ip_address,
                device_info=device_info,
            )
            session.commit()
            raise AppError(
                code="PLATFORM_MISMATCH",
                message="Requested platform is not authorized for this business workspace.",
                status_code=status.HTTP_403_FORBIDDEN,
            )
        assert_user_platform_access(
            session, user_id=user.id, tenant_id=tenant.id, platform_id=platform.id
        )
        check_subscription_allows_platform(session, tenant.id)
    except AppError as exc:
        if exc.code not in {"PLATFORM_MISMATCH"}:
            set_user_context(session, user.id)
            record_platform_audit(
                session,
                user_id=user.id,
                tenant_id=tenant_id,
                previous_platform_id=previous_platform_id,
                selected_platform_id=platform_id,
                action=f"{action}_denied",
                outcome="denied",
                reason=exc.message,
                ip_address=ip_address,
                device_info=device_info,
            )
            session.commit()
        raise

    # Update server-side session binding
    user_session.active_tenant_id = tenant.id
    user_session.active_platform_id = platform.id
    user_session.last_activity_at = _utc_now()
    record_platform_audit(
        session,
        user_id=user.id,
        tenant_id=tenant.id,
        previous_platform_id=previous_platform_id,
        selected_platform_id=platform.id,
        action=action,
        outcome="allowed",
        reason=f"Entered {platform.platform_name} as {membership.membership_role}",
        ip_address=ip_address,
        device_info=device_info,
    )
    context = build_platform_context(session, user_id=user.id, tenant_id=tenant.id)
    session.commit()
    invalidate_tenant_platform_cache(tenant.id)

    settings = get_settings()
    token, _ = create_access_token(
        user_id=user.id,
        session_identifier=user_session.session_identifier,
        active_tenant_id=tenant.id,
        mfa_verified=mfa_verified,
    )
    return SelectPlatformResponse(
        access_token=token,
        expires_in_seconds=settings.jwt_access_token_ttl_minutes * 60,
        context=context,
    )


def get_tenant_available_modules(
    session: Session,
    *,
    user_id: uuid.UUID,
    tenant_id: uuid.UUID,
) -> list[PlatformModuleMappingOut]:
    tenant, _ = resolve_authorized_tenant(session, user_id=user_id, tenant_id=tenant_id)
    _, platform = get_primary_platform_for_tenant(session, tenant.id)
    assert_user_platform_access(
        session, user_id=user_id, tenant_id=tenant.id, platform_id=platform.id
    )
    rows = session.execute(
        select(PlatformModule, ModuleRegistry, TenantModule.status)
        .join(ModuleRegistry, ModuleRegistry.id == PlatformModule.module_id)
        .outerjoin(
            TenantModule,
            (TenantModule.module_id == ModuleRegistry.id) & (TenantModule.tenant_id == tenant.id),
        )
        .where(
            PlatformModule.platform_id == platform.id,
            PlatformModule.is_enabled.is_(True),
            ModuleRegistry.is_active.is_(True),
        )
        .order_by(PlatformModule.sort_order, ModuleRegistry.module_name)
    ).all()
    return [
        PlatformModuleMappingOut(
            module_id=mod.id,
            module_key=mod.module_key,
            module_name=mod.module_name,
            category=mod.category,
            is_enabled=pm.is_enabled,
            is_shared=pm.is_shared,
            is_default=pm.is_default,
            sort_order=pm.sort_order,
            tenant_status=tm_status or "inactive",
            route_path=mod.route_path,
            min_plan_tier=mod.min_plan_tier,
        )
        for pm, mod, tm_status in rows
    ]


def assign_default_platform_for_tenant(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    owner_user_id: uuid.UUID,
    industry_slug: str | None = None,
    platform_code: str | None = None,
    actor_user_id: uuid.UUID | None = None,
) -> IndustryPlatform | None:
    """Bind primary platform & owner access during tenant onboarding activation."""
    target_code = platform_code or INDUSTRY_SLUG_TO_PLATFORM_CODE.get(
        industry_slug or "", "general_business_erp"
    )
    platform = session.scalar(
        select(IndustryPlatform).where(
            IndustryPlatform.platform_code == target_code,
            IndustryPlatform.is_active.is_(True),
        )
    )
    if platform is None:
        platform = session.scalar(
            select(IndustryPlatform).where(IndustryPlatform.platform_code == "general_business_erp")
        )
    if platform is None:
        return None
    existing_cfg = session.scalar(
        select(TenantPlatformConfiguration).where(
            TenantPlatformConfiguration.tenant_id == tenant_id,
            TenantPlatformConfiguration.is_primary.is_(True),
            TenantPlatformConfiguration.activation_status == "active",
        )
    )
    if existing_cfg is None:
        session.add(
            TenantPlatformConfiguration(
                tenant_id=tenant_id,
                platform_id=platform.id,
                is_primary=True,
                activation_status="active",
                activated_at=_utc_now(),
                activated_by=actor_user_id,
            )
        )
    else:
        platform = session.get(IndustryPlatform, existing_cfg.platform_id) or platform
    existing_access = session.scalar(
        select(UserPlatformAccess).where(
            UserPlatformAccess.user_id == owner_user_id,
            UserPlatformAccess.tenant_id == tenant_id,
            UserPlatformAccess.platform_id == platform.id,
        )
    )
    if existing_access is None:
        session.add(
            UserPlatformAccess(
                user_id=owner_user_id,
                tenant_id=tenant_id,
                platform_id=platform.id,
                access_status="active",
                assigned_by=actor_user_id,
            )
        )
    return platform


def assess_platform_change_impact(
    session: Session,
    *,
    tenant_id: uuid.UUID,
    target_platform_id: uuid.UUID,
) -> PlatformChangeImpactOut:
    _, current_platform = get_primary_platform_for_tenant(session, tenant_id)
    target = session.get(IndustryPlatform, target_platform_id)
    if target is None or not target.is_active:
        raise AppError(
            code="PLATFORM_NOT_FOUND",
            message="Target industry platform was not found or is disabled.",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    current_allowed = get_allowed_module_keys_for_platform(session, current_platform.id)
    target_allowed = get_allowed_module_keys_for_platform(session, target.id)
    active_tenant_mods = set(
        session.execute(
            select(ModuleRegistry.module_key)
            .join(TenantModule, TenantModule.module_id == ModuleRegistry.id)
            .where(TenantModule.tenant_id == tenant_id, TenantModule.status == "active")
        )
        .scalars()
        .all()
    )
    return PlatformChangeImpactOut(
        current_platform_code=current_platform.platform_code,
        target_platform_code=target.platform_code,
        preserved_shared_modules=sorted(current_allowed & target_allowed),
        incompatible_active_modules=sorted(active_tenant_mods - target_allowed),
        newly_available_modules=sorted(target_allowed - current_allowed),
        data_preservation_note=(
            "Existing business records and database rows are NEVER deleted during platform "
            "migration. Incompatible modules are deactivated and retained for audit/history."
        ),
    )


def create_platform_change_request(
    session: Session,
    *,
    user_id: uuid.UUID,
    tenant_id: uuid.UUID,
    target_platform_id: uuid.UUID,
    reason: str,
    owner_confirmed: bool,
) -> PlatformChangeRequestOut:
    tenant, membership = resolve_authorized_tenant(session, user_id=user_id, tenant_id=tenant_id)
    if membership.membership_role not in {"owner", "admin"}:
        raise AppError(
            code="PERMISSION_DENIED",
            message="Only workspace owners or admins can request a platform change.",
            status_code=status.HTTP_403_FORBIDDEN,
        )
    if not owner_confirmed:
        raise AppError(
            code="CONFIRMATION_REQUIRED",
            message="Explicit confirmation of data-impact summary is required.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    _, current_platform = get_primary_platform_for_tenant(session, tenant.id)
    if current_platform.id == target_platform_id:
        raise AppError(
            code="SAME_PLATFORM",
            message="Target platform is already the workspace's active primary platform.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    impact = assess_platform_change_impact(
        session, tenant_id=tenant.id, target_platform_id=target_platform_id
    )
    req = PlatformChangeRequest(
        tenant_id=tenant.id,
        requested_by=user_id,
        current_platform_id=current_platform.id,
        target_platform_id=target_platform_id,
        status="pending",
        reason=reason,
        data_impact_summary=impact.model_dump(),
        owner_confirmed=True,
    )
    session.add(req)
    record_platform_audit(
        session,
        user_id=user_id,
        tenant_id=tenant.id,
        previous_platform_id=current_platform.id,
        selected_platform_id=target_platform_id,
        action="platform_change_requested",
        outcome="requested",
        reason=reason,
        metadata={"incompatible_count": len(impact.incompatible_active_modules)},
    )
    session.flush()
    session.refresh(req)
    session.commit()
    return _to_change_request_out(req, current_platform.platform_code, impact.target_platform_code)


def _to_change_request_out(
    req: PlatformChangeRequest,
    current_code: str | None = None,
    target_code: str | None = None,
) -> PlatformChangeRequestOut:
    return PlatformChangeRequestOut(
        id=req.id,
        tenant_id=req.tenant_id,
        requested_by=req.requested_by,
        current_platform_id=req.current_platform_id,
        target_platform_id=req.target_platform_id,
        current_platform_code=current_code,
        target_platform_code=target_code,
        status=req.status,
        reason=req.reason,
        data_impact_summary=req.data_impact_summary or {},
        owner_confirmed=req.owner_confirmed,
        reviewed_by=req.reviewed_by,
        review_notes=req.review_notes,
        reviewed_at=req.reviewed_at,
        completed_at=req.completed_at,
        created_at=req.created_at,
    )


def review_platform_change_request(
    session: Session,
    *,
    admin_user_id: uuid.UUID,
    request_id: uuid.UUID,
    decision: str,
    review_notes: str,
) -> PlatformChangeRequestOut:
    """Super-admin controlled migration from one primary platform to another (preserves data)."""
    set_platform_admin_context(session, admin_user_id)
    req = session.get(PlatformChangeRequest, request_id)
    if req is None:
        raise AppError(
            code="CHANGE_REQUEST_NOT_FOUND",
            message="Platform change request not found.",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    if req.status != "pending":
        raise AppError(
            code="INVALID_STATE",
            message=f"Change request is already '{req.status}'.",
            status_code=status.HTTP_409_CONFLICT,
        )
    now = _utc_now()
    current_p = session.get(IndustryPlatform, req.current_platform_id)
    target_p = session.get(IndustryPlatform, req.target_platform_id)
    if decision == "reject":
        req.status = "rejected"
        req.reviewed_by = admin_user_id
        req.review_notes = review_notes
        req.reviewed_at = now
        record_platform_audit(
            session,
            user_id=admin_user_id,
            tenant_id=req.tenant_id,
            previous_platform_id=req.current_platform_id,
            selected_platform_id=req.target_platform_id,
            action="platform_change_rejected",
            outcome="rejected",
            reason=review_notes,
        )
        session.flush()
        session.refresh(req)
        session.commit()
        return _to_change_request_out(
            req,
            current_p.platform_code if current_p else None,
            target_p.platform_code if target_p else None,
        )

    if target_p is None or not target_p.is_active:
        raise AppError(
            code="PLATFORM_DISABLED",
            message="Target platform is no longer active.",
            status_code=status.HTTP_400_BAD_REQUEST,
        )
    # Archive current primary config (preserving row) and create new active primary config
    old_configs = session.scalars(
        select(TenantPlatformConfiguration).where(
            TenantPlatformConfiguration.tenant_id == req.tenant_id,
            TenantPlatformConfiguration.is_primary.is_(True),
            TenantPlatformConfiguration.activation_status == "active",
        )
    ).all()
    for cfg in old_configs:
        cfg.is_primary = False
        cfg.activation_status = "archived"
    session.flush()
    session.add(
        TenantPlatformConfiguration(
            tenant_id=req.tenant_id,
            platform_id=target_p.id,
            is_primary=True,
            activation_status="active",
            activated_at=now,
            activated_by=admin_user_id,
        )
    )
    # Migrate active tenant members' platform access records (do not delete old rows)
    active_members = (
        session.execute(
            select(TenantUser.user_id).where(
                TenantUser.tenant_id == req.tenant_id,
                TenantUser.membership_status == "active",
            )
        )
        .scalars()
        .all()
    )
    for uid in active_members:
        existing_upa = session.scalar(
            select(UserPlatformAccess).where(
                UserPlatformAccess.user_id == uid,
                UserPlatformAccess.tenant_id == req.tenant_id,
                UserPlatformAccess.platform_id == target_p.id,
            )
        )
        if existing_upa is None:
            session.add(
                UserPlatformAccess(
                    user_id=uid,
                    tenant_id=req.tenant_id,
                    platform_id=target_p.id,
                    access_status="active",
                    assigned_by=admin_user_id,
                )
            )
        else:
            existing_upa.access_status = "active"
    # Deactivate incompatible tenant_modules cleanly (NEVER delete historical data)
    target_allowed_keys = get_allowed_module_keys_for_platform(session, target_p.id)
    tms = session.execute(
        select(TenantModule, ModuleRegistry.module_key)
        .join(ModuleRegistry, ModuleRegistry.id == TenantModule.module_id)
        .where(TenantModule.tenant_id == req.tenant_id, TenantModule.status == "active")
    ).all()
    for tm, mkey in tms:
        if mkey not in target_allowed_keys:
            tm.status = "inactive"
            tm.deactivated_at = now
            session.add(
                ModuleActivationHistory(
                    tenant_id=req.tenant_id,
                    module_id=tm.module_id,
                    previous_status="active",
                    new_status="inactive",
                    performed_by=admin_user_id,
                    reason=f"Platform migrated to {target_p.platform_code}",
                )
            )
    req.status = "completed"
    req.reviewed_by = admin_user_id
    req.review_notes = review_notes
    req.reviewed_at = now
    req.completed_at = now
    record_platform_audit(
        session,
        user_id=admin_user_id,
        tenant_id=req.tenant_id,
        previous_platform_id=req.current_platform_id,
        selected_platform_id=target_p.id,
        action="platform_change_completed",
        outcome="approved",
        reason=review_notes or req.reason,
    )
    session.flush()
    session.refresh(req)
    session.commit()
    invalidate_tenant_platform_cache(req.tenant_id)
    return _to_change_request_out(
        req,
        current_p.platform_code if current_p else None,
        target_p.platform_code,
    )


def list_all_platforms_admin(
    session: Session, admin_user_id: uuid.UUID
) -> list[PlatformSummaryOut]:
    set_platform_admin_context(session, admin_user_id)
    rows = session.scalars(
        select(IndustryPlatform).order_by(
            IndustryPlatform.sort_order, IndustryPlatform.platform_name
        )
    ).all()
    return [_to_platform_summary(p) for p in rows]


def create_platform_admin(
    session: Session,
    *,
    admin_user_id: uuid.UUID,
    payload: PlatformCreateRequest,
) -> PlatformSummaryOut:
    set_platform_admin_context(session, admin_user_id)
    exists = session.scalar(
        select(IndustryPlatform.id).where(IndustryPlatform.platform_code == payload.platform_code)
    )
    if exists is not None:
        raise AppError(
            code="PLATFORM_EXISTS",
            message=f"Platform '{payload.platform_code}' already exists.",
            status_code=status.HTTP_409_CONFLICT,
        )
    p = IndustryPlatform(
        platform_code=payload.platform_code,
        platform_name=payload.platform_name,
        description=payload.description,
        icon=payload.icon,
        industry_id=payload.industry_id,
        dashboard_route=payload.dashboard_route,
        theme_accent=payload.theme_accent,
        is_active=payload.is_active,
        sort_order=payload.sort_order,
        configuration=payload.configuration,
    )
    session.add(p)
    session.flush()
    record_platform_audit(
        session,
        user_id=admin_user_id,
        tenant_id=None,
        selected_platform_id=p.id,
        action="admin_platform_created",
        outcome="allowed",
        reason=f"Created platform {p.platform_code}",
    )
    session.refresh(p)
    session.commit()
    return _to_platform_summary(p)


def update_platform_admin(
    session: Session,
    *,
    admin_user_id: uuid.UUID,
    platform_id: uuid.UUID,
    payload: PlatformUpdateRequest,
) -> PlatformSummaryOut:
    set_platform_admin_context(session, admin_user_id)
    p = session.get(IndustryPlatform, platform_id)
    if p is None:
        raise AppError(
            code="PLATFORM_NOT_FOUND",
            message="Platform not found.",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    for field in (
        "platform_name",
        "description",
        "icon",
        "industry_id",
        "dashboard_route",
        "theme_accent",
        "is_active",
        "sort_order",
        "configuration",
    ):
        val = getattr(payload, field)
        if val is not None:
            setattr(p, field, val)
    record_platform_audit(
        session,
        user_id=admin_user_id,
        tenant_id=None,
        selected_platform_id=p.id,
        action="admin_platform_updated",
        outcome="allowed",
        reason=f"Updated platform {p.platform_code}",
    )
    session.flush()
    session.refresh(p)
    tenant_ids = list(
        session.scalars(
            select(TenantPlatformConfiguration.tenant_id).where(
                TenantPlatformConfiguration.platform_id == p.id,
                TenantPlatformConfiguration.activation_status == "active",
            )
        ).all()
    )
    session.commit()
    for tid in tenant_ids:
        invalidate_tenant_platform_cache(tid)
    return _to_platform_summary(p)


def get_platform_modules_admin(
    session: Session,
    *,
    admin_user_id: uuid.UUID,
    platform_id: uuid.UUID,
) -> list[PlatformModuleMappingOut]:
    set_platform_admin_context(session, admin_user_id)
    p = session.get(IndustryPlatform, platform_id)
    if p is None:
        raise AppError(
            code="PLATFORM_NOT_FOUND",
            message="Platform not found.",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    rows = session.execute(
        select(ModuleRegistry, PlatformModule)
        .outerjoin(
            PlatformModule,
            (PlatformModule.module_id == ModuleRegistry.id)
            & (PlatformModule.platform_id == platform_id),
        )
        .order_by(ModuleRegistry.category, ModuleRegistry.sort_order, ModuleRegistry.module_key)
    ).all()
    return [
        PlatformModuleMappingOut(
            module_id=mod.id,
            module_key=mod.module_key,
            module_name=mod.module_name,
            category=mod.category,
            is_enabled=pm.is_enabled if pm is not None else False,
            is_shared=pm.is_shared if pm is not None else False,
            is_default=pm.is_default if pm is not None else False,
            sort_order=pm.sort_order if pm is not None else mod.sort_order,
            route_path=mod.route_path,
            min_plan_tier=mod.min_plan_tier,
        )
        for mod, pm in rows
    ]


def update_platform_modules_admin(
    session: Session,
    *,
    admin_user_id: uuid.UUID,
    platform_id: uuid.UUID,
    payload: PlatformModulesBulkUpdateRequest,
) -> list[PlatformModuleMappingOut]:
    set_platform_admin_context(session, admin_user_id)
    p = session.get(IndustryPlatform, platform_id)
    if p is None:
        raise AppError(
            code="PLATFORM_NOT_FOUND",
            message="Platform not found.",
            status_code=status.HTTP_404_NOT_FOUND,
        )
    existing = {
        pm.module_id: pm
        for pm in session.scalars(
            select(PlatformModule).where(PlatformModule.platform_id == platform_id)
        ).all()
    }
    for item in payload.modules:
        pm = existing.get(item.module_id)
        if pm is None:
            session.add(
                PlatformModule(
                    platform_id=platform_id,
                    module_id=item.module_id,
                    is_enabled=item.is_enabled,
                    is_shared=item.is_shared,
                    is_default=item.is_default,
                    sort_order=item.sort_order,
                    configuration={},
                )
            )
        else:
            pm.is_enabled = item.is_enabled
            pm.is_shared = item.is_shared
            pm.is_default = item.is_default
            pm.sort_order = item.sort_order
    record_platform_audit(
        session,
        user_id=admin_user_id,
        tenant_id=None,
        selected_platform_id=platform_id,
        action="admin_platform_modules_updated",
        outcome="allowed",
        reason=f"Updated {len(payload.modules)} module mappings for {p.platform_code}",
    )
    tenant_ids = list(
        session.scalars(
            select(TenantPlatformConfiguration.tenant_id).where(
                TenantPlatformConfiguration.platform_id == platform_id,
                TenantPlatformConfiguration.activation_status == "active",
            )
        ).all()
    )
    session.flush()
    session.commit()
    for tid in tenant_ids:
        invalidate_tenant_platform_cache(tid)
    return get_platform_modules_admin(session, admin_user_id=admin_user_id, platform_id=platform_id)


def list_platform_audit_logs_admin(
    session: Session,
    *,
    admin_user_id: uuid.UUID,
    limit: int = 100,
) -> list[PlatformAuditLogOut]:
    set_platform_admin_context(session, admin_user_id)
    rows = session.scalars(
        select(PlatformAccessAuditLog)
        .order_by(desc(PlatformAccessAuditLog.created_at))
        .limit(min(max(limit, 1), 500))
    ).all()
    return [
        PlatformAuditLogOut(
            id=r.id,
            user_id=r.user_id,
            tenant_id=r.tenant_id,
            previous_platform_id=r.previous_platform_id,
            selected_platform_id=r.selected_platform_id,
            action=r.action,
            outcome=r.outcome,
            reason=r.reason,
            ip_address=r.ip_address,
            device_info=r.device_info,
            metadata_json=r.metadata_json or {},
            created_at=r.created_at,
        )
        for r in rows
    ]


def list_change_requests_admin(
    session: Session,
    *,
    admin_user_id: uuid.UUID,
) -> list[PlatformChangeRequestOut]:
    set_platform_admin_context(session, admin_user_id)
    platforms = {p.id: p.platform_code for p in session.scalars(select(IndustryPlatform)).all()}
    rows = session.scalars(
        select(PlatformChangeRequest).order_by(desc(PlatformChangeRequest.created_at)).limit(200)
    ).all()
    return [
        _to_change_request_out(
            r,
            platforms.get(r.current_platform_id),
            platforms.get(r.target_platform_id),
        )
        for r in rows
    ]
