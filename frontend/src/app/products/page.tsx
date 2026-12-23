"use client";

import { useQuery } from "@tanstack/react-query";
import { Archive, Download, Plus, Upload } from "lucide-react";
import { useState, type ChangeEvent } from "react";

import { useAuth } from "@/lib/auth-provider";
import { ApiRequestError } from "@/services/auth-api";
import {
  erpGet,
  erpOpenBlob,
  erpSend,
  erpUpload,
  type Paginated,
  type ProductItem,
} from "@/services/erp-api";

export default function ProductsPage() {
  const { accessToken, activeTenantId } = useAuth();
  const [search, setSearch] = useState("");
  const [notice, setNotice] = useState<{ kind: "ok" | "err"; text: string } | null>(null);
  const [sku, setSku] = useState("");
  const [name, setName] = useState("");
  const [ptype, setPtype] = useState<"physical" | "service" | "digital">("physical");
  const [purchasePrice, setPurchasePrice] = useState("0");
  const [sellingPrice, setSellingPrice] = useState("0");
  const [taxRate, setTaxRate] = useState("13");
  const [openingStock, setOpeningStock] = useState("0");
  const [minStock, setMinStock] = useState("5");
  const [costing, setCosting] = useState<"weighted_average" | "fifo">("weighted_average");

  const productsQ = useQuery({
    queryKey: ["products", activeTenantId, search],
    queryFn: () =>
      erpGet<Paginated<ProductItem>>(
        accessToken!,
        `/api/v1/products?page_size=50${search ? `&search=${encodeURIComponent(search)}` : ""}`,
      ),
    enabled: Boolean(accessToken && activeTenantId),
  });

  if (!accessToken || !activeTenantId) {
    return <p className="text-sm">Select an active workspace to manage products.</p>;
  }

  const handleCreate = async () => {
    setNotice(null);
    try {
      await erpSend(accessToken, "POST", "/api/v1/products", {
        sku,
        name,
        product_type: ptype,
        purchase_price: purchasePrice,
        selling_price: sellingPrice,
        tax_rate: taxRate,
        costing_method: costing,
        opening_stock: ptype === "physical" ? openingStock : "0",
        min_stock_level: minStock,
      });
      setSku("");
      setName("");
      setOpeningStock("0");
      await productsQ.refetch();
      setNotice({ kind: "ok", text: "Product created." });
    } catch (err) {
      setNotice({ kind: "err", text: err instanceof ApiRequestError ? err.message : "Failed." });
    }
  };

  const handleImport = async (e: ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (!file) return;
    setNotice(null);
    try {
      const res = await erpUpload<{ imported_count: number; errors: string[] }>(
        accessToken,
        "/api/v1/products/import",
        file,
      );
      if (res.errors.length > 0) {
        setNotice({ kind: "err", text: res.errors.slice(0, 3).join(" | ") });
      } else {
        setNotice({ kind: "ok", text: `Imported ${res.imported_count} product(s).` });
        await productsQ.refetch();
      }
    } catch (err) {
      setNotice({ kind: "err", text: err instanceof ApiRequestError ? err.message : "Import failed." });
    } finally {
      e.target.value = "";
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h2 className="text-2xl font-bold">Products &amp; Services</h2>
          <p className="text-xs" style={{ color: "var(--tenant-text-muted)" }}>
            Tenant-scoped SKU catalog, costing methods (WAC / FIFO), opening stock &amp; CSV/Excel import/export.
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            onClick={() => void erpOpenBlob(accessToken, "/api/v1/products/export/csv", "products.csv")}
            className="inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-medium"
            style={{ borderColor: "var(--tenant-border)" }}
          >
            <Download className="h-3.5 w-3.5" /> CSV
          </button>
          <button
            type="button"
            onClick={() => void erpOpenBlob(accessToken, "/api/v1/products/export/xlsx", "products.xlsx")}
            className="inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-medium"
            style={{ borderColor: "var(--tenant-border)" }}
          >
            <Download className="h-3.5 w-3.5" /> Excel
          </button>
          <label
            className="inline-flex cursor-pointer items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-medium"
            style={{ borderColor: "var(--tenant-border)" }}
          >
            <Upload className="h-3.5 w-3.5" /> Import CSV/XLSX
            <input type="file" accept=".csv,.xlsx" className="hidden" onChange={(e) => void handleImport(e)} />
          </label>
        </div>
      </div>

      {notice ? (
        <div
          className="rounded-lg border px-4 py-2.5 text-sm"
          style={{
            borderColor: notice.kind === "ok" ? "var(--status-ok)" : "var(--status-error)",
            backgroundColor: notice.kind === "ok" ? "var(--status-ok-bg)" : "var(--status-error-bg)",
          }}
        >
          {notice.text}
        </div>
      ) : null}

      <section
        className="grid gap-3 rounded-xl border p-5 sm:grid-cols-2 lg:grid-cols-4"
        style={{ backgroundColor: "var(--brand-card, var(--tenant-surface))", borderColor: "var(--tenant-border)" }}
      >
        <input placeholder="SKU *" value={sku} onChange={(e) => setSku(e.target.value)} className="rounded border px-3 py-2 text-xs" style={{ borderColor: "var(--tenant-border)", backgroundColor: "transparent" }} />
        <input placeholder="Product / Service Name *" value={name} onChange={(e) => setName(e.target.value)} className="rounded border px-3 py-2 text-xs" style={{ borderColor: "var(--tenant-border)", backgroundColor: "transparent" }} />
        <select value={ptype} onChange={(e) => setPtype(e.target.value as "physical" | "service" | "digital")} className="rounded border px-3 py-2 text-xs" style={{ borderColor: "var(--tenant-border)", backgroundColor: "var(--tenant-surface)" }}>
          <option value="physical">Physical</option>
          <option value="service">Service</option>
          <option value="digital">Digital</option>
        </select>
        <select value={costing} onChange={(e) => setCosting(e.target.value as "weighted_average" | "fifo")} className="rounded border px-3 py-2 text-xs" style={{ borderColor: "var(--tenant-border)", backgroundColor: "var(--tenant-surface)" }}>
          <option value="weighted_average">Weighted Average</option>
          <option value="fifo">FIFO Layers</option>
        </select>
        <input placeholder="Purchase Price" value={purchasePrice} onChange={(e) => setPurchasePrice(e.target.value)} className="rounded border px-3 py-2 text-xs" style={{ borderColor: "var(--tenant-border)", backgroundColor: "transparent" }} />
        <input placeholder="Selling Price" value={sellingPrice} onChange={(e) => setSellingPrice(e.target.value)} className="rounded border px-3 py-2 text-xs" style={{ borderColor: "var(--tenant-border)", backgroundColor: "transparent" }} />
        <input placeholder="Tax Rate %" value={taxRate} onChange={(e) => setTaxRate(e.target.value)} className="rounded border px-3 py-2 text-xs" style={{ borderColor: "var(--tenant-border)", backgroundColor: "transparent" }} />
        <div className="flex gap-2">
          <input placeholder="Opening Stock" value={openingStock} onChange={(e) => setOpeningStock(e.target.value)} className="w-1/2 rounded border px-2 py-2 text-xs" style={{ borderColor: "var(--tenant-border)", backgroundColor: "transparent" }} />
          <input placeholder="Min Stock" value={minStock} onChange={(e) => setMinStock(e.target.value)} className="w-1/2 rounded border px-2 py-2 text-xs" style={{ borderColor: "var(--tenant-border)", backgroundColor: "transparent" }} />
        </div>
        <button
          type="button"
          disabled={!sku || !name}
          onClick={() => void handleCreate()}
          className="inline-flex items-center justify-center gap-1.5 rounded-lg px-4 py-2 text-xs font-semibold disabled:opacity-50 sm:col-span-2 lg:col-span-4"
          style={{
            backgroundColor: "var(--brand-button-bg, var(--tenant-primary))",
            color: "var(--brand-button-text, var(--tenant-primary-foreground))",
          }}
        >
          <Plus className="h-3.5 w-3.5" /> Add Product / Service
        </button>
      </section>

      <input
        type="search"
        placeholder="Search by SKU, barcode or name..."
        value={search}
        onChange={(e) => setSearch(e.target.value)}
        className="w-full max-w-sm rounded-lg border px-3 py-2 text-xs"
        style={{ borderColor: "var(--tenant-border)", backgroundColor: "var(--tenant-surface)" }}
      />

      <div
        className="overflow-x-auto rounded-xl border"
        style={{ backgroundColor: "var(--brand-card, var(--tenant-surface))", borderColor: "var(--tenant-border)" }}
      >
        <table className="w-full min-w-[700px] text-left text-xs">
          <thead style={{ backgroundColor: "var(--tenant-surface-muted)" }}>
            <tr>
              <th className="p-3">SKU</th>
              <th className="p-3">Name</th>
              <th className="p-3">Type / Costing</th>
              <th className="p-3">Buy</th>
              <th className="p-3">Sell</th>
              <th className="p-3">Tax %</th>
              <th className="p-3">On Hand</th>
              <th className="p-3">Action</th>
            </tr>
          </thead>
          <tbody>
            {(productsQ.data?.items ?? []).map((p) => (
              <tr key={p.id} className="border-t" style={{ borderColor: "var(--tenant-border)" }}>
                <td className="p-3 font-mono font-semibold">{p.sku}</td>
                <td className="p-3">{p.name}</td>
                <td className="p-3 capitalize">{p.product_type} · {p.costing_method.replace("_", " ")}</td>
                <td className="p-3">{p.purchase_price}</td>
                <td className="p-3">{p.selling_price}</td>
                <td className="p-3">{p.tax_rate}%</td>
                <td className="p-3 font-semibold">{p.track_inventory ? p.total_on_hand : "N/A"}</td>
                <td className="p-3">
                  <button
                    type="button"
                    onClick={async () => {
                      await erpSend(accessToken, "DELETE", `/api/v1/products/${p.id}`);
                      await productsQ.refetch();
                    }}
                    className="inline-flex items-center gap-1 rounded border px-2 py-1 text-[11px]"
                    style={{ borderColor: "var(--tenant-border)" }}
                  >
                    <Archive className="h-3 w-3" /> Archive
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
