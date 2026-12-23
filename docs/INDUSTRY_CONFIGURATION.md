# Industry Configuration

The platform reuses the Phase 3 `industries` table (deterministic UUID5 seed IDs) and pairs it with `industry_module_defaults` so business onboarding automatically selects the right modules.

## Seeded Industries (10 Verticals)

| Industry Key (`slug`) | Default Modules Mapped |
| --- | --- |
| `retail_wholesale` | `pos` (starter), `barcode_management`, `sales`, `purchases`, `inventory`, `customers`, `products` |
| `restaurant_cafe` | `digital_menu`, `table_management`, `restaurant_orders`, `kitchen_display` (starter), `ingredient_inventory`, `restaurant_billing`, `inventory`, `sales` |
| `education_school` | `student_management`, `admission`, `teacher_management`, `education_attendance`, `timetable`, `examination`, `results`, `school_fees` |
| `healthcare_clinic` | `patient_management`, `appointments`, `doctor_management`, `healthcare_billing`, `inventory` |
| `manufacturing` | `raw_materials`, `bill_of_materials`, `work_orders`, `finished_goods`, `inventory`, `purchases`, `sales` |
| `construction` | `construction_projects`, `site_management`, `contractors`, `project_expenses`, `inventory`, `purchases` |
| `hotel_hospitality` | `room_management`, `reservations`, `guest_management`, `housekeeping`, `hotel_billing`, `invoicing` |
| `transportation_logistics` | `fleet_management`, `vehicle_management`, `driver_management`, `trip_management`, `fuel_management`, `expenses` |
| `agriculture` | `farm_management`, `crop_management`, `harvest_records`, `inventory`, `sales` |
| `it_consultancy` | `it_projects`, `client_management`, `timesheets`, `service_billing`, `crm`, `employees` |

All tenants also receive active **core** modules (`dashboard`, `business_profile`, `products`, `customers`, `suppliers`, `sales`, `purchases`, `inventory`, `tax_config`, `invoicing`, `expenses`, `accounting`, `reports`, `notifications`, `settings`).

## Multi-Industry Workspaces

During onboarding, businesses may choose a primary industry and additional secondary industries. `auto_activate_for_tenant()` writes every valid industry to `tenant_industries` (`is_primary = true` for the first) and activates the union of eligible default modules across all selected industries.

## Paid Module Gating on Activation

If an industry default requires a higher plan tier than `tenants.plan_tier` (e.g., `pos` or `kitchen_display` requiring `starter` on a `free` workspace), it is **never silently activated**. Instead, it is recorded in `skipped_modules` inside the activation audit event and `outbox_events` payload so the owner can upgrade later.

## Extending Industries

Platform Super Admins can register new industries and update default module mappings dynamically via `POST /api/v1/admin/industries` and `PUT /api/v1/admin/industries/{industry_id}`, or in the `/admin/modules` UI. Writes invalidate the system catalog Redis cache immediately.
