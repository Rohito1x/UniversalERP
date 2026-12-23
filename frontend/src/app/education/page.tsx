"use client";

import { IndustryWorkspace } from "@/components/industries/industry-workspace";

export default function EducationPage() {
  return (
    <IndustryWorkspace
      title="Education ERP"
      subtitle="Students, guardians, attendance, conflict-checked timetables, exams & fee collection."
      dashboardEndpoint="/api/v1/education/dashboard"
      listEndpoint="/api/v1/education/students"
      listTitle="Students Directory"
    />
  );
}
