"use client";

import { IndustryWorkspace } from "@/components/industries/industry-workspace";

export default function ConstructionPage() {
  return (
    <IndustryWorkspace
      title="Construction ERP"
      subtitle="Projects, sites, budgets vs. actuals, milestones & GL-integrated site expenses."
      dashboardEndpoint="/api/v1/construction/dashboard"
      listEndpoint="/api/v1/construction/projects"
      listTitle="Construction Projects"
    />
  );
}
