"""Aggregated API v1 router.

Domain routers are registered here sequentially starting in Phase 2.
"""

from __future__ import annotations

from fastapi import APIRouter

from app.api.v1 import (
    accounting,
    admin_modules,
    admin_onboarding,
    auth,
    bi,
    branding,
    crm,
    crm_phase9,
    crm_portal,
    dashboard,
    expenses,
    health,
    hr,
    industries,
    industries_a,
    industries_b,
    industries_c,
    inventory,
    invoices,
    meta,
    modules,
    onboarding,
    payroll,
    platforms,
    products,
    projects_dms_wf,
    purchases,
    reports,
    sales,
    scm,
    subscriptions,
    super_admin,
    tax,
    tenants,
    users,
)

api_v1_router = APIRouter()
api_v1_router.include_router(health.router)
api_v1_router.include_router(meta.router)
api_v1_router.include_router(auth.router)
api_v1_router.include_router(users.router)
api_v1_router.include_router(tenants.router)
api_v1_router.include_router(onboarding.router)
api_v1_router.include_router(admin_onboarding.router)
api_v1_router.include_router(branding.router)
api_v1_router.include_router(modules.router)
api_v1_router.include_router(industries.router)
api_v1_router.include_router(admin_modules.router)
api_v1_router.include_router(products.router)
api_v1_router.include_router(inventory.inv_router)
api_v1_router.include_router(inventory.wh_router)
api_v1_router.include_router(crm.cust_router)
api_v1_router.include_router(crm.supp_router)
api_v1_router.include_router(sales.sales_router)
api_v1_router.include_router(sales.quotes_router)
api_v1_router.include_router(sales.orders_router)
api_v1_router.include_router(purchases.router)
api_v1_router.include_router(expenses.router)
api_v1_router.include_router(dashboard.router)
api_v1_router.include_router(accounting.router)
api_v1_router.include_router(tax.router)
api_v1_router.include_router(invoices.router)
api_v1_router.include_router(reports.router)
api_v1_router.include_router(industries_a.retail_router)
api_v1_router.include_router(industries_a.restaurant_router)
api_v1_router.include_router(industries_b.edu_router)
api_v1_router.include_router(industries_b.hc_router)
api_v1_router.include_router(industries_b.mfg_router)
api_v1_router.include_router(industries_b.const_router)
api_v1_router.include_router(industries_c.hotel_router)
api_v1_router.include_router(industries_c.trans_router)
api_v1_router.include_router(industries_c.agri_router)
api_v1_router.include_router(industries_c.cons_router)
api_v1_router.include_router(hr.router)
api_v1_router.include_router(payroll.router)
api_v1_router.include_router(crm_phase9.router)
api_v1_router.include_router(crm_phase9.public_router)
api_v1_router.include_router(crm_portal.router)
api_v1_router.include_router(projects_dms_wf.pm_router)
api_v1_router.include_router(projects_dms_wf.dms_router)
api_v1_router.include_router(projects_dms_wf.collab_router)
api_v1_router.include_router(projects_dms_wf.wf_router)
api_v1_router.include_router(scm.router)
api_v1_router.include_router(scm.portal_router)
api_v1_router.include_router(bi.router)
api_v1_router.include_router(super_admin.router)
api_v1_router.include_router(subscriptions.router)
api_v1_router.include_router(subscriptions.webhook_router)
api_v1_router.include_router(platforms.router)
