"use client";

import { IndustryWorkspace } from "@/components/industries/industry-workspace";

export default function HealthcarePage() {
  return (
    <IndustryWorkspace
      title="Healthcare ERP"
      subtitle="Patients, doctors, appointments, clinical visits, prescriptions & lab requests."
      dashboardEndpoint="/api/v1/healthcare/dashboard"
      listEndpoint="/api/v1/healthcare/patients"
      listTitle="Patients Directory"
      disclaimer="All patient & clinical interactions are recorded in an append-only audit log. Administrative and clinical documentation only — no automated diagnosis or treatment recommendations."
    />
  );
}
