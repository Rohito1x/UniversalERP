"use client";

import { IndustryWorkspace } from "@/components/industries/industry-workspace";

export default function AgriculturePage() {
  return (
    <IndustryWorkspace
      title="Agriculture ERP"
      subtitle="Farms, plots, seasonal crop cycles, input costing & harvest yield tracking."
      dashboardEndpoint="/api/v1/agriculture/dashboard"
      listEndpoint="/api/v1/agriculture/farms"
      listTitle="Registered Farms"
    />
  );
}
