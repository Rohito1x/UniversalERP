"use client";

import { IndustryWorkspace } from "@/components/industries/industry-workspace";

export default function ConsultancyPage() {
  return (
    <IndustryWorkspace
      title="IT & Consultancy ERP"
      subtitle="Service projects, billable timesheets, retainers, SLA support tickets & GL billing."
      dashboardEndpoint="/api/v1/consultancy/dashboard"
      listEndpoint="/api/v1/consultancy/projects"
      listTitle="Service Projects"
    />
  );
}
