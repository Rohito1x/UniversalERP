import { authHeaders, parseApiResponse } from "@/services/auth-api";

export interface Paginated<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
}

export async function erpGet<T>(token: string, path: string): Promise<T> {
  const res = await fetch(path, {
    headers: { Accept: "application/json", ...authHeaders(token) },
    cache: "no-store",
  });
  return parseApiResponse<T>(res);
}

export async function erpSend<T>(
  token: string,
  method: "POST" | "PUT" | "DELETE",
  path: string,
  body?: unknown,
): Promise<T> {
  const res = await fetch(path, {
    method,
    headers: { "Content-Type": "application/json", ...authHeaders(token) },
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });
  return parseApiResponse<T>(res);
}

export async function erpUpload<T>(token: string, path: string, file: File): Promise<T> {
  const fd = new FormData();
  fd.append("file", file);
  const res = await fetch(path, {
    method: "POST",
    headers: authHeaders(token),
    body: fd,
  });
  return parseApiResponse<T>(res);
}

export async function erpOpenBlob(token: string, path: string, filename?: string): Promise<void> {
  const res = await fetch(path, { headers: authHeaders(token), cache: "no-store" });
  if (!res.ok) throw new Error(`Download failed (${res.status})`);
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  if (filename) {
    const a = document.createElement("a");
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    a.remove();
  } else {
    window.open(url, "_blank", "noopener,noreferrer");
  }
  window.setTimeout(() => URL.revokeObjectURL(url), 15_000);
}

export interface ProductItem {
  id: string;
  sku: string;
  barcode: string | null;
  name: string;
  description: string | null;
  product_type: "physical" | "service" | "digital";
  purchase_price: string;
  selling_price: string;
  tax_rate: string;
  costing_method: string;
  track_inventory: boolean;
  min_stock_level: string;
  total_on_hand: string;
  status: string;
}

export interface WarehouseItem {
  id: string;
  code: string;
  name: string;
  address: string | null;
  is_default: boolean;
  is_active: boolean;
}

export interface InventoryBalanceItem {
  id: string;
  warehouse_id: string;
  warehouse_name: string;
  product_id: string;
  product_sku: string;
  product_name: string;
  variant_sku: string | null;
  on_hand_qty: string;
  reserved_qty: string;
  available_qty: string;
  avg_unit_cost: string;
  stock_value: string;
  min_stock_level: string;
}

export interface InventoryMovementItem {
  id: string;
  warehouse_id: string;
  product_id: string;
  movement_type: string;
  quantity_delta: string;
  unit_cost: string;
  total_cost: string;
  balance_after: string;
  reference_type: string | null;
  notes: string | null;
  created_at: string;
}

export interface StockTransferItem {
  id: string;
  transfer_number: string;
  source_warehouse_id: string;
  destination_warehouse_id: string;
  status: string;
  notes: string | null;
  dispatched_at: string | null;
  received_at: string | null;
  items: Array<{ id: string; product_id: string; quantity: string; unit_cost: string }>;
}

export interface CustomerItem {
  id: string;
  customer_code: string;
  customer_type: string;
  full_name: string;
  email: string | null;
  phone: string | null;
  tax_identifier: string | null;
  credit_limit: string;
  opening_balance: string;
  outstanding_balance: string;
  status: string;
  duplicate_warnings: string[];
}

export interface SupplierItem {
  id: string;
  supplier_code: string;
  business_name: string;
  contact_person: string | null;
  email: string | null;
  phone: string | null;
  tax_identifier: string | null;
  opening_balance: string;
  outstanding_payable: string;
  status: string;
}

export interface SalesDocItem {
  id: string;
  document_number: string;
  document_type: string;
  customer_id: string;
  document_date: string;
  grand_total: string;
  paid_amount: string;
  balance_due: string;
  status: string;
  items: Array<{
    id: string;
    product_name_snapshot: string;
    sku_snapshot: string;
    quantity: string;
    returned_qty: string;
    unit_price: string;
    line_total: string;
  }>;
}

export interface QuotationItem {
  id: string;
  quotation_number: string;
  customer_id: string;
  quotation_date: string;
  valid_until: string | null;
  grand_total: string;
  status: string;
  converted_order_id: string | null;
}

export interface OrderRecord {
  id: string;
  order_number: string;
  customer_id: string;
  order_date: string;
  grand_total: string;
  status: string;
}

export interface PurchaseDocItem {
  id: string;
  document_number: string;
  document_type: string;
  supplier_id: string;
  warehouse_id: string | null;
  document_date: string;
  grand_total: string;
  paid_amount: string;
  balance_due: string;
  status: string;
  items: Array<{
    id: string;
    product_name_snapshot: string;
    sku_snapshot: string;
    quantity: string;
    received_qty: string;
    returned_qty: string;
    unit_price: string;
    line_total: string;
  }>;
}

export interface ExpenseRecord {
  id: string;
  expense_number: string;
  description: string;
  amount: string;
  tax_amount: string;
  total_amount: string;
  expense_date: string;
  payment_method: string;
  vendor_name: string | null;
  attachment_filename: string | null;
  status: string;
}

export interface DashboardSummary {
  currency: string;
  date_from: string;
  date_to: string;
  total_sales: string;
  todays_sales: string;
  monthly_sales: string;
  total_purchases: string;
  outstanding_customer_balance: string;
  outstanding_supplier_balance: string;
  total_expenses: string;
  inventory_valuation: string;
  low_stock_count: number;
  out_of_stock_count: number;
  total_customers: number;
  total_suppliers: number;
  pending_orders: number;
  recent_transactions: Array<{
    id: string;
    type: string;
    number: string;
    date: string;
    amount: string;
    status: string;
  }>;
}
