# Chapino Webapp

An independent, Persian RTL frontend for the Chapino print-studio API. It covers the public storefront, the customer panel, and the staff back office in a single Vite + React + TypeScript application. It talks directly to the existing `/api/v1` backend contract and does not depend on, import from, or coordinate with any other Chapino frontend.

The visual direction is an editorial "paper & ink" print studio: warm cream paper, deep ink, vermilion/teal/ochre accents, hard borders, offset shadows, mono numerals, and numbered sections. A matching dark theme ("ink paper") can be toggled from the public header, the panel topbars, and the login page. Fonts are bundled locally through `@fontsource-variable/vazirmatn` and `@fontsource-variable/jetbrains-mono`; all other styling lives in `src/styles/app.css`.

## Requirements

- Node.js 20+ (verified with Node `24.19.0`, npm `11.17.0`)
- A running Chapino backend (default local target `http://127.0.0.1:8000`)

## Quick start

```powershell
cd C:\path\to\project\Chapino\webapp
npm install
Copy-Item .env.example .env   # optional; defaults work with the local dev proxy
npm run dev
```

The dev server listens on `http://localhost:5173` (strict port) and proxies every `/api` request to `VITE_PROXY_TARGET`, which defaults to `http://127.0.0.1:8000`. No backend credentials are stored in this app; session tokens are issued by the backend after login.

### Environment variables

| Variable | Default | Purpose |
| --- | --- | --- |
| `VITE_API_BASE_URL` | `/api/v1` | Base URL used by the browser for API calls. Keep `/api/v1` when serving the app same-origin behind a reverse proxy; set an absolute URL (for example `https://api.example.com/api/v1`) only when the API is on another origin. Backend-relative `/api/...` links (such as one-time download grants) follow the API origin via `resolveBackendUrl`. |
| `VITE_PROXY_TARGET` | `http://127.0.0.1:8000` | Backend target for the Vite development proxy. |

`.env.example` documents both variables. `.env` and local variants are git-ignored.

### Theme

The app defaults to the light theme. The moon/sun button switches between light and dark at runtime; the preference is stored in `localStorage` under `chapino.webapp.theme.v1` and applied through `data-theme="dark"` on `<html>` (plus `color-scheme` and the `theme-color` meta tag). An inline script in `index.html` applies a saved dark preference before first paint, and the dark design tokens/overrides live in `src/styles/app.css`.

### Scripts

| Command | Description |
| --- | --- |
| `npm run dev` | Start the Vite dev server with the `/api` proxy. |
| `npm run build` | Type-check with `tsc --noEmit` and produce the production bundle in `dist/`. |
| `npm run preview` | Serve the built `dist/` bundle on `http://localhost:4173` (strict port; requires an `/api` reverse proxy or absolute `VITE_API_BASE_URL` for real API calls). |
| `npm run typecheck` | TypeScript strict check only. |
| `npm test` | Run all Vitest suites once in `jsdom`. |
| `npm run test:watch` | Run Vitest in watch mode. |

`npm run build` is expected to report only the standard Vite warning that the single application chunk is larger than 500 kB after minification. It is emitted to `dist/`; no source maps are generated.

## Project structure

```text
webapp/
├─ index.html                 Persian RTL document shell
├─ src/
│  ├─ main.tsx                QueryClient, BrowserRouter, Toast/Theme/Auth providers
│  ├─ App.tsx                 Route tree and guards
│  ├─ api/
│  │  ├─ client.ts            fetch wrapper, session storage, refresh, idempotency, errors
│  │  ├─ hooks.ts             paginated/list/query helpers and param cleaning
│  │  ├─ labels.ts            Persian status maps, formatting helpers, report titles
│  │  └─ types.ts             API request/response types
│  ├─ app/navigation.ts       Permission-aware public/customer/staff navigation
│  ├─ auth/AuthContext.tsx    Session, `/users/me/`, permission set, login/logout
│  ├─ theme/ThemeContext.tsx  Light/dark theme state and persistence
│  ├─ components/
│  │  ├─ ui.tsx               Design-system primitives (buttons, fields, modal, badges…)
│  │  ├─ kit.tsx              QueryState, DataTable, ReasonDialog, downloads, sections
│  │  ├─ guards.tsx           RequireAuth/RequireCustomer/RequireStaff/permission guards
│  │  ├─ ResourceManager.tsx  Config-driven list/create/edit/delete/action engine
│  │  ├─ ThemeToggle.tsx      Accessible moon/sun theme toggle button
│  │  ├─ layout/              PublicLayout, PanelLayout
│  │  └─ toast.tsx            Toast region/provider
│  ├─ pages/
│  │  ├─ public/              Home, catalog, product, production methods, login, 404
│  │  ├─ customer/            Customer panel pages
│  │  └─ staff/               Staff console pages, shared helpers, StaffFormModal
│  ├─ styles/app.css          Custom design system and responsive RTL layout
│  └─ test/                   Setup, test utilities, smoke tests
├─ vite.config.ts             Dev server, `/api` proxy, build settings
└─ vitest.config.ts           jsdom test configuration
```

## Routes

### Public storefront (`PublicLayout`)

| Route | Page |
| --- | --- |
| `/` | Home page with categories, featured products, production methods, and policy transparency notes |
| `/catalog` | Catalog with search, category/method/availability filters, ordering, and pagination |
| `/catalog/products/:id` | Product detail and quote-request entry point |
| `/production-methods` | Production methods overview |
| `*` | Not-found page |

`/login` renders outside the public layout. It supports customer phone OTP and a two-step staff login (username/password → OTP), and only allows safe relative `next` redirects.

### Customer panel (`/app`, wrapped in `RequireCustomer`)

| Route | Page |
| --- | --- |
| `/app` | Dashboard with quote-first guidance, counters, recent orders and quotes |
| `/app/orders`, `/app/orders/:id` | Order list and detail (items, files, inspections, approvals, cancellation requests) |
| `/app/quotes`, `/app/quotes/:id` | Quote list and detail (accept/convert flow as permitted by backend) |
| `/app/quote-requests`, `/app/quote-requests/new`, `/app/quote-requests/:id` | Quote-request list, creation, detail |
| `/app/files`, `/app/files/upload`, `/app/files/:id` | Design files, chunked upload, versions and protected downloads |
| `/app/support`, `/app/support/new`, `/app/support/tickets/new`, `/app/support/tickets/:id`, `/app/support/conversations/:id` | Tickets, conversations, support request creation |
| `/app/notifications` | In-app notifications and read actions |
| `/app/reports` | Customer report catalog / CSV exports |
| `/app/profile` | Profile, addresses, contacts |
| `/app/organizations` | Customer organizations |

`RequireCustomer` redirects anonymous visitors to `/login?next=…` and blocks accounts without a customer profile with an explicit access-denied screen.

### Staff console (`/console`, wrapped in `RequireStaff`)

The sidebar and dashboard modules are filtered with the exact backend permission codenames. Every route is additionally guarded on the server-verified permission set from `/users/me/`.

| Route | Permission gate |
| --- | --- |
| `/console` | Any authenticated staff account (dashboard shows only permitted modules/counters) |
| `/console/orders`, `/console/orders/:id` | `orders.view_order` |
| `/console/quote-requests`, `/console/quote-requests/:id` | `pricing.view_pricequoterequest` |
| `/console/quotes`, `/console/quotes/:id` | `pricing.view_pricequote` |
| `/console/pricing` | `pricing.view_pricingrule` |
| `/console/customers`, `/console/customers/:id` | `customers.view_customer` |
| `/console/catalog` | `catalog.view_product` |
| `/console/files`, `/console/files/:id` | `files.view_designfile` |
| `/console/prepress` | `prepress.view_prepressinspection` **or** `prepress.view_prepressprofile` |
| `/console/production`, `/console/production/jobs/:id` | `production.view_productionjob` |
| `/console/machines` | `machines.view_machine` |
| `/console/inventory` | `inventory.view_inventory` |
| `/console/purchasing` | `purchasing.view_supplier` |
| `/console/finance` | `finance.view_finance` |
| `/console/delivery` | `delivery.view_shipment` |
| `/console/support` | `support.view_supportticket` **or** `support.view_conversation` **or** `support.moderate_content` |
| `/console/support/tickets/:id` | `support.view_supportticket` |
| `/console/support/conversations/:id` | `support.view_conversation` **and** `support.access_private_conversation` |
| `/console/notifications` | `notifications.view_notificationtemplate` **or** `notifications.view_notificationprovider` **or** `notifications.view_notificationdelivery` |
| `/console/reports` | `reports.view_report` (individual reports may require further domain permissions returned by the API) |
| `/console/audit` | `audit.view_auditlog` **or** `audit.view_securityevent` **or** `audit.view_dataaccesslog` |

Permission checks in the UI are usability and fail-closed routing aids; the backend remains the source of truth and all data isolation and authorization decisions are enforced server-side. Action-level permissions (for example create/edit/delete or workflow buttons) are also checked by `ResourceManager` and bespoke staff pages.

## API, auth, and contract notes

- **Base URL and paths:** all API calls go through `src/api/client.ts`. `VITE_API_BASE_URL` defaults to `/api/v1`. Paths already under `/api/...` (such as backend-provided `download_url` grants) are kept as backend-relative links unless an absolute API origin is configured.
- **Session storage:** the JWT pair and user summary are stored in `localStorage` under `chapino.webapp.session.v1`. The canonical user and permission list come from `GET /users/me/` after login, session restore, or token refresh. Logout calls the backend logout endpoint (when a refresh token exists) and always clears the local session.
- **Requests:** `apiFetch` attaches `Authorization: Bearer <access>` for session calls. Public and auth calls pass `auth: "none"` so no token is sent. JSON bodies are sent with `Content-Type: application/json`; `204` responses return `undefined`.
- **Token refresh:** a `401` on an authenticated call triggers a single-flight `POST /auth/token/refresh/` with `{ refresh }`. Concurrent requests share one refresh promise. The backend currently returns `{ access, refresh }`; the existing user summary is preserved. A `401`/`403` refresh failure clears the local session.
- **Idempotency:** mutating requests that require a unique request key pass `idempotency: true` (auto-generated UUID `Idempotency-Key` header) or an explicit key. Request bodies include `request_id` where the OpenAPI schema requires it. Admin CRUD endpoints whose schema has no `request_id` (catalog admin resources, customer groups, pricing configuration resources, and similar resources) use `withRequestId: false`; prepress profiles and other schema-bearing mutations keep the default. Notification mark-read endpoints have no request body schema and are sent without a body or idempotency header.
- **File uploads:** chunked uploads use multipart `PUT` requests to `…/upload-sessions/{id}/chunks/{index}/` with the binary part named `chunk`. Download grants are public one-time relative links resolved by `resolveBackendUrl`.
- **Protected downloads:** report exports and support attachments are fetched as authenticated blobs through `apiDownload` (which also handles a single refresh retry) and saved with a temporary object URL. They are not plain unauthenticated links.
- **Errors:** the backend error envelope `{ "error": { code, message, details, request_id } }` is parsed into `ApiError` with HTTP status, code, details, request id, and `Retry-After` framing. `faErrorMessage` maps known error codes (validation, auth/OTP, permissions, throttling, idempotency, state conflicts, upload checksum/session, fail-closed policy errors) to explicit Persian messages, and `fieldErrors` extracts per-field validation messages for forms. `ErrorNotice` shows the request id when present.
- **Pagination and lists:** DRF paginated envelopes and plain arrays are both tolerated (`extractItems`/`totalCount`). Resource lists send `page` on every request and the trimmed `search` term when present; search input is debounced.
- **Catalog filter semantics:** the public catalog sends the category UUID as `category`, while the production-method filter sends the method `code` as `production_method` (deep links use `/catalog?category=<uuid>&method=<code>`). This matches the backend `PublicProductFilter`, which resolves production methods by `ProductionMethod.code`.
- **Reports:** the report catalog endpoint returns a plain array. Report detail is server-computed for the requested date range. Export creation requests CSV and downloads use the authenticated download endpoint. Unsupported `xlsx`/`pdf` formats are not offered and any `export_format_unavailable` response is explained in Persian.
- **Notifications/support:** private conversation list/detail/messages require both conversation permissions and are disabled in the UI otherwise. Internal notes are clearly separated from customer-visible messages in staff screens.

## Fail-closed and no-simulation behavior

The frontend never invents financial or operational policy and does not simulate external services:

- Guest ordering is disabled; quote requests, orders, files, and support require login.
- Prices are never estimated or hard-coded in the storefront. Catalog cards say pricing is quote-based ("قیمت پس از استعلام"), and monetary amounts are only rendered from backend responses (quotes, orders, invoices, payments, reports). Money is displayed as integer Toman amounts from the API; no floating-point math is performed on money in the frontend.
- Online payment gateway flows are not offered. Staff can only record manually received payments/refunds/allocations where the backend and permissions allow it.
- Customer credit features fail closed; when the backend reports credit unavailable, the Persian error explains that the policy is disabled until officially enabled.
- Customer OTP login depends on a real SMS provider. If SMS delivery is unavailable, the login page shows the backend's explicit error and never displays, guesses, or simulates a code.
- Email/SMS notification delivery is fail-closed at the backend; in-app notifications are used, and provider/template screens explain that real external delivery is disabled.
- Report exports are CSV-only in this version; XLSX/PDF export buttons are not offered and unsupported-format responses are surfaced.
- Carrier operations, shipping provider setup, and delivery transitions are only available through backend endpoints with the required permissions; the UI does not fake tracking, dispatch, or delivery events.

## Tests

```powershell
npm test
```

Vitest runs in `jsdom` with Testing Library and `@testing-library/jest-dom`. All tests mock `fetch` and never contact a real backend or external service. The current suites (9 files, 61 tests) cover:

- `src/api/client.test.ts` — URL building including absolute API URLs, query cleaning, auth headers, `Idempotency-Key` reuse across a 401 refresh retry, single-flight refresh and refresh-failure session clearing, protected blob downloads, error envelope parsing, Persian error mapping, field errors.
- `src/api/labels.test.ts` — Persian/Latin digit normalization, Toman/byte/date formatting, status maps, notification event labels, report titles.
- `src/app/navigation.test.ts` — permission filtering for all/any permissions and nested route matching.
- `src/components/formUtils.test.ts` — form input conversion, datetime-local to ISO, JSON/form parsing, and edit clearing semantics.
- `src/components/guards.test.tsx` — login redirects with safe `next`, customer/staff separation, permission denial.
- `src/components/ResourceManager.test.tsx` — list/search/pagination requests, permission-gated controls, create validation and `request_id`/`Idempotency-Key` behavior, `withRequestId: false`, dynamic select options, edit clearing/datetime handling, edit/delete, form actions with server field errors, `onSelect`, confirm-with-reason and error toasts.
- `src/test/staff-forms.test.tsx` — staff quote-request validation/posting, order transition and revision validation before mutation, and the finance payment form omitting unsupported `notes`.
- `src/test/app-smoke.test.tsx` — public Home/Catalog/ProductCard smoke with unauthenticated public calls, production-method code deep links, fail-closed OTP login, two-step staff login, customer dashboard, permission-filtered staff console, and denied staff route.
- `src/test/theme.test.tsx` — default light theme, dark toggle with `data-theme`/`color-scheme`, localStorage persistence, and restoring a saved dark theme.

End-to-end testing against a live backend requires a migrated disposable database with seeded catalog and accounts. Do not point tests at production or destructively modify the shared development database; the frontend test suite itself is fully mocked.

## Notes for deployment

- Build with `npm run build` and serve `dist/` behind a same-origin reverse proxy that forwards `/api` to the backend, or build with `VITE_API_BASE_URL` pointing to the public API origin and ensure CORS is configured on the backend.
- Because the app uses client-side routing (`BrowserRouter`), configure the static host/proxy to fall back unknown non-`/api` paths to `index.html`.
- No credentials, API secrets, or provider keys belong in this application. Authentication is entirely delegated to the backend auth endpoints.
