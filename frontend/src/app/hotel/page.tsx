"use client";

import { IndustryWorkspace } from "@/components/industries/industry-workspace";

export default function HotelPage() {
  return (
    <IndustryWorkspace
      title="Hotel & Hospitality ERP"
      subtitle="Room inventory, double-booking-safe reservations, check-in/out, housekeeping & folio billing."
      dashboardEndpoint="/api/v1/hotel/dashboard"
      listEndpoint="/api/v1/hotel/rooms"
      listTitle="Rooms Inventory"
    />
  );
}
