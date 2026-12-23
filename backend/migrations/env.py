"""Alembic migration environment for Universal ERP SaaS.

Reads MIGRATION_DATABASE_URL (preferred) or DATABASE_URL from app.core.config so
credentials never live inside alembic.ini.
"""

from __future__ import annotations

from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

from app.accounting import models as _accounting_models  # noqa: F401 - register metadata models
from app.admin import models as _admin_models  # noqa: F401 - register metadata models
from app.audit import models as _audit_models  # noqa: F401 - register metadata models
from app.auth import models as _auth_models  # noqa: F401 - register metadata models
from app.bi import models as _bi_models  # noqa: F401 - register metadata models
from app.business import models as _business_models  # noqa: F401 - register metadata models
from app.core import documents_models as _doc_models  # noqa: F401 - register metadata models
from app.core.config import get_settings
from app.crm import engagement_models as _crm_eng_models  # noqa: F401 - register metadata models
from app.crm import models as _crm_models  # noqa: F401 - register metadata models
from app.database import models as _models  # noqa: F401 - register metadata models
from app.dms import models as _dms_models  # noqa: F401 - register metadata models
from app.database.base import Base
from app.expenses import models as _expenses_models  # noqa: F401 - register metadata models
from app.hr import models as _hr_models  # noqa: F401 - register metadata models
from app.industries import config as _ind_config  # noqa: F401 - register metadata models
from app.industries.agriculture import models as _agri_models  # noqa: F401
from app.industries.construction import models as _const_models  # noqa: F401
from app.industries.consultancy import models as _cons_models  # noqa: F401
from app.industries.education import models as _edu_models  # noqa: F401
from app.industries.healthcare import models as _hc_models  # noqa: F401
from app.industries.hotel import models as _hotel_models  # noqa: F401
from app.industries.manufacturing import models as _mfg_models  # noqa: F401
from app.industries.restaurant import models as _rest_models  # noqa: F401
from app.industries.retail import models as _retail_models  # noqa: F401
from app.industries.transport import models as _trans_models  # noqa: F401
from app.inventory import models as _inventory_models  # noqa: F401 - register metadata models
from app.invoicing import models as _invoicing_models  # noqa: F401 - register metadata models
from app.modules import models as _modules_models  # noqa: F401 - register metadata models
from app.payroll import models as _payroll_models  # noqa: F401 - register metadata models
from app.platforms import models as _platforms_models  # noqa: F401 - register metadata models
from app.projects import models as _projects_models  # noqa: F401 - register metadata models
from app.purchases import models as _purchases_models  # noqa: F401 - register metadata models
from app.sales import models as _sales_models  # noqa: F401 - register metadata models
from app.subscriptions import models as _sub_models  # noqa: F401 - register metadata models
from app.scm import models as _scm_models  # noqa: F401 - register metadata models
from app.taxation import models as _taxation_models  # noqa: F401 - register metadata models
from app.tenants import models as _tenant_models  # noqa: F401 - register metadata models
from app.workflows import models as _workflows_models  # noqa: F401 - register metadata models

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def _get_migration_url() -> str:
    # Allow programmatic override (e.g. from pytest/Testcontainers via config attribute)
    explicit_url = config.get_main_option("sqlalchemy.url")
    if explicit_url and not explicit_url.startswith("driver://"):
        return explicit_url
    settings = get_settings()
    if settings.migration_database_url is not None:
        return settings.migration_database_url.get_secret_value()
    return settings.database_url.get_secret_value()


def run_migrations_offline() -> None:
    url = _get_migration_url()
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
        compare_server_default=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    section = config.get_section(config.config_ini_section, {})
    section["sqlalchemy.url"] = _get_migration_url()
    connectable = engine_from_config(
        section,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )
    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
            compare_server_default=True,
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
