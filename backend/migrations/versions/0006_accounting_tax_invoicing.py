"""Phase 6 double-entry accounting, AR/AP, banking, tax engine, invoicing & fixed assets.

Revision ID: 0006_accounting_tax_invoicing
Revises: 0005_core_erp_operations
Create Date: 2026-12-22 19:00:00+00:00
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0006_accounting_tax_invoicing"
down_revision: str | Sequence[str] | None = "0005_core_erp_operations"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_MUTABLE_RLS_TABLES = (
    "account_groups",
    "chart_of_accounts",
    "fiscal_years",
    "accounting_periods",
    "journal_entries",
    "journal_lines",
    "account_balances",
    "financial_closing_records",
    "bank_accounts",
    "cash_accounts",
    "bank_reconciliations",
    "bank_transactions",
    "customer_payments",
    "supplier_bills",
    "supplier_payments",
    "payment_allocations",
    "asset_categories",
    "fixed_assets",
    "depreciation_entries",
    "tax_categories",
    "tax_rates",
    "invoice_sequences",
    "invoice_templates",
    "customer_invoices",
    "customer_invoice_items",
    "credit_notes",
    "debit_notes",
)

_APPEND_ONLY_RLS_TABLES = (
    "accounting_audit_logs",
    "tax_transactions",
)

_ALL_TABLES = (*_MUTABLE_RLS_TABLES, *_APPEND_ONLY_RLS_TABLES)

_ROUTE_UPDATES = (
    ("accounting", "/accounting", "/modules/accounting"),
    ("invoicing", "/invoices", "/modules/invoicing"),
    ("tax_config", "/tax", "/modules/tax-config"),
    ("reports", "/reports", "/modules/reports"),
)


def upgrade() -> None:
    # 1. Core double-entry accounting
    op.create_table(
        "account_groups",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("account_type", sa.String(length=24), nullable=False),
        sa.Column("parent_id", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("account_type IN ('asset', 'liability', 'equity', 'revenue', 'expense')", name="ck_acc_groups_type"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["parent_id"], ["account_groups.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("tenant_id", "code", name="uq_acc_groups_tenant_code"),
    )
    op.create_index("ix_account_groups_tenant_id", "account_groups", ["tenant_id"])

    op.create_table(
        "chart_of_accounts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("account_type", sa.String(length=24), nullable=False),
        sa.Column("normal_balance", sa.String(length=12), nullable=False),
        sa.Column("group_id", sa.Uuid(), nullable=True),
        sa.Column("parent_id", sa.Uuid(), nullable=True),
        sa.Column("description", sa.String(length=300), nullable=True),
        sa.Column("opening_balance", sa.Numeric(precision=19, scale=4), server_default="0", nullable=False),
        sa.Column("is_control_account", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("is_system", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("account_type IN ('asset', 'liability', 'equity', 'revenue', 'expense')", name="ck_coa_account_type"),
        sa.CheckConstraint("normal_balance IN ('debit', 'credit')", name="ck_coa_normal_balance"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["group_id"], ["account_groups.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["parent_id"], ["chart_of_accounts.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("tenant_id", "code", name="uq_coa_tenant_code"),
    )
    op.create_index("ix_chart_of_accounts_tenant_id", "chart_of_accounts", ["tenant_id"])

    op.create_table(
        "fiscal_years",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=64), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("is_current", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("status", sa.String(length=24), server_default="open", nullable=False),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("status IN ('open', 'closed', 'locked')", name="ck_fy_status"),
        sa.CheckConstraint("end_date >= start_date", name="ck_fy_date_range"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("tenant_id", "name", name="uq_fiscal_years_tenant_name"),
    )
    op.create_index("ix_fiscal_years_tenant_id", "fiscal_years", ["tenant_id"])

    op.create_table(
        "accounting_periods",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("fiscal_year_id", sa.Uuid(), nullable=False),
        sa.Column("period_number", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=64), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("status", sa.String(length=24), server_default="open", nullable=False),
        sa.CheckConstraint("status IN ('open', 'closed', 'locked')", name="ck_acc_period_status"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["fiscal_year_id"], ["fiscal_years.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("tenant_id", "fiscal_year_id", "period_number", name="uq_acc_period_fy_num"),
    )
    op.create_index("ix_accounting_periods_tenant_id", "accounting_periods", ["tenant_id"])
    op.create_index("ix_accounting_periods_fy", "accounting_periods", ["fiscal_year_id"])

    op.create_table(
        "journal_entries",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("journal_number", sa.String(length=64), nullable=False),
        sa.Column("entry_date", sa.Date(), nullable=False),
        sa.Column("fiscal_year_id", sa.Uuid(), nullable=True),
        sa.Column("period_id", sa.Uuid(), nullable=True),
        sa.Column("reference_number", sa.String(length=80), nullable=True),
        sa.Column("description", sa.String(length=400), nullable=False),
        sa.Column("source_module", sa.String(length=48), server_default="manual", nullable=False),
        sa.Column("source_id", sa.String(length=80), nullable=True),
        sa.Column("idempotency_key", sa.String(length=160), nullable=True),
        sa.Column("total_debit", sa.Numeric(precision=19, scale=4), server_default="0", nullable=False),
        sa.Column("total_credit", sa.Numeric(precision=19, scale=4), server_default="0", nullable=False),
        sa.Column("status", sa.String(length=24), server_default="draft", nullable=False),
        sa.Column("reversal_of_id", sa.Uuid(), nullable=True),
        sa.Column("reversed_by_id", sa.Uuid(), nullable=True),
        sa.Column("is_recurring", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("recurring_frequency", sa.String(length=24), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("approved_by", sa.Uuid(), nullable=True),
        sa.Column("posted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("status IN ('draft', 'posted', 'reversed')", name="ck_journal_status"),
        sa.CheckConstraint(
            "status = 'draft' OR (total_debit = total_credit AND total_debit > 0)",
            name="ck_journal_posted_balanced",
        ),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["fiscal_year_id"], ["fiscal_years.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["period_id"], ["accounting_periods.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["approved_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("tenant_id", "journal_number", name="uq_journal_tenant_num"),
        sa.UniqueConstraint("tenant_id", "idempotency_key", name="uq_journal_tenant_idem"),
    )
    op.create_index("ix_journal_entries_tenant_id", "journal_entries", ["tenant_id"])
    op.create_index("ix_journal_tenant_date", "journal_entries", ["tenant_id", "entry_date"])
    op.create_index("ix_journal_tenant_source", "journal_entries", ["tenant_id", "source_module", "source_id"])

    op.create_table(
        "journal_lines",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("journal_entry_id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("debit", sa.Numeric(precision=19, scale=4), server_default="0", nullable=False),
        sa.Column("credit", sa.Numeric(precision=19, scale=4), server_default="0", nullable=False),
        sa.Column("description", sa.String(length=300), nullable=True),
        sa.Column("customer_id", sa.Uuid(), nullable=True),
        sa.Column("supplier_id", sa.Uuid(), nullable=True),
        sa.Column("cost_centre", sa.String(length=64), nullable=True),
        sa.CheckConstraint("debit >= 0 AND credit >= 0", name="ck_jline_non_negative"),
        sa.CheckConstraint("NOT (debit > 0 AND credit > 0)", name="ck_jline_single_side"),
        sa.CheckConstraint("debit > 0 OR credit > 0", name="ck_jline_non_zero"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["journal_entry_id"], ["journal_entries.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["account_id"], ["chart_of_accounts.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["customer_id"], ["customers.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["supplier_id"], ["suppliers.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_journal_lines_tenant_id", "journal_lines", ["tenant_id"])
    op.create_index("ix_journal_lines_je_id", "journal_lines", ["journal_entry_id"])
    op.create_index("ix_journal_lines_tenant_acc", "journal_lines", ["tenant_id", "account_id"])

    op.create_table(
        "account_balances",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("fiscal_year_id", sa.Uuid(), nullable=True),
        sa.Column("period_id", sa.Uuid(), nullable=True),
        sa.Column("debit_total", sa.Numeric(precision=19, scale=4), server_default="0", nullable=False),
        sa.Column("credit_total", sa.Numeric(precision=19, scale=4), server_default="0", nullable=False),
        sa.Column("closing_balance", sa.Numeric(precision=19, scale=4), server_default="0", nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["account_id"], ["chart_of_accounts.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["fiscal_year_id"], ["fiscal_years.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["period_id"], ["accounting_periods.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.execute(
        "ALTER TABLE account_balances ADD CONSTRAINT uq_account_balance_key "
        "UNIQUE NULLS NOT DISTINCT (tenant_id, account_id, fiscal_year_id, period_id);"
    )
    op.create_index("ix_account_balances_tenant_id", "account_balances", ["tenant_id"])

    op.create_table(
        "accounting_audit_logs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("actor_user_id", sa.Uuid(), nullable=True),
        sa.Column("action", sa.String(length=80), nullable=False),
        sa.Column("resource_type", sa.String(length=48), nullable=False),
        sa.Column("resource_id", sa.String(length=80), nullable=False),
        sa.Column("details", postgresql.JSONB(), server_default="{}", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["actor_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_accounting_audit_logs_tenant_id", "accounting_audit_logs", ["tenant_id"])

    op.create_table(
        "financial_closing_records",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("fiscal_year_id", sa.Uuid(), nullable=False),
        sa.Column("closing_journal_id", sa.Uuid(), nullable=True),
        sa.Column("net_income", sa.Numeric(precision=19, scale=4), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("closed_by", sa.Uuid(), nullable=True),
        sa.Column("closed_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["fiscal_year_id"], ["fiscal_years.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["closing_journal_id"], ["journal_entries.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["closed_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_fin_closing_tenant_id", "financial_closing_records", ["tenant_id"])

    # 2. Banking & Cash
    op.create_table(
        "bank_accounts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("account_code", sa.String(length=32), nullable=False),
        sa.Column("bank_name", sa.String(length=160), nullable=False),
        sa.Column("account_name", sa.String(length=160), nullable=False),
        sa.Column("account_number_masked", sa.String(length=64), nullable=True),
        sa.Column("currency", sa.String(length=3), server_default="NPR", nullable=False),
        sa.Column("coa_account_id", sa.Uuid(), nullable=True),
        sa.Column("opening_balance", sa.Numeric(precision=19, scale=4), server_default="0", nullable=False),
        sa.Column("current_balance", sa.Numeric(precision=19, scale=4), server_default="0", nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["coa_account_id"], ["chart_of_accounts.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("tenant_id", "account_code", name="uq_bank_acc_tenant_code"),
    )
    op.create_index("ix_bank_accounts_tenant_id", "bank_accounts", ["tenant_id"])

    op.create_table(
        "cash_accounts",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("account_code", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("currency", sa.String(length=3), server_default="NPR", nullable=False),
        sa.Column("coa_account_id", sa.Uuid(), nullable=True),
        sa.Column("opening_balance", sa.Numeric(precision=19, scale=4), server_default="0", nullable=False),
        sa.Column("current_balance", sa.Numeric(precision=19, scale=4), server_default="0", nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default="true", nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["coa_account_id"], ["chart_of_accounts.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("tenant_id", "account_code", name="uq_cash_acc_tenant_code"),
    )
    op.create_index("ix_cash_accounts_tenant_id", "cash_accounts", ["tenant_id"])

    op.create_table(
        "bank_reconciliations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("bank_account_id", sa.Uuid(), nullable=False),
        sa.Column("statement_date", sa.Date(), nullable=False),
        sa.Column("statement_ending_balance", sa.Numeric(precision=19, scale=4), nullable=False),
        sa.Column("book_balance", sa.Numeric(precision=19, scale=4), nullable=False),
        sa.Column("difference", sa.Numeric(precision=19, scale=4), nullable=False),
        sa.Column("matched_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("unmatched_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("status", sa.String(length=24), server_default="in_progress", nullable=False),
        sa.Column("completed_by", sa.Uuid(), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("status IN ('in_progress', 'completed')", name="ck_bank_rec_status"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["bank_account_id"], ["bank_accounts.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["completed_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_bank_rec_tenant_id", "bank_reconciliations", ["tenant_id"])
    op.create_index("ix_bank_rec_bank_acc", "bank_reconciliations", ["bank_account_id"])

    op.create_table(
        "bank_transactions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("bank_account_id", sa.Uuid(), nullable=False),
        sa.Column("tx_date", sa.Date(), nullable=False),
        sa.Column("description", sa.String(length=300), nullable=False),
        sa.Column("reference", sa.String(length=120), nullable=True),
        sa.Column("tx_type", sa.String(length=32), nullable=False),
        sa.Column("amount", sa.Numeric(precision=19, scale=4), nullable=False),
        sa.Column("is_reconciled", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("matched_journal_id", sa.Uuid(), nullable=True),
        sa.Column("reconciliation_id", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint(
            "tx_type IN ('deposit', 'withdrawal', 'transfer_in', 'transfer_out', 'statement_import')",
            name="ck_bank_tx_type",
        ),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["bank_account_id"], ["bank_accounts.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["matched_journal_id"], ["journal_entries.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["reconciliation_id"], ["bank_reconciliations.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_bank_tx_tenant_id", "bank_transactions", ["tenant_id"])
    op.create_index("ix_bank_tx_bank_acc", "bank_transactions", ["bank_account_id"])

    # 3. Tax Engine
    op.create_table(
        "tax_categories",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(length=40), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("tax_treatment", sa.String(length=24), server_default="taxable", nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("tax_treatment IN ('taxable', 'exempt', 'zero_rated')", name="ck_tax_cat_treatment"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("tenant_id", "code", name="uq_tax_cat_tenant_code"),
    )
    op.create_index("ix_tax_categories_tenant_id", "tax_categories", ["tenant_id"])

    op.create_table(
        "tax_rates",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("category_id", sa.Uuid(), nullable=False),
        sa.Column("country_iso", sa.String(length=2), server_default="NP", nullable=False),
        sa.Column("label", sa.String(length=120), nullable=False),
        sa.Column("rate_percent", sa.Numeric(precision=7, scale=4), nullable=False),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("effective_to", sa.Date(), nullable=True),
        sa.Column("is_recoverable", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("rate_percent >= 0 AND rate_percent <= 100", name="ck_tax_rate_range"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["category_id"], ["tax_categories.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_tax_rates_tenant_id", "tax_rates", ["tenant_id"])
    op.create_index("ix_tax_rates_effective", "tax_rates", ["tenant_id", "category_id", "effective_from"])

    op.create_table(
        "tax_transactions",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("tax_type", sa.String(length=24), nullable=False),
        sa.Column("source_type", sa.String(length=48), nullable=False),
        sa.Column("source_id", sa.String(length=80), nullable=False),
        sa.Column("tx_date", sa.Date(), nullable=False),
        sa.Column("tax_category_code", sa.String(length=40), nullable=False),
        sa.Column("rate_percent_snapshot", sa.Numeric(precision=7, scale=4), nullable=False),
        sa.Column("taxable_amount", sa.Numeric(precision=19, scale=4), nullable=False),
        sa.Column("tax_amount", sa.Numeric(precision=19, scale=4), nullable=False),
        sa.Column("is_recoverable", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("journal_entry_id", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("tax_type IN ('sales', 'purchase', 'expense', 'adjustment')", name="ck_tax_tx_type"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["journal_entry_id"], ["journal_entries.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_tax_transactions_tenant_id", "tax_transactions", ["tenant_id"])
    op.create_index("ix_tax_tx_tenant_date", "tax_transactions", ["tenant_id", "tx_date"])

    # 4. Invoicing & AR/AP
    op.create_table(
        "invoice_sequences",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("prefix", sa.String(length=24), nullable=False),
        sa.Column("fiscal_year", sa.String(length=40), nullable=False),
        sa.Column("last_number", sa.Integer(), server_default="0", nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("tenant_id", "prefix", "fiscal_year", name="uq_inv_seq_tenant_pfx_fy"),
    )
    op.create_index("ix_invoice_sequences_tenant_id", "invoice_sequences", ["tenant_id"])

    op.create_table(
        "invoice_templates",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("paper_size", sa.String(length=24), server_default="a4", nullable=False),
        sa.Column("show_logo", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("show_pan_vat", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("show_bank_details", sa.Boolean(), server_default="true", nullable=False),
        sa.Column("footer_text", sa.String(length=500), nullable=True),
        sa.Column("is_default", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("paper_size IN ('a4', 'a5', 'thermal_58', 'thermal_80')", name="ck_inv_tpl_paper"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_invoice_templates_tenant_id", "invoice_templates", ["tenant_id"])

    op.create_table(
        "customer_invoices",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("invoice_number", sa.String(length=64), nullable=False),
        sa.Column("invoice_type", sa.String(length=32), server_default="tax_invoice", nullable=False),
        sa.Column("customer_id", sa.Uuid(), nullable=False),
        sa.Column("sales_document_id", sa.Uuid(), nullable=True),
        sa.Column("template_id", sa.Uuid(), nullable=True),
        sa.Column("issue_date", sa.Date(), nullable=False),
        sa.Column("due_date", sa.Date(), nullable=False),
        sa.Column("currency", sa.String(length=3), server_default="NPR", nullable=False),
        sa.Column("tax_inclusive", sa.Boolean(), server_default="false", nullable=False),
        sa.Column("subtotal", sa.Numeric(precision=19, scale=4), server_default="0", nullable=False),
        sa.Column("discount_total", sa.Numeric(precision=19, scale=4), server_default="0", nullable=False),
        sa.Column("taxable_amount", sa.Numeric(precision=19, scale=4), server_default="0", nullable=False),
        sa.Column("tax_total", sa.Numeric(precision=19, scale=4), server_default="0", nullable=False),
        sa.Column("grand_total", sa.Numeric(precision=19, scale=4), server_default="0", nullable=False),
        sa.Column("paid_amount", sa.Numeric(precision=19, scale=4), server_default="0", nullable=False),
        sa.Column("balance_due", sa.Numeric(precision=19, scale=4), server_default="0", nullable=False),
        sa.Column("status", sa.String(length=24), server_default="draft", nullable=False),
        sa.Column("payment_terms", sa.String(length=200), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("share_token_hash", sa.String(length=64), nullable=True),
        sa.Column("business_snapshot", postgresql.JSONB(), server_default="{}", nullable=False),
        sa.Column("customer_snapshot", postgresql.JSONB(), server_default="{}", nullable=False),
        sa.Column("journal_entry_id", sa.Uuid(), nullable=True),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("invoice_type IN ('sales_invoice', 'tax_invoice', 'proforma_invoice')", name="ck_cust_inv_type"),
        sa.CheckConstraint("status IN ('draft', 'issued', 'partially_paid', 'paid', 'cancelled')", name="ck_cust_inv_status"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["customer_id"], ["customers.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["sales_document_id"], ["sales_documents.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["template_id"], ["invoice_templates.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["journal_entry_id"], ["journal_entries.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("tenant_id", "invoice_number", name="uq_cust_inv_tenant_num"),
    )
    op.create_index("ix_customer_invoices_tenant_id", "customer_invoices", ["tenant_id"])
    op.create_index("ix_cust_inv_tenant_due", "customer_invoices", ["tenant_id", "due_date", "status"])
    op.create_index("ix_cust_inv_share_hash", "customer_invoices", ["share_token_hash"])

    op.create_table(
        "customer_invoice_items",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("invoice_id", sa.Uuid(), nullable=False),
        sa.Column("product_id", sa.Uuid(), nullable=True),
        sa.Column("description", sa.String(length=250), nullable=False),
        sa.Column("sku", sa.String(length=64), nullable=True),
        sa.Column("unit_label", sa.String(length=24), nullable=True),
        sa.Column("quantity", sa.Numeric(precision=19, scale=4), nullable=False),
        sa.Column("unit_price", sa.Numeric(precision=19, scale=4), nullable=False),
        sa.Column("discount_amount", sa.Numeric(precision=19, scale=4), server_default="0", nullable=False),
        sa.Column("tax_category_code", sa.String(length=40), nullable=True),
        sa.Column("tax_rate", sa.Numeric(precision=7, scale=4), server_default="0", nullable=False),
        sa.Column("tax_amount", sa.Numeric(precision=19, scale=4), server_default="0", nullable=False),
        sa.Column("line_total", sa.Numeric(precision=19, scale=4), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["invoice_id"], ["customer_invoices.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["product_id"], ["products.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_cust_inv_items_tenant_id", "customer_invoice_items", ["tenant_id"])
    op.create_index("ix_cust_inv_items_inv_id", "customer_invoice_items", ["invoice_id"])

    op.create_table(
        "credit_notes",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("note_number", sa.String(length=64), nullable=False),
        sa.Column("invoice_id", sa.Uuid(), nullable=False),
        sa.Column("customer_id", sa.Uuid(), nullable=False),
        sa.Column("issue_date", sa.Date(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("taxable_amount", sa.Numeric(precision=19, scale=4), nullable=False),
        sa.Column("tax_total", sa.Numeric(precision=19, scale=4), server_default="0", nullable=False),
        sa.Column("total_amount", sa.Numeric(precision=19, scale=4), nullable=False),
        sa.Column("status", sa.String(length=24), server_default="issued", nullable=False),
        sa.Column("journal_entry_id", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["invoice_id"], ["customer_invoices.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["customer_id"], ["customers.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["journal_entry_id"], ["journal_entries.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("tenant_id", "note_number", name="uq_credit_notes_tenant_num"),
    )
    op.create_index("ix_credit_notes_tenant_id", "credit_notes", ["tenant_id"])

    op.create_table(
        "debit_notes",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("note_number", sa.String(length=64), nullable=False),
        sa.Column("invoice_id", sa.Uuid(), nullable=False),
        sa.Column("customer_id", sa.Uuid(), nullable=False),
        sa.Column("issue_date", sa.Date(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("taxable_amount", sa.Numeric(precision=19, scale=4), nullable=False),
        sa.Column("tax_total", sa.Numeric(precision=19, scale=4), server_default="0", nullable=False),
        sa.Column("total_amount", sa.Numeric(precision=19, scale=4), nullable=False),
        sa.Column("status", sa.String(length=24), server_default="issued", nullable=False),
        sa.Column("journal_entry_id", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["invoice_id"], ["customer_invoices.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["customer_id"], ["customers.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["journal_entry_id"], ["journal_entries.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("tenant_id", "note_number", name="uq_debit_notes_tenant_num"),
    )
    op.create_index("ix_debit_notes_tenant_id", "debit_notes", ["tenant_id"])

    op.create_table(
        "customer_payments",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("payment_number", sa.String(length=64), nullable=False),
        sa.Column("customer_id", sa.Uuid(), nullable=False),
        sa.Column("bank_account_id", sa.Uuid(), nullable=True),
        sa.Column("cash_account_id", sa.Uuid(), nullable=True),
        sa.Column("payment_date", sa.Date(), nullable=False),
        sa.Column("amount", sa.Numeric(precision=19, scale=4), nullable=False),
        sa.Column("unallocated_amount", sa.Numeric(precision=19, scale=4), server_default="0", nullable=False),
        sa.Column("payment_method", sa.String(length=40), server_default="cash", nullable=False),
        sa.Column("reference", sa.String(length=120), nullable=True),
        sa.Column("status", sa.String(length=24), server_default="posted", nullable=False),
        sa.Column("journal_entry_id", sa.Uuid(), nullable=True),
        sa.Column("idempotency_key", sa.String(length=120), nullable=True),
        sa.Column("recorded_by", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("status IN ('posted', 'reversed')", name="ck_cust_pay_status"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["customer_id"], ["customers.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["bank_account_id"], ["bank_accounts.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["cash_account_id"], ["cash_accounts.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["journal_entry_id"], ["journal_entries.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["recorded_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("tenant_id", "payment_number", name="uq_cust_pay_tenant_num"),
        sa.UniqueConstraint("tenant_id", "idempotency_key", name="uq_cust_pay_tenant_idem"),
    )
    op.create_index("ix_customer_payments_tenant_id", "customer_payments", ["tenant_id"])

    op.create_table(
        "supplier_bills",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("bill_number", sa.String(length=64), nullable=False),
        sa.Column("supplier_id", sa.Uuid(), nullable=False),
        sa.Column("purchase_document_id", sa.Uuid(), nullable=True),
        sa.Column("bill_date", sa.Date(), nullable=False),
        sa.Column("due_date", sa.Date(), nullable=True),
        sa.Column("subtotal", sa.Numeric(precision=19, scale=4), server_default="0", nullable=False),
        sa.Column("tax_total", sa.Numeric(precision=19, scale=4), server_default="0", nullable=False),
        sa.Column("grand_total", sa.Numeric(precision=19, scale=4), server_default="0", nullable=False),
        sa.Column("paid_amount", sa.Numeric(precision=19, scale=4), server_default="0", nullable=False),
        sa.Column("balance_due", sa.Numeric(precision=19, scale=4), server_default="0", nullable=False),
        sa.Column("status", sa.String(length=24), server_default="draft", nullable=False),
        sa.Column("journal_entry_id", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("status IN ('draft', 'posted', 'partially_paid', 'paid', 'cancelled')", name="ck_supp_bill_status"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["supplier_id"], ["suppliers.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["purchase_document_id"], ["purchase_documents.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["journal_entry_id"], ["journal_entries.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("tenant_id", "bill_number", name="uq_supp_bills_tenant_num"),
    )
    op.create_index("ix_supplier_bills_tenant_id", "supplier_bills", ["tenant_id"])

    op.create_table(
        "supplier_payments",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("payment_number", sa.String(length=64), nullable=False),
        sa.Column("supplier_id", sa.Uuid(), nullable=False),
        sa.Column("bank_account_id", sa.Uuid(), nullable=True),
        sa.Column("cash_account_id", sa.Uuid(), nullable=True),
        sa.Column("payment_date", sa.Date(), nullable=False),
        sa.Column("amount", sa.Numeric(precision=19, scale=4), nullable=False),
        sa.Column("unallocated_amount", sa.Numeric(precision=19, scale=4), server_default="0", nullable=False),
        sa.Column("payment_method", sa.String(length=40), server_default="bank_transfer", nullable=False),
        sa.Column("reference", sa.String(length=120), nullable=True),
        sa.Column("status", sa.String(length=24), server_default="posted", nullable=False),
        sa.Column("journal_entry_id", sa.Uuid(), nullable=True),
        sa.Column("idempotency_key", sa.String(length=120), nullable=True),
        sa.Column("recorded_by", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("status IN ('posted', 'reversed')", name="ck_supp_pay_status"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["supplier_id"], ["suppliers.id"], ondelete="RESTRICT"),
        sa.ForeignKeyConstraint(["bank_account_id"], ["bank_accounts.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["cash_account_id"], ["cash_accounts.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["journal_entry_id"], ["journal_entries.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["recorded_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("tenant_id", "payment_number", name="uq_supp_pay_tenant_num"),
        sa.UniqueConstraint("tenant_id", "idempotency_key", name="uq_supp_pay_tenant_idem"),
    )
    op.create_index("ix_supplier_payments_tenant_id", "supplier_payments", ["tenant_id"])

    op.create_table(
        "payment_allocations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("payment_type", sa.String(length=24), nullable=False),
        sa.Column("payment_id", sa.Uuid(), nullable=False),
        sa.Column("target_type", sa.String(length=40), nullable=False),
        sa.Column("target_id", sa.Uuid(), nullable=False),
        sa.Column("allocated_amount", sa.Numeric(precision=19, scale=4), nullable=False),
        sa.Column("allocated_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("payment_type IN ('customer', 'supplier')", name="ck_pay_alloc_ptype"),
        sa.CheckConstraint(
            "target_type IN ('customer_invoice', 'supplier_bill', 'sales_document', 'purchase_document')",
            name="ck_pay_alloc_ttype",
        ),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_payment_allocations_tenant_id", "payment_allocations", ["tenant_id"])
    op.create_index("ix_pay_alloc_payment", "payment_allocations", ["payment_id"])
    op.create_index("ix_pay_alloc_target", "payment_allocations", ["target_id"])

    # 5. Fixed Assets Foundation
    op.create_table(
        "asset_categories",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("code", sa.String(length=32), nullable=False),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("default_useful_life_months", sa.Integer(), server_default="60", nullable=False),
        sa.Column("default_method", sa.String(length=32), server_default="straight_line", nullable=False),
        sa.Column("asset_coa_id", sa.Uuid(), nullable=True),
        sa.Column("accum_dep_coa_id", sa.Uuid(), nullable=True),
        sa.Column("dep_exp_coa_id", sa.Uuid(), nullable=True),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["asset_coa_id"], ["chart_of_accounts.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["accum_dep_coa_id"], ["chart_of_accounts.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["dep_exp_coa_id"], ["chart_of_accounts.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("tenant_id", "code", name="uq_asset_cat_tenant_code"),
    )
    op.create_index("ix_asset_categories_tenant_id", "asset_categories", ["tenant_id"])

    op.create_table(
        "fixed_assets",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("asset_code", sa.String(length=48), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("category_id", sa.Uuid(), nullable=True),
        sa.Column("acquisition_date", sa.Date(), nullable=False),
        sa.Column("acquisition_cost", sa.Numeric(precision=19, scale=4), nullable=False),
        sa.Column("residual_value", sa.Numeric(precision=19, scale=4), server_default="0", nullable=False),
        sa.Column("useful_life_months", sa.Integer(), nullable=False),
        sa.Column("depreciation_method", sa.String(length=32), server_default="straight_line", nullable=False),
        sa.Column("accumulated_depreciation", sa.Numeric(precision=19, scale=4), server_default="0", nullable=False),
        sa.Column("book_value", sa.Numeric(precision=19, scale=4), nullable=False),
        sa.Column("status", sa.String(length=24), server_default="active", nullable=False),
        sa.Column("disposal_date", sa.Date(), nullable=True),
        sa.Column("disposal_proceeds", sa.Numeric(precision=19, scale=4), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.CheckConstraint("depreciation_method IN ('straight_line', 'declining_balance')", name="ck_fa_method"),
        sa.CheckConstraint("status IN ('active', 'disposed')", name="ck_fa_status"),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["category_id"], ["asset_categories.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("tenant_id", "asset_code", name="uq_fixed_assets_tenant_code"),
    )
    op.create_index("ix_fixed_assets_tenant_id", "fixed_assets", ["tenant_id"])

    op.create_table(
        "depreciation_entries",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("tenant_id", sa.Uuid(), nullable=False),
        sa.Column("asset_id", sa.Uuid(), nullable=False),
        sa.Column("period_date", sa.Date(), nullable=False),
        sa.Column("amount", sa.Numeric(precision=19, scale=4), nullable=False),
        sa.Column("accumulated_after", sa.Numeric(precision=19, scale=4), nullable=False),
        sa.Column("book_value_after", sa.Numeric(precision=19, scale=4), nullable=False),
        sa.Column("journal_entry_id", sa.Uuid(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["asset_id"], ["fixed_assets.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["journal_entry_id"], ["journal_entries.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_dep_entries_tenant_id", "depreciation_entries", ["tenant_id"])

    # 6. PostgreSQL trigger-level immutability on posted journals & lines!
    op.execute(
        """
        CREATE OR REPLACE FUNCTION prevent_posted_journal_entry_change()
        RETURNS TRIGGER LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'DELETE' THEN
                IF OLD.status IN ('posted', 'reversed') THEN
                    RAISE EXCEPTION 'Posted journal entries cannot be deleted';
                END IF;
                RETURN OLD;
            END IF;
            IF OLD.status = 'reversed' THEN
                RAISE EXCEPTION 'Reversed journal entries are immutable';
            END IF;
            IF OLD.status = 'posted' THEN
                IF NEW.status = 'reversed'
                   AND NEW.total_debit = OLD.total_debit
                   AND NEW.total_credit = OLD.total_credit
                   AND NEW.entry_date = OLD.entry_date
                   AND NEW.description = OLD.description THEN
                    RETURN NEW;
                END IF;
                RAISE EXCEPTION 'Posted journal entries are immutable; use a reversal entry';
            END IF;
            RETURN NEW;
        END;
        $$;

        CREATE TRIGGER trg_journal_entries_immutable
        BEFORE UPDATE OR DELETE ON journal_entries
        FOR EACH ROW EXECUTE FUNCTION prevent_posted_journal_entry_change();

        CREATE OR REPLACE FUNCTION prevent_posted_journal_line_change()
        RETURNS TRIGGER LANGUAGE plpgsql AS $$
        DECLARE
            je_status TEXT;
            target_je_id UUID;
        BEGIN
            IF TG_OP = 'INSERT' THEN
                target_je_id := NEW.journal_entry_id;
            ELSE
                target_je_id := OLD.journal_entry_id;
            END IF;
            SELECT status INTO je_status FROM journal_entries WHERE id = target_je_id;
            IF je_status IN ('posted', 'reversed') THEN
                RAISE EXCEPTION 'Posted journal lines are immutable';
            END IF;
            IF TG_OP = 'DELETE' THEN
                RETURN OLD;
            END IF;
            RETURN NEW;
        END;
        $$;

        CREATE TRIGGER trg_journal_lines_immutable
        BEFORE INSERT OR UPDATE OR DELETE ON journal_lines
        FOR EACH ROW EXECUTE FUNCTION prevent_posted_journal_line_change();

        CREATE OR REPLACE FUNCTION prevent_issued_invoice_mutation()
        RETURNS TRIGGER LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'DELETE' THEN
                IF OLD.status IN ('issued', 'partially_paid', 'paid', 'cancelled') THEN
                    RAISE EXCEPTION 'Issued invoices cannot be deleted';
                END IF;
                RETURN OLD;
            END IF;
            IF OLD.status IN ('issued', 'partially_paid', 'paid', 'cancelled') THEN
                IF NEW.invoice_number <> OLD.invoice_number
                   OR NEW.subtotal <> OLD.subtotal
                   OR NEW.discount_total <> OLD.discount_total
                   OR NEW.taxable_amount <> OLD.taxable_amount
                   OR NEW.tax_total <> OLD.tax_total
                   OR NEW.grand_total <> OLD.grand_total
                   OR NEW.business_snapshot <> OLD.business_snapshot
                   OR NEW.customer_snapshot <> OLD.customer_snapshot THEN
                    RAISE EXCEPTION 'Issued invoice snapshot and totals are immutable';
                END IF;
            END IF;
            RETURN NEW;
        END;
        $$;

        CREATE TRIGGER trg_customer_invoices_immutable
        BEFORE UPDATE OR DELETE ON customer_invoices
        FOR EACH ROW EXECUTE FUNCTION prevent_issued_invoice_mutation();
        """
    )

    # 7. Point module registry routes at live Phase 6 Next.js pages
    conn = op.get_bind()
    for mk, new_route, _ in _ROUTE_UPDATES:
        conn.execute(
            sa.text("UPDATE module_registry SET route_path = :r WHERE module_key = :k"),
            {"r": new_route, "k": mk},
        )

    # 8. Grants & FORCE RLS
    table_csv = ", ".join(_ALL_TABLES)
    op.execute(
        f"""
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'erp_app') THEN
                GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE {table_csv} TO erp_app;
            END IF;
        END
        $$;
        """
    )

    for tbl in _MUTABLE_RLS_TABLES:
        op.execute(f"ALTER TABLE {tbl} ENABLE ROW LEVEL SECURITY;")
        op.execute(f"ALTER TABLE {tbl} FORCE ROW LEVEL SECURITY;")
        op.execute(f"CREATE POLICY {tbl}_select_policy ON {tbl} FOR SELECT USING (tenant_id = app_current_tenant_id() OR app_is_platform_admin());")
        op.execute(f"CREATE POLICY {tbl}_insert_policy ON {tbl} FOR INSERT WITH CHECK (tenant_id = app_current_tenant_id() OR app_is_platform_admin());")
        op.execute(f"CREATE POLICY {tbl}_update_policy ON {tbl} FOR UPDATE USING (tenant_id = app_current_tenant_id() OR app_is_platform_admin()) WITH CHECK (tenant_id = app_current_tenant_id() OR app_is_platform_admin());")
        op.execute(f"CREATE POLICY {tbl}_delete_policy ON {tbl} FOR DELETE USING (tenant_id = app_current_tenant_id() OR app_is_platform_admin());")

    for tbl in _APPEND_ONLY_RLS_TABLES:
        op.execute(f"ALTER TABLE {tbl} ENABLE ROW LEVEL SECURITY;")
        op.execute(f"ALTER TABLE {tbl} FORCE ROW LEVEL SECURITY;")
        op.execute(f"CREATE POLICY {tbl}_select_policy ON {tbl} FOR SELECT USING (tenant_id = app_current_tenant_id() OR app_is_platform_admin());")
        op.execute(f"CREATE POLICY {tbl}_insert_policy ON {tbl} FOR INSERT WITH CHECK (tenant_id = app_current_tenant_id() OR app_is_platform_admin());")
        op.execute(f"CREATE POLICY {tbl}_no_update_policy ON {tbl} FOR UPDATE USING (false) WITH CHECK (false);")
        op.execute(f"CREATE POLICY {tbl}_no_delete_policy ON {tbl} FOR DELETE USING (false);")


def downgrade() -> None:
    conn = op.get_bind()
    for mk, _, old_route in _ROUTE_UPDATES:
        conn.execute(
            sa.text("UPDATE module_registry SET route_path = :r WHERE module_key = :k"),
            {"r": old_route, "k": mk},
        )

    op.execute("DROP TRIGGER IF EXISTS trg_customer_invoices_immutable ON customer_invoices;")
    op.execute("DROP FUNCTION IF EXISTS prevent_issued_invoice_mutation();")
    op.execute("DROP TRIGGER IF EXISTS trg_journal_lines_immutable ON journal_lines;")
    op.execute("DROP TRIGGER IF EXISTS trg_journal_entries_immutable ON journal_entries;")
    op.execute("DROP FUNCTION IF EXISTS prevent_posted_journal_line_change();")
    op.execute("DROP FUNCTION IF EXISTS prevent_posted_journal_entry_change();")

    drop_order = (
        "depreciation_entries",
        "fixed_assets",
        "asset_categories",
        "payment_allocations",
        "supplier_payments",
        "supplier_bills",
        "customer_payments",
        "debit_notes",
        "credit_notes",
        "customer_invoice_items",
        "customer_invoices",
        "invoice_templates",
        "invoice_sequences",
        "tax_transactions",
        "tax_rates",
        "tax_categories",
        "bank_transactions",
        "bank_reconciliations",
        "cash_accounts",
        "bank_accounts",
        "financial_closing_records",
        "accounting_audit_logs",
        "account_balances",
        "journal_lines",
        "journal_entries",
        "accounting_periods",
        "fiscal_years",
        "chart_of_accounts",
        "account_groups",
    )
    for tbl in drop_order:
        for suffix in ("select_policy", "insert_policy", "update_policy", "delete_policy", "no_update_policy", "no_delete_policy"):
            op.execute(f"DROP POLICY IF EXISTS {tbl}_{suffix} ON {tbl};")
        op.drop_table(tbl)
