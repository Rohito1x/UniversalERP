# Universal ERP SaaS — Mobile Client (Flutter / Dart)

The Flutter application shares the **exact same FastAPI backend, authentication, tenant RLS isolation, and Industry Platform Access Control** as the Next.js web app. Do not implement client-only authorization rules.

## Required Platform Selection & Routing Flow

1. **Authenticate** via `POST /api/v1/auth/login` (store access token in memory / secure storage via `flutter_secure_storage`).
2. **Fetch Authorized Platforms** via `GET /api/v1/auth/my-platforms`.
   - Returns **only** active memberships where `user_platform_access.access_status == 'active'`.
3. **Route Decision:**
   - `platforms.isEmpty` → Onboarding / Pending Verification screen.
   - `platforms.length == 1` → Call `POST /api/v1/auth/select-platform` automatically and navigate to `context.platform.dashboardRoute`.
   - `platforms.length > 1` → Show Platform Selection screen listing **only** the returned authorized businesses/platforms.
4. **Bind Context & Cache Isolation:**
   - On `select-platform` / `switch-platform` success:
     - **Clear all cached queries, local SQLite/Hive boxes, and in-memory Riverpod/Bloc state from the previous tenant immediately.**
     - Store the newly issued `access_token`.
     - Render navigation strictly from `context.allowed_module_keys` and `context.platform.configuration.dashboard_widgets`.
5. **Handle Server Denials Gracefully:**
   - `403 PLATFORM_MODULE_FORBIDDEN` / `PLATFORM_ACCESS_DENIED` / `PLATFORM_DISABLED` → Show access-denied dialog and refresh `/auth/my-platforms`.
   - `402 SUBSCRIPTION_INACTIVE` → Show subscription renewal notice.
   - `401 SESSION_REVOKED` → Clear tokens and redirect to login.

## Reference Dart Contract

```dart
class PlatformContext {
  final String tenantId;
  final String tenantName;
  final String platformCode;
  final String platformName;
  final String dashboardRoute;
  final List<String> allowedModuleKeys;
  final List<String> blockedIndustryRoutes;

  bool canOpenModule(String moduleKey) => allowedModuleKeys.contains(moduleKey);
}
```
