# Chapino Frontend

Persian RTL customer and staff web application for the Chapino Django API.

## Run

```powershell
cd frontend
Copy-Item .env.example .env.local
npm install
npm run dev
```

The API adapter defaults to `http://127.0.0.1:8000/api/v1/`. Set
`CHAPINO_API` for another local API. `CHAPINO_ORIGIN` must match the browser
origin used during development. No secret is placed in a `NEXT_PUBLIC_*`
variable.

## Verification

```powershell
npm run check
npm run lint
npm test
npm run build
npm run e2e
```

The browser suite expects the Django development server at port 8000 and the
Next.js server at port 3000. It checks real catalog responses, protected-route
redirects, RTL layouts at 375/768/1440px, no horizontal overflow, login
validation, WebGL interaction, high-DPI canvas sizing, fullscreen and the static fallback. Four of the 14 Edge
tests intercept API responses to check cancellation controls for three staff
roles and customer withdrawal with an idempotent retry. The 13 unit tests cover permission matching,
availability, quote expiry, exact file-version approval, dynamic attributes,
money formatting, cancellation state, revision defaults and empty/error states.

For the full Django journey, use a dedicated local PostgreSQL database named
`chapino_frontend_qa` with the existing Django migrations applied. The fixture
pins the database name and checks the connected server before creating data.
Run a second built Next server from `frontend/`:

```powershell
$env:CHAPINO_API='http://127.0.0.1:8105/api/v1/'
$env:CHAPINO_ORIGIN='http://localhost:3105'
npm start -- --hostname 127.0.0.1 --port 3105
```

From the repo root in another terminal, run
`backend\.venv\Scripts\python.exe frontend\tests\journey.py`.
The fixture uses Django test settings, a test SMS outbox and a rolled-back
local PostgreSQL transaction. The browser checks quote conversion, chunked
upload, version approval, byte-for-byte private download, replacement,
cancellation withdrawal, staff approval and logout. Add `--pricing-only` to
stop after quote acceptance and logout. This test does not send real SMS.

## API boundary

`schema.json` is the OpenAPI snapshot generated from the local backend. The
read-only `contract.py` script regenerates it and creates `lib/contract.json`,
which drives staff operation visibility and form fields. `lib/api.ts` uses the
same contract for browser calls. `app/api/[...path]/route.ts` is the server
adapter: it holds access/refresh tokens in HttpOnly cookies, rotates refresh
tokens, forwards known OpenAPI operations and client-generated idempotency keys,
and streams private downloads without exposing the grant URL.

## Implemented workflows

- Anonymous catalog discovery, category/method/search/filter/sort, product
  detail and backend-defined dynamic attribute forms.
- Customer and staff OTP authentication, refresh rotation, logout and protected
  customer/staff workspaces.
- Customer quote requests, staff quote review actions, accepted quote conversion
  when the backend returns an active unexpired quote, and order status views.
- Cancellation requests, withdrawal and staff review controls, revision numbers
  pinned to the displayed order, and separate staff permissions for uploading
  and downloading ticket attachments. Django validates each operation.
- Resumable upload sessions with SHA-256, server chunk sizing, progress,
  private download grants, inspection results and approval bound to the exact
  file version.
- Staff resource lists, pagination, query filters, details, API-defined forms,
  exact permission gates and idempotent mutations across catalog, pricing,
  orders, prepress, production, inventory, purchasing, finance, delivery,
  CRM/support/notifications/reports and audit reads.
- Reduced-motion-aware Three.js studio with 11 selectable models, fullscreen
  inspection, angle reset, keyboard and drag controls, animated paper feed,
  category links and a static WebP
  preview when WebGL is unavailable.
- Nine local GLB assets supply the models (three prints share one paper mesh).
  Studio reflections use a Poly Haven HDR panorama. Original creators, source
  links, licenses and modifications are listed in `public/studio/credits.txt`.
  The models are illustrative, not scans of Chapino inventory.

## Deliberate limitations

The backend documentation says guest ordering, real SMS/email/carrier/payment,
refund execution, tax/VAT, credit, shipping formulas, seeded tariff data and
several production transitions are disabled or unresolved. The frontend keeps
these capabilities disabled or displays the authoritative backend response. It
does not calculate prices, invent stock, simulate payment, expose a public
file URL, or grant permissions in the browser.

The development backend prints OTP messages to its console. The browser cannot
read that console; enter the code shown by Django during local development.

## Structure

- `app/`: App Router pages, server API adapter and global styles
- `components/`: customer UI, admin workspace, forms, files and Three.js scene
- `lib/`: OpenAPI types, contract, API client, domain rules and Persian labels
- `tests/`: unit and Playwright browser verification
- `contract.py`: read-only local OpenAPI/permission metadata generator
