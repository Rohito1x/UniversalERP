# Hotel & Hospitality ERP (Sub-phase 7G)

Implemented in `backend/app/industries/hotel/`, router `/api/v1/hotel/*`, frontend `/hotel`.

## Capabilities
- Properties (`hotel_properties`), room categories (`room_categories`), rooms (`hotel_rooms`), guest profiles (`guest_profiles`), reservations (`hotel_reservations`), and housekeeping tasks (`housekeeping_tasks`).
- **Double-Booking Prevention:** `POST /api/v1/hotel/reservations` locks the room row via `SELECT ... FOR UPDATE` and rejects overlapping bookings (`409 ROOM_DOUBLE_BOOKED`). Back-to-back check-out/check-in on the same day is allowed.
- **Check-in / Check-out:** Check-in sets room `occupied`; check-out posts the stay folio to Phase 6 GL (`Dr Cash 1000, Cr Service Revenue 4010`), marks room `dirty`, and auto-creates a pending housekeeping task.
