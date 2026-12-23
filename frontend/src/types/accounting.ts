export interface AccountRecord {
  id: string;
  code: string;
  name: string;
  account_type: "asset" | "liability" | "equity" | "revenue" | "expense";
  normal_balance: "debit" | "credit";
  opening_balance: string;
  is_system: boolean;
  is_active: boolean;
}

export interface JournalRecord {
  id: string;
  journal_number: string;
  entry_date: string;
  reference_number: string | null;
  description: string;
  source_module: string;
  total_debit: string;
  total_credit: string;
  status: "draft" | "posted" | "reversed";
  reversal_of_id: string | null;
  reversed_by_id: string | null;
  lines: Array<{
    id: string;
    account_id: string;
    account_code: string | null;
    account_name: string | null;
    debit: string;
    credit: string;
    description: string | null;
  }>;
}

export interface FiscalYearRecord {
  id: string;
  name: string;
  start_date: string;
  end_date: string;
  is_current: boolean;
  status: string;
  periods: Array<{
    id: string;
    period_number: number;
    name: string;
    start_date: string;
    end_date: string;
    status: string;
  }>;
}

export interface BankAccountRecord {
  id: string;
  account_code: string;
  bank_name: string;
  account_name: string;
  currency: string;
  opening_balance: string;
  current_balance: string;
  is_active: boolean;
}

export interface CashAccountRecord {
  id: string;
  account_code: string;
  name: string;
  currency: string;
  current_balance: string;
}

export interface BankReconciliationRecord {
  id: string;
  bank_account_id: string;
  statement_date: string;
  statement_ending_balance: string;
  book_balance: string;
  difference: string;
  matched_count: number;
  unmatched_count: number;
  status: string;
}

export interface AgingReport {
  as_of: string;
  total_receivable?: string;
  total_payable?: string;
  buckets: Record<string, string>;
}

export interface FixedAssetRecord {
  id: string;
  asset_code: string;
  name: string;
  acquisition_date: string;
  acquisition_cost: string;
  residual_value: string;
  useful_life_months: number;
  depreciation_method: string;
  accumulated_depreciation: string;
  book_value: string;
  status: string;
}

export interface InvoiceRecord {
  id: string;
  invoice_number: string;
  invoice_type: string;
  customer_id: string;
  issue_date: string;
  due_date: string;
  currency: string;
  subtotal: string;
  discount_total: string;
  taxable_amount: string;
  tax_total: string;
  grand_total: string;
  paid_amount: string;
  balance_due: string;
  status: string;
}

export interface InvoiceTemplateRecord {
  id: string;
  name: string;
  paper_size: string;
  show_logo: boolean;
  show_pan_vat: boolean;
  show_bank_details: boolean;
  footer_text: string | null;
  is_default: boolean;
}
