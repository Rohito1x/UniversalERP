# Module Dependency Engine (DAG)

Module dependencies are stored in `module_dependencies` and enforced server-side inside database transactions (`backend/app/modules/service.py` and `admin_service.py`).

## Edge Types

- `required`: Must be active for the dependent module to activate, and cannot be deactivated while the dependent module remains active.
- `recommended`: Informational hint shown in catalog responses without blocking activation or deactivation.

## Core Algorithms

1. **Cycle Detection (`detect_dependency_cycle`)**:
   - Uses 3-color DFS (`unvisited=0`, `visiting=1`, `visited=2`) over all `required` edges.
   - Executed before any Super Admin `POST /api/v1/admin/modules` or `PUT /api/v1/admin/modules/{id}` mutation.
   - Cycles return `400 DEPENDENCY_CYCLE_DETECTED` naming the cycle path (`A -> B -> A`).
   - Database CHECK constraint `ck_module_dependencies_no_self_dependency` additionally prevents self-loops.
2. **Transitive Post-Order Activation (`collect_transitive_dependencies`)**:
   - Collects all required dependencies in bottom-up topological order (deepest dependency first).
   - Verifies `PLAN_RANK[tenant.plan_tier] >= PLAN_RANK[mod.min_plan_tier]` for the requested module **and every inactive required dependency** before writing any rows.
   - If any required dependency needs a plan upgrade, activation aborts atomically with `403 PLAN_UPGRADE_REQUIRED` — never silently activates a paid module.
   - Eligible inactive dependencies are activated with `activation_source = 'auto_dependency'`, and the target module activates with `activation_source = 'manual'`.
3. **Safe Deactivation Guard**:
   - Core modules (`is_core = true`) are locked and return `409 CORE_MODULE_LOCKED`.
   - Modules with one or more active reverse dependents return `409 MODULE_HAS_ACTIVE_DEPENDENTS`, listing the blocking module keys and names.
   - Uses `SELECT ... FOR UPDATE` row locking on the tenant's `tenant_modules` rows so concurrent activation/deactivation requests serialize safely.
4. **History & Audit Trail**:
   - Every actual status change appends a row to `module_activation_history` and records a `tenant_audit_events` entry.
   - Duplicate activations/deactivations are idempotent no-ops with zero duplicate history rows.

## Notable Seeded Chains

- `pos` → `sales`, `products`, `inventory`
- `kitchen_display` → `restaurant_orders` → `digital_menu`
- `restaurant_billing` → `sales`, `products`, `tax_config`
- `recipe_management` → `ingredient_inventory`
- `results` → `examination` → `student_management`
- `production_planning` / `quality_control` → `work_orders` → `bill_of_materials` → `raw_materials`
- `hotel_billing` → `reservations` → `room_management`, plus `invoicing`
- `payroll` → `employees`, `accounting`
- `harvest_records` → `crop_management` → `farm_management`
- `service_billing` → `client_management`, `invoicing`
