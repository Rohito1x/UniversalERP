# Phase 7 Industry API Documentation

All endpoints are mounted under `/api/v1`, require Bearer JWT authentication, enforce tenant `FORCE RLS`, Phase 4 active module checks (`authorize_any_module()`), and industry RBAC permissions.

- **7A Retail (`/api/v1/retail/*`):** `dashboard`, `config` (GET/PUT), `outlets`, `terminals`, `sessions`, `sessions/open`, `sessions/{id}/close`, `barcode-lookup`, `pos/checkout`, `price-lists`, `dealers`.
- **7B Restaurant (`/api/v1/restaurant/*`):** `dashboard`, `tables`, `menu-items`, `recipes`, `orders`, `orders/{id}/status`, `orders/{id}/bill`, `WebSocket /ws/kds?token=...`.
- **7C Education (`/api/v1/education/*`):** `dashboard`, `students`, `students/{id}` (parent/student auth-checked), `classes`, `subjects`, `teachers`, `attendance`, `timetable`, `exams`, `exams/{id}/marks`, `fees/collect`.
- **7D Healthcare (`/api/v1/healthcare/*`):** `dashboard`, `patients`, `doctors`, `appointments`, `visits`, `prescriptions`, `lab-requests`, `lab-requests/{id}/result`.
- **7E Manufacturing (`/api/v1/manufacturing/*`):** `dashboard`, `boms`, `work-orders`, `work-orders/{id}/issue`, `work-orders/{id}/qc`, `work-orders/{id}/complete`.
- **7F Construction (`/api/v1/construction/*`):** `dashboard`, `projects`, `projects/{id}/sites`, `projects/{id}/expenses`.
- **7G Hotel (`/api/v1/hotel/*`):** `dashboard`, `rooms`, `guests`, `reservations`, `reservations/{id}/check-in`, `reservations/{id}/check-out`.
- **7H Transport (`/api/v1/transport/*`):** `dashboard`, `vehicles`, `drivers`, `trips`, `fuel`, `maintenance`.
- **7I Agriculture (`/api/v1/agriculture/*`):** `dashboard`, `farms`, `crops`, `harvests`.
- **7J Consultancy (`/api/v1/consultancy/*`):** `dashboard`, `projects`, `timesheets`, `projects/{id}/bill`, `tickets`.

Total OpenAPI paths: **238** (**68** new Phase 7 paths + WebSocket KDS).
