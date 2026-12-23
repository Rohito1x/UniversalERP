"use client";

import { IndustryWorkspace } from "@/components/industries/industry-workspace";

export default function ManufacturingPage() {
  return (
    <IndustryWorkspace
      title="Manufacturing ERP"
      subtitle="Bills of Materials, work orders, raw-material issue, QC inspections & finished goods receipt."
      dashboardEndpoint="/api/v1/manufacturing/dashboard"
      listEndpoint="/api/v1/manufacturing/work-orders"
      listTitle="Production Work Orders"
    />
  );
}
