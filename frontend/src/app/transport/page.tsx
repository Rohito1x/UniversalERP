"use client";

import { IndustryWorkspace } from "@/components/industries/industry-workspace";

export default function TransportPage() {
  return (
    <IndustryWorkspace
      title="Transportation & Fleet ERP"
      subtitle="Vehicles, drivers, trip dispatch, fuel costing, maintenance & insurance/license expiry alerts."
      dashboardEndpoint="/api/v1/transport/dashboard"
      listEndpoint="/api/v1/transport/vehicles"
      listTitle="Fleet Vehicles"
      disclaimer="GPS telematics are disabled unless separately configured with authorized hardware."
    />
  );
}
