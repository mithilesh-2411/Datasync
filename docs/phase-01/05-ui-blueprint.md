# 05B — UI Blueprint

> Part B of [05-api-ui-blueprint.md](05-api-ui-blueprint.md). Normative for Phases 4–11.  
> The UI is plain HTML5, CSS3, and ES2022 modules with vendored Bootstrap 5.3, Bootstrap Icons, Chart.js 4, and locally hosted fonts. There is no build step, no CDN request, and no inline script.

---

## 1. Design direction

**Concept: “Control Room Ledger.”** The interface should feel like a calm operations desk for financial and operational evidence: warm paper-toned work surfaces, a deep evergreen navigation rail, sharp rules and tabular figures, and amber accents that behave like tick marks in a ledger. It should look deliberately designed for reconciliation work — not like a generic admin template with a purple gradient.

### 1.1 Signature elements

1. **Ledger rail** — a persistent deep evergreen sidebar with grouped navigation, a narrow amber indicator on the active item, and a small workspace identity block at the top.
2. **Evidence-first content** — every result shows a human-readable key plus original values; monospaced `key chips` make identifiers and record keys scannable without turning tables into code editors.
3. **Status stamps** — every status is an icon + text label + tinted surface, never a bare colored dot. Color accelerates recognition; the icon and words carry the meaning.
4. **Ruled surfaces** — cards and section headers use fine 1 px rules, small radii, and restrained shadows. No glassmorphism, floating blobs, neon glows, or decorative chart junk.
5. **Split-screen entry** — Login and Registration use an editorial brand panel with a simple ledger-line motif and a focused form card. On small screens the brand panel collapses into a compact masthead.
6. **Operational density** — tables are compact and readable, actions are placed where the decision happens, and detail is disclosed progressively (summary → row expansion → case page).

### 1.2 Design principles

| Principle | What it means in practice |
|---|---|
| Evidence before decoration | Raw values, row numbers, timestamps, and differences are never hidden behind decorative cards or truncated without a way to expand. |
| One clear next action | Upload → Map → Reconcile → Investigate → Report flows always show the next available step, including from empty states. |
| Permission-aware, not permission-guessing | Controls the role cannot use are hidden or replaced by a read-only explanation; the API remains the source of truth. |
| Truthful states | Loading, empty, error, queued, running, failed, and truncated states are distinct. A zero is never shown for data that has not loaded. |
| Dense but breathable | Information-rich tables use spacing, alignment, and hierarchy instead of oversized type or excessive whitespace. |
| Calm about failure | Errors explain what happened, whether anything changed, and what to do next; technical details stay behind a request ID. |
| Source data is sacred | The UI states that reconciliation never modifies uploaded files and that reports are generated from stored results. |

---

## 2. Visual system and tokens

All colors, spacing, radii, and typography are declared once in `frontend/assets/css/tokens.css` and consumed through custom properties. Bootstrap variables are mapped to these tokens; page CSS never uses raw hex values.

### 2.1 Color tokens

| Token | Light theme | Dark theme | Primary use |
|---|---|---|---|
| `--ds-canvas` | `#F4F0E6` | `#0A1411` | Application background |
| `--ds-surface` | `#FFFCF6` | `#101D18` | Cards, tables, forms, top bar |
| `--ds-surface-2` | `#F8F2E6` | `#162620` | Table headers, subtle bands, hover |
| `--ds-ink` | `#14231F` | `#EAF2ED` | Primary text |
| `--ds-ink-muted` | `#4F625C` | `#A9BBB3` | Secondary text, helper copy |
| `--ds-border` | `#D6CEBD` | `#293C34` | Dividers, table borders, input borders |
| `--ds-border-strong` | `#AFA592` | `#415B50` | Emphasized borders, chart axes |
| `--ds-rail` | `#0D2B24` | `#07110E` | Sidebar background |
| `--ds-rail-2` | `#123A31` | `#0D1D18` | Sidebar hover / active surface |
| `--ds-rail-ink` | `#E8F1EC` | `#EAF2ED` | Sidebar primary text |
| `--ds-rail-muted` | `#A7C0B6` | `#96AEA4` | Sidebar secondary text |
| `--ds-primary` | `#0B5D52` | `#5FC9B7` | Primary action background, links, active controls |
| `--ds-primary-hover` | `#08483F` | `#7AD7C7` | Primary hover |
| `--ds-primary-ink` | `#FFFFFF` | `#05201B` | Text on primary |
| `--ds-accent` | `#C97A14` | `#F0B45B` | Decorative ticks, chart accent, non-text emphasis |
| `--ds-focus` | `#0B5D52` | `#7DD3C4` | Focus outline on light surfaces |
| `--ds-focus-on-rail` | `#F2B65A` | `#F2B65A` | Focus outline inside the ledger rail |

**Status tokens** are pairs of foreground and tinted background:

| Meaning | Light foreground / background | Dark foreground / background |
|---|---|---|
| Success, matched, resolved, ready | `#14633F` / `#E3F3EA` | `#7DD9A8` / `#123326` |
| Warning, mismatched, reopened, mixed types | `#8A4F05` / `#FBEED9` | `#F2C170` / `#3A2A12` |
| Danger, missing, invalid, failed, destructive | `#9F2A22` / `#F9E7E4` | `#F4A29B` / `#3B1C1A` |
| Information, in progress | `#1D5D8C` / `#E7F1F8` | `#8CC8EF` / `#142B3A` |
| Duplicate | `#5E3A84` / `#F0E8F7` | `#CBB0E8` / `#2C2038` |
| Neutral, closed, queued, unprocessed | `#4F625C` / `#ECE8DE` | `#C2D0C9` / `#22332C` |

Rules:

- Body and helper text use `--ds-ink` / `--ds-ink-muted`; status colors are used for text only on their matching tinted background.
- Amber (`--ds-accent`) is never used for small text on light surfaces; it is for ticks, chart series, and decoration. Emphasis text uses `--ds-ink` or a status foreground.
- Every normal-size text/background pair is checked for at least 4.5:1 contrast in Phase 11; large text and UI boundaries meet at least 3:1, with focus indicators clearly visible against both adjacent colors.
- Meaning never depends on color alone; icons and labels are always present.
- Charts use a fixed, theme-aware series palette plus a legend and an accessible data table; colors are not the only way to identify a series.

### 2.2 Typography

| Role | Family | Size / line-height | Weight |
|---|---|---|---|
| Page title | Manrope | 28 / 34 px (mobile 24 / 30) | 700 |
| Section heading | Manrope | 20 / 26 px | 650 |
| Card / panel heading | Manrope | 16 / 22 px | 650 |
| Body | Manrope | 14 / 22 px | 400–500 |
| Helper / meta | Manrope | 12.5 / 18 px | 400–500 |
| Table header | Manrope, uppercase, tracked 0.04em | 11.5 / 16 px | 700 |
| KPI value | JetBrains Mono | 32 / 36 px | 600 |
| Key chip, counts, identifiers, timestamps in detail panels | JetBrains Mono | 12.5–13 / 18 px | 400–500 |

- Fonts are vendored as `woff2` files with their OFL license texts under `frontend/assets/vendor/fonts/`. System fallbacks are `system-ui, sans-serif` and `ui-monospace, monospace`.
- Numeric table columns use `font-variant-numeric: tabular-nums` and right alignment; identifiers and record keys use the mono stack.
- Avoid all-uppercase body copy. Uppercase labels are reserved for table headers and small eyebrows.

### 2.3 Spacing, shape, and elevation

- Spacing scale: `4, 8, 12, 16, 24, 32, 48, 64` px. Page gutter is 24 px on desktop, 16 px on mobile.
- Sidebar width: 248 px at ≥ 1200 px, 224 px at 992–1199 px; off-canvas drawer below 992 px. Top bar: 64 px.
- Content maximum width: 1600 px, fluid below; dense tables may use the full content width.
- Radii: 4 px inputs and small buttons, 8 px cards and panels, 999 px only for badges and key chips. No card-within-card nesting more than one level deep.
- Elevation: surfaces are separated by borders, not shadows. A single soft shadow is allowed for dropdowns, popovers, modals, and the off-canvas sidebar.
- Background pattern: a faint ruled-line texture may appear only in the auth brand panel and dashboard header strip, built in CSS/SVG with no external image and disabled in print.

### 2.4 Motion

- Standard transition is 120–160 ms ease-out for hover, focus, and disclosure. No looping decorative animation.
- Running jobs may use a subtle spinner; under `prefers-reduced-motion: reduce`, all transforms/animations are disabled and state is conveyed by icon and text only.
- Route changes do not animate the whole page. Toasts auto-dismiss after 5 seconds (8 seconds for errors) and are always dismissible.

---

## 3. Component language

### 3.1 Application shell

| Region | Contents | Behavior |
|---|---|---|
| Ledger rail (`<nav aria-label="Primary">`) | Brand mark and name; active-organization name; grouped navigation; compact footer with user initials, name, and role | Sticky full height on ≥ 992 px; off-canvas drawer with backdrop, focus trap, Escape-to-close and trigger `aria-expanded` below 992 px. |
| Top bar | Menu button (mobile), breadcrumb or section context, organization switcher, theme toggle, user menu | Sticky below the top edge; no fake global search. |
| Main (`<main id="main-content">`) | Page header, content | Begins with a skip link target; route changes move focus to the page `<h1>` and update `document.title`. |
| Overlay roots | Modal container, toast region (`aria-live="polite"`), off-canvas | One modal at a time. Toasts never contain the only copy of an error; forms also show inline errors. |

**Organization switcher.** A button showing the active organization name and role with a chevron; opening reveals a scrollable list of accessible organizations with search when there are more than eight. Selecting one updates `datasync.active_organization_id` in `localStorage`, refreshes the current page data with the new `X-Organization-Id`, and shows a toast “Working in <name>.” Accessible organizations come from `GET /organizations` (all organizations for Super Admin, memberships for everyone else). If the stored organization is no longer accessible, fall back to the first accessible organization, or show the No Workspace state if none exists.

**Roles shown in the UI.** The role chip reads `Super Admin` when the user's system role applies to the active context; otherwise it shows the organization membership role (`Administrator`, `Analyst`, `Viewer`). On organization-management pages the role applies to the organization in the path, not the active organization.

### 3.2 Navigation and permissions

Sidebar groups and routes:

| Group | Label | Route | Visible to |
|---|---|---|---|
| Overview | Dashboard | `#/dashboard` | All authenticated users with an active organization |
| Reconcile | Datasets | `#/datasets` | All with an active organization |
| Reconcile | Column Mappings | `#/mappings` | All with an active organization |
| Reconcile | Reconciliation | `#/reconciliation` | All with an active organization |
| Reconcile | Exceptions | `#/exceptions` | All with an active organization |
| Reconcile | Reports | `#/reports` | All with an active organization |
| Govern | Organizations | `#/organizations` | All authenticated users |
| Govern | Users | `#/users` | Super Admin only |
| Govern | Audit Logs | `#/audit-logs` | Super Admin and organization Administrator (active org) |
| Footer | Account Settings | `#/settings` | All authenticated users |

The `New reconciliation` action in the top bar appears on workspace pages for Super Admin, Administrator, and Analyst and links to `#/reconciliation/new`. A Viewer never sees mutation actions; direct navigation to an unauthorized route renders the Forbidden state without calling the protected action endpoints.

### 3.3 Buttons, links, and menus

- **Primary** (`btn ds-btn-primary`): one per view or form, filled with `--ds-primary`. Examples: Sign in, Upload dataset, Run reconciliation, Save mapping, Generate report.
- **Secondary**: surface background with a strong border. **Quiet**: text/icon only for low-risk row actions. **Danger**: filled danger style only for confirmed destructive actions (delete dataset/mapping, remove member); other destructive triggers are danger-outlined.
- Buttons show a spinner and a progress verb while busy (`Signing in…`, `Uploading…`, `Running…`, `Generating…`) and are disabled to prevent double submission. They never show loading without an in-flight request.
- Icon-only buttons (dismiss, show password, theme toggle) have an accessible name and a tooltip. Actions that are not available include a reason in surrounding text or `title`, not a silent dead button.
- Dropdown menus use Bootstrap’s accessible dropdown behavior; menu items are real buttons or links, with keyboard navigation and Escape handling.

### 3.4 Forms

- Every control has a persistent visible `<label>` (no placeholder-only fields), optional helper text, and an error slot connected with `aria-describedby`; invalid controls set `aria-invalid="true"`.
- Text inputs are at least 40 px tall (44 px on touch breakpoints); selects and textareas follow the same style. Required fields are marked in text (“Required”), not only with an asterisk.
- Validation happens on blur for format rules and on submit for the whole form; after the first submit attempt, errors update as the user fixes them. Server `422` details are mapped to fields by `details[].field`; unmapped or cross-field errors appear in a form-level alert.
- `autocomplete` is set correctly: `name`, `email`, `username`, `current-password`, `new-password`, `organization`. Passwords are never prefilled except by the browser’s password manager and never logged or placed in URLs.
- Submit buttons are disabled only while the request is in flight; invalid forms are allowed to submit so errors are announced and focus moves to the first invalid field.
- Date inputs use native `<input type="date">` for date-only filters; values are interpreted as UTC by the API as documented. Date-time displays use the browser’s local time zone with an explicit UTC tooltip (`title` and a visible “UTC” hint in detail panels).

### 3.5 Tables and pagination

- Tables live in a horizontally scrollable wrapper with `tabindex="0"` and an accessible label for keyboard scrolling. Column headers are `<th scope="col">`; sortable headers are buttons with `aria-sort`.
- The first column is the primary link to the record. Rows are not clickable-only; every row action is a real button/link.
- Page size options: 10, 20, 50, 100; default 20 (25 for dataset preview, per the API). Pagination shows “Showing X–Y of Z,” previous/next buttons, and a compact page list. Changing filters or page size resets to page 1.
- Table states: a skeleton with the correct column count while loading; an empty state with one next action; an error state with Retry and the request ID; a stale-data banner if a refresh fails after data was loaded.
- Long values are clamped to two lines with an explicit “Show value” disclosure; opening it reveals the full raw text in a scrollable block using safe text rendering.
- On small screens, wide tables scroll; the page itself never scrolls horizontally. Stacked summary cards replace dense tables only on the Dashboard and detail headers, not on list pages.

### 3.6 Status language

Every status uses `icon + label` and the matching token pair:

| Domain | Value | Label | Icon (Bootstrap Icons) | Tone |
|---|---|---|---|---|
| Job | `queued` | Queued | `hourglass-split` | neutral |
| Job | `running` | Running | `arrow-repeat` | info |
| Job | `completed` | Completed | `check2-circle` | success |
| Job | `failed` | Failed | `x-octagon` | danger |
| Result | `matched` | Matched | `check2-circle` | success |
| Result | `mismatched` | Mismatched | `exclamation-diamond` | warning |
| Result | `missing_in_a` | Missing in A | `box-arrow-right` | danger |
| Result | `missing_in_b` | Missing in B | `box-arrow-left` | danger |
| Result | `duplicate` | Duplicate key | `copy` | duplicate |
| Result | `invalid` | Invalid data | `slash-circle` | danger |
| Result | `unprocessed` | Unprocessed | `question-circle` | neutral |
| Exception | `open` | Open | `circle` | info |
| Exception | `in_progress` | In progress | `hourglass-split` | info |
| Exception | `resolved` | Resolved | `check2-circle` | success |
| Exception | `reopened` | Reopened | `arrow-counterclockwise` | warning |
| Exception | `closed` | Closed | `lock` | neutral |
| Report | `ready` | Ready | `file-earmark-check` | success |
| Report | `failed` | Failed | `file-earmark-x` | danger |

Exception categories are rendered as plain text labels (`Field mismatch`, `Missing in A`, `Missing in B`, `Duplicate key`, `Invalid data`, `Unprocessed`) with an icon matching the related result; they do not repeat the result badge unless both are meaningful in context. Upload warning codes use `exclamation-triangle` for `mixed_types` and `dash-circle` for `empty_column`.

### 3.7 Cards, KPIs, and charts

- **KPI card**: label, large tabular value, optional small context line; no decorative chart inside unless it directly clarifies the metric. For no data, show “—” and a short explanation, never `0` or `0%` for an undefined rate.
- **Chart card**: heading, short description, chart canvas in a fixed-height responsive container, and a “View data table” disclosure with the same values in a real `<table>`. Chart.js is instantiated with theme-derived colors; on theme change charts are destroyed and rebuilt with new colors. Charts include `aria-label` summaries, and the data table is the accessible equivalent.
- **Definitions**: terms such as “Success rate” and “Records processed” use inline helper text or a focusable info icon with accessible tooltip; the formula is stated in the Dashboard methodology disclosure.

### 3.8 Feedback, dialogs, and errors

| Pattern | Use | Rules |
|---|---|---|
| Inline field error | Validation on a single field | Plain text under the control, icon + message, `aria-invalid`. |
| Inline alert | Form-level or section-level problem | Bootstrap alert styled with tokens; includes retry or next step where useful. |
| Toast | Success confirmation for a completed mutation | Short, named outcome; focus does not move; also reflect the new state in the page. |
| Empty state | No records, no search matches, or no access yet | Distinct copy for “nothing exists” vs “no matches for these filters”; include Clear filters or a create/upload action when permitted. |
| Confirmation dialog | Destructive or far-reaching actions | Names the object and consequence; initial focus on Cancel; Escape cancels; focus returns to trigger. |
| Full-page state | 404, Forbidden, offline/API unavailable | Calm title, explanation, primary recovery link, request ID when available. |
| Banner | Persistent context: queued job, truncated PDF, source immutability | Dismissible only if it is informational; truncation and data-loss warnings stay visible. |

Global error handling maps the API error catalog: `401` → clear session state and redirect to Login with a return route; `403` → Forbidden or inline permission message; `404` → Not-found state; `409` → specific inline/modal message (for example invalid transition or last administrator) with the conflict explained; `410` → “Report file is no longer available”; `413` → upload size guidance; `422` → field errors or validation panel; `429` → countdown using `Retry-After`; `5xx` → safe generic message with request ID and Retry. No screen displays raw exception text or stack traces.

### 3.9 Raw value rendering

Source values may contain HTML-like text, leading `=`, leading zeros, tabs, and long whitespace. They are always inserted with `textContent` or attribute-safe builders. In tables, values render in a mono style with `white-space: pre-wrap`, clamped by CSS with an explicit expansion control. Empty stored cells display a muted italic `Empty` label; the literal string `"Empty"` is visually distinguished by using a monospace plain style when it came from the file. Copy actions copy the exact raw value and confirm with a toast.

---

## 4. Information architecture and routing

### 4.1 The 14 pages

| # | Page | Route(s) | Minimum access | Primary API calls |
|---:|---|---|---|---|
| P01 | Login | `/login.html` | Public | `POST /auth/login`, `GET /auth/me` |
| P02 | Registration | `/register.html` | Public | `POST /auth/register`, `GET /auth/me` |
| P03 | Dashboard | `#/dashboard` | Any authenticated user with an active organization | `GET /dashboard` |
| P04 | Organization Management | `#/organizations`, `#/organizations/:orgId` | Any authenticated user (view); create for Super Admin or any Administrator; edit/members for Super Admin or Administrator of that organization | `GET/POST /organizations`, `GET/PATCH /organizations/{id}`, member endpoints |
| P05 | Dataset Management | `#/datasets`, `#/datasets/:datasetId` | Any organization role (view); upload/rename/delete for Super Admin, Administrator, Analyst | `GET /datasets`, `GET/PATCH/DELETE /datasets/{id}`, preview |
| P06 | Dataset Upload | `#/datasets/upload` | Super Admin, Administrator, Analyst | `POST /datasets/upload` |
| P07 | Column Mapping | `#/mappings`, `#/mappings/new`, `#/mappings/:mappingId/edit`, `#/mappings/:mappingId` (read-only) | Any role (view); create/edit/duplicate/delete for Super Admin, Administrator, Analyst | `/mappings` CRUD, duplicate |
| P08 | Reconciliation Configuration | `#/reconciliation/new` | Super Admin, Administrator, Analyst | `GET /mappings`, `GET /datasets`, `GET /datasets/{id}`, `POST /reconciliation` |
| P09 | Reconciliation Results | `#/reconciliation`, `#/reconciliation/:jobId` | Any organization role (view); creating jobs as above | `GET /reconciliation`, `GET /reconciliation/{id}`, results |
| P10 | Exception Management | `#/exceptions`, `#/exceptions/:exceptionId` | Any role (view); assign/status/comment for Super Admin, Administrator, Analyst | exception list/detail/patch/comments |
| P11 | Report Management | `#/reports` | Any role (view/download); generate for Super Admin, Administrator, Analyst | `/reports`, download |
| P12 | User Management | `#/users` | Super Admin | `GET /users`, `PATCH /users/{id}` |
| P13 | Audit Logs | `#/audit-logs` | Super Admin, organization Administrator | `GET /audit-logs` |
| P14 | Account Settings | `#/settings` | Any authenticated user | `/auth/me`, `/auth/change-password`, `GET /organizations` |

### 4.2 Routing rules

- `login.html` and `register.html` are separate lightweight documents that load the token-free auth bootstrap, shared tokens/components CSS, and their page module. They redirect to `index.html#/dashboard` if `GET /auth/me` succeeds.
- `index.html` is the only application shell. All authenticated pages are hash routes handled by `router.js`; the page never reloads between routes.
- `/` resolves to `#/dashboard` when an active organization is available, otherwise to `#/organizations`; with no accessible organization, the No Workspace state is shown inside the shell.
- List views keep `page`, `page_size`, `sort_by`, `sort_order`, and filters in the hash query string (for example `#/exceptions?status=open&page=2`), so refresh, back/forward, and copied links restore the view. Values are validated against the same allowlists as the API before use.
- Unknown routes render a NotFound page inside the shell if authenticated and as a standalone page otherwise.
- Route guards run in this order: authenticated → destination access → active organization (if the route is org-scoped) → page render. An unauthorized direct URL is not fetched.
- Document title format: `<Page> · DataSync Enterprise`. On navigation, focus moves to the page `<h1>` (`tabindex="-1"`) and the route is announced through the live region.

### 4.3 Authentication and workspace bootstrap

1. `theme-init.js` applies the stored or OS-preferred theme before first paint.
2. `app.js` calls `GET /auth/me`. `200` yields `{user, memberships}` in memory; `401` redirects to `login.html?returnTo=<encoded hash route>` after preserving only an internal return route.
3. If authenticated, the app calls `GET /organizations` to build the switcher. The stored `datasync.active_organization_id` is used if it is still accessible; otherwise the first accessible organization is selected.
4. API requests to org-context endpoints use `api.org(path, options)` which adds `X-Organization-Id` from in-memory active organization state. If no organization is active, those requests are not made and the No Workspace panel explains why.
5. Logout calls `POST /auth/logout` with the CSRF header, clears in-memory state and sensitive UI data, then navigates to `login.html`. It succeeds even if the token was already expired; network failure shows a retry message and does not pretend the session ended.
6. Returning from login uses only an internal hash route; external URLs or schemes are ignored.

### 4.4 Responsive behavior

| Breakpoint | Layout |
|---|---|
| < 576 px | Single column; auth brand becomes a compact masthead; page actions wrap beneath the title; filters open in an off-canvas sheet; tables scroll horizontally; KPI cards stack or use a two-column grid if each remains legible. |
| 576–991 px | Ledger rail becomes an off-canvas drawer; top bar shows menu, organization switcher, theme, and user menu; charts may stack. |
| 992–1199 px | Persistent rail at 224 px; two-column dashboard grid; detail pages use a main column plus a 320 px action panel where space permits. |
| ≥ 1200 px | Persistent rail at 248 px; dashboard 12-column grid; case detail uses a 3:1 split between evidence and workflow panel. |

Touch targets are at least 44 × 44 px on touch layouts. Dialogs become bottom sheets or full-screen on narrow screens. No horizontal scrolling occurs at the document level between 360 px and 1920 px.

## 5. Page specifications

Each page below follows the shared shell, components, and error handling from sections 3–4 unless stated otherwise. “Minimum access” lists the lowest role that can open the page; controls always mirror the backend permission matrix.

### P01 — Login

| Attribute | Specification |
|---|---|
| Route | `/login.html`; query `returnTo` (internal hash route only) and optional `reason=expired\|password_changed` |
| Purpose | Authenticate an existing user and open their workspace. |
| Access | Public; an already-authenticated visitor is redirected to the resolved workspace route. |

**Layout.** Split screen: the left 44% is the brand panel with the ledger rail background, wordmark, a stat-free headline (“Every row accounted for.”), three short capability lines (immutable evidence, explicit comparison rules, auditable exception trail), and a subtle CSS-drawn ledger-line motif. The right side holds a single form card, maximum 420 px wide: eyebrow “Welcome back,” `<h1>Sign in to your workspace</h1>`, short supporting line, form, then the link “New to DataSync? Create an organization account.”

**Form.**

- Email (`type=email`, `autocomplete=username`, required, maxlength 254) and password (`autocomplete=current-password`, required, maxlength 128) with a show/hide password button (`aria-pressed`, accessible label changes between “Show password” and “Hide password”).
- Primary button “Sign in” becomes “Signing in…”. 
- An informational note below the button: “Sessions are short-lived. Signing out ends this session on this device.”

**States and errors.**

- If `reason=expired`, show an info alert: “Your session ended. Sign in again to continue.” If `reason=password_changed`, show “Your password was changed. Sign in again with your new password.” Do not show either notice on ordinary first visits.
- `401 invalid_credentials` → form-level alert “Email or password is incorrect.” Both fields receive `aria-invalid="true"` without revealing which failed; focus moves to email. Password is cleared.
- `429 rate_limited` → alert with the wait time derived from `Retry-After`, button disabled until the countdown reaches zero, live countdown text.
- `403 origin_not_allowed` → “This page is not allowed to sign in from its current address.” Other network/5xx errors → generic alert with Retry and request ID.
- On success, fetch `/auth/me`, load organizations, select the stored or first accessible organization, and navigate to `returnTo` only if it is a permitted internal route; otherwise `#/dashboard`. Show no toast that could mask a failed navigation.

**Accessibility.** One `<h1>`; labels persistent; left panel content is secondary and hidden from the accessibility tree on small screens where it collapses to a compact masthead. Autofocus goes to email only when the field is empty. Errors are announced via the form alert and field descriptions.

---

### P02 — Registration

| Attribute | Specification |
|---|---|
| Route | `/register.html` |
| Purpose | Create a regular user, a new organization, and the registrant's Administrator membership in one step. |
| Access | Public; already-authenticated visitors are redirected to the workspace. |

**Layout.** Same split-screen entry as Login, with the form card widened to 480 px. Heading: “Create your workspace.” Supporting copy: “You'll be the Administrator of a new organization. No credit card, no setup wizard — you can invite teammates after your account exists.”

**Form.**

- Full name (`autocomplete=name`, 2–150 after trim).
- Work email (`type=email`, `autocomplete=email`, max 254).
- Organization name (`autocomplete=organization`, 2–150 after trim).
- Password (`type=password`, `autocomplete=new-password`, 12–128) with show/hide toggle and a live policy checklist: 12–128 characters, uppercase letter, lowercase letter, number, special character. The checklist uses icon + text and updates on input.
- Confirm password (client-only; must equal password; never sent to the API).
- No role selector exists. An info line explains that Super Admin is a platform role granted only by an existing Super Admin.
- Primary button “Create account” becomes “Creating workspace…”. Link: “Already have an account? Sign in.”

**States and errors.**

- Client checks required fields, password policy, and confirmation match; server remains authoritative.
- `409 email_already_registered` → inline error on email: “An account already uses this email. Sign in instead.” with a link to Login.
- `422 validation_error` → map `details[].field` to controls (`full_name`, `email`, `organization_name`, `password`).
- `429 rate_limited` → countdown derived from `Retry-After`, as on Login.
- Password fields are cleared after any server response; other entered values remain.
- On `201`, fetch `/auth/me` and organizations, set the newly created organization active, and go to `#/dashboard`.

**Accessibility.** The policy checklist is associated with the password field via `aria-describedby`; status changes are concise. Confirm-password mismatch is announced after blur and on submit. No CAPTCHA or third-party widget is present.

---

### P03 — Dashboard

| Attribute | Specification |
|---|---|
| Route | `#/dashboard` |
| Purpose | Show organization-wide reconciliation health and a time-windowed operational trend. |
| Access | Any authenticated organization role; Super Admin in the active organization. |
| API | `GET /dashboard?days=<7–365>&scenario=<enum>`; `GET /auth/me` supplies the user's name for the greeting. |

**Header.** Eyebrow “Control room,” `<h1>Good morning, Ada</h1>` (time-of-day greeting using local time and the user's first name), and a subline naming the active organization. Right side: period select (Last 7 days, Last 30 days default, Last 90 days, Last 365 days; custom integer 7–365 in a small popover), scenario select (All scenarios plus the five scenario labels), and Refresh button. Changing period or scenario updates the hash query (for example `#/dashboard?days=90&scenario=financial`) and reloads data; the previous request is aborted if still running.

**Summary strip (“All time · whole organization”).** This section never changes with the period or scenario filters. It contains four KPI cards and a classification ledger:

1. **Overall success rate** — `summary.success_rate` formatted `94.40%` or “—” with helper “Matched result groups ÷ all result groups.” When null: “No evaluated result groups yet.”
2. **Records processed** — `summary.total_records_processed` with helper “Rows from both datasets in completed jobs.” Secondary text: `completed_jobs` completed of `total_jobs` jobs.
3. **Open exceptions** — `summary.open_exceptions` with helper “Open, in progress, or reopened.”
4. **Resolved exceptions** — `summary.resolved_exceptions` with helper “Resolved or closed.”

Below them, the **Classification ledger** panel presents `result_groups` as the total and one compact stat per classification in fixed order: Matched, Mismatched, Missing in A, Missing in B, Duplicate, Invalid, Unprocessed. Missing is the sum of the two missing rows (`summary.missing`), and each tile shows icon + label + value. Selecting a row navigates to Exceptions with the matching category filter for mismatched, missing sides, duplicate, invalid, or unprocessed. Matched has no exception link and is not clickable. If `result_groups` is 0, show “No completed results yet” with a link to `#/reconciliation/new` for users who can create jobs.

**Windowed analytics (“Last N days”, scenario shown when filtered).**

- **Volume and success trend** (Chart.js mixed chart): bars for daily `records_processed` on the left axis and a line for daily `success_rate` on the right axis (0–100, `spanGaps: false` so days with no results show gaps). X axis uses short local date labels; tooltips show full date, `jobs_completed`, `records_processed`, `result_groups`, `matched`, `mismatched`, `missing`, `duplicate`, and the day's success rate or “—”. Empty window: a zero-data state inside the card, with the axes hidden and text “No completed jobs in this window.”
- **Classification mix** (Chart.js horizontal bar chart): the seven all-time summary classification counts, fixed order, colored with the status palette, with value labels. This chart deliberately uses summary totals because the trend endpoint does not return invalid or unprocessed counts; the card subtitle says “All completed jobs.” Each bar has a text label and count so color is not the only cue.
- **Exception distribution** (Chart.js doughnut): `exception_distribution` for exceptions created in the window (filtered by scenario when selected), fixed category order, with a legend showing label and count, including zeros. Center text shows the window exception total. Empty state: “No exceptions created in this window.”

Every chart card has a “View data table” disclosure rendering the same data as a real table with caption. Charts are destroyed and rebuilt on theme change and resized with the container.

**Lists.**

- **Recent jobs** — up to five jobs from the window matching the scenario, newest first: name link, status badge, dataset A → dataset B names, created time, success rate or “—”. Section link “All reconciliation jobs” → `#/reconciliation`. Empty copy depends on whether any jobs exist; if summary `total_jobs` is zero, “Run your first reconciliation” for permitted roles, otherwise “No jobs in this window.”
- **Recent activity** — up to eight audit entries from the window, newest first: actor name or “System,” summary, action in muted mono, relative time with absolute time in `title`. If the user can view audit logs, “Open audit logs” links to `#/audit-logs`; others see the feed read-only without a dead link. Empty: “No recorded activity in this window.”

A footer disclosure “How these numbers are calculated” states the formulas from sections 11 of the API blueprint: all-time summary, completed jobs only, open/resolved status groups, scenario scope, UTC day boundaries, and success rate `ROUND_HALF_UP`. A data-freshness line shows “Updated <local time> from generated_at.”

**States.** Initial load uses KPI skeletons and chart-card skeletons with fixed heights to prevent layout shift. A failed request shows a full-section error with Retry and request ID; if a filter refresh fails after data loaded, retain the current data with a stale-data banner (“Could not refresh. Showing data as of <time>.”). The Refresh button has a busy state. `aria-busy` is set on the results region, and only the freshness line is a polite live region.

---

### P04 — Organization Management

| Attribute | Specification |
|---|---|
| Routes | `#/organizations` (list) and `#/organizations/:orgId` (profile and members) |
| Purpose | View accessible organizations; create organizations; manage profile and membership for organizations the user administers. |
| Access | List/detail visible to any authenticated user for organizations they belong to (Super Admin: all). Create for Super Admin or a user who holds `administrator` in at least one organization. Edit profile and membership for Super Admin or an Administrator of the organization in the path. |
| APIs | `GET/POST /organizations`, `GET/PATCH /organizations/{id}`, `GET/POST /organizations/{id}/members`, `PATCH/DELETE /organizations/{id}/members/{user_id}` |

**List (`#/organizations`).**

- Header “Organizations” with supporting copy “Each organization is a separate workspace with its own data, members, and audit trail.” Primary action “Create organization” appears for permitted users.
- Query-driven controls: search, sort (`Name` default or `Newest`), pagination. Table columns: Organization (name link + description snippet), Slug (mono), Your role badge, Created, Updated. Super Admin sees every organization with role `Super Admin`; others see their memberships with their membership role. Member count is not in the list response and is not invented.
- Row link opens `#/organizations/:orgId`.
- Empty list (possible after removal from all organizations) shows the No Workspace explanation: “You are not a member of any organization yet. Ask an organization Administrator to add your email, or contact a Super Admin.” Sign out remains available. If the user can create an organization, the Create action is shown.

**Create dialog.** Fields: Name (required, 2–150), Description (optional, ≤ 500, character counter). Submit calls `POST /organizations`. On `201`, refresh `/auth/me` and organizations, set the new organization active, close the dialog, show toast “Organization created. You are its Administrator.” and navigate to `#/organizations/{new id}`. Validation, 401/429/5xx errors appear in the dialog. Explanatory text: “The new organization gets a unique URL-safe slug automatically. You will be added as its Administrator.”

**Detail (`#/organizations/:orgId`).**

- Breadcrumb “Organizations / <name>”. Header with organization name, slug chip, “Active organization” badge when it is the current scope, status/role context, and buttons: “Switch to this organization” (when accessible and not already active), and “Edit profile” for permitted users.
- **Profile panel**: description (or “No description”), created by, member count, created and updated timestamps. “Edit profile” opens a dialog with Name and Description prefilled; `PATCH` sends only changed fields. A `404` loads the Not Found state.
- **Members panel**: section heading “Members” with member count, “Add member” button for managers, and filter bar: search (name/email), role select (All roles, Administrator, Analyst, Viewer), status select (All statuses, Active, Inactive), sort (Name default, Email, Role, Joined). Table columns: Member (full name link/emphasis + email), Role badge, Status (`Active` or `Inactive` with icon), Joined, Actions.
- Member actions are in a row menu for permitted managers: “Change role…” and “Remove from organization.” The current user's own row is not special-cased in the UI; the API protects the last Administrator.
- **Add member dialog**: Email (required) and Role select (Administrator, Analyst, Viewer) with short explanations:
  - Administrator — “Manage organization settings, members, and view audit logs; can also reconcile and investigate.”
  - Analyst — “Upload data, build mappings, run reconciliations, investigate exceptions, and generate reports.”
  - Viewer — “Read-only access to dashboards, results, exceptions, and reports.”
  - Note: “The person must already have a DataSync account. No email invitation is sent.” On `201`, close, reload the member list and organization member count, and toast “<Name> added as <role>.” `404 user_not_found` maps to the email field as “No registered account uses this email. Ask them to register first.” `409 member_already_exists` reloads the row and explains that the user is already a member.
- **Change role dialog**: current member summary, role select, Save. On success, reload the row and member count. `409 last_administrator` → alert “This is the organization's only Administrator. Promote another member first.” `409 assignee_has_active_exceptions` → alert “This member has active assigned exceptions. Reassign or resolve them before changing the role to Viewer.” For a self-role change resulting in demotion, refresh `/auth/me` and organizations after success so UI permissions update immediately.
- **Remove dialog**: names the member and email; explains “Their historical comments, exception history, and audit entries remain. Access ends on their next request.” On `204`, reload members and member count; if the removed member is the current user, re-bootstrap organizations and redirect to the new active organization or No Workspace. `409` messages are the same as role change. 
- **Permission handling.** All mutation controls are hidden for viewers/analysts and for Administrators viewing an organization where they are not an Administrator. A Super Admin always sees controls. No email invitation, resend, or bulk import controls exist because the API does not support them.

---

### P05 — Dataset Management

| Attribute | Specification |
|---|---|
| Routes | `#/datasets` (list) and `#/datasets/:datasetId` (detail, profile, preview) |
| Purpose | Browse uploaded datasets, inspect immutable metadata and column profiles, preview raw rows, rename, and delete unused datasets. |
| Access | View for all organization roles; upload/rename/delete for Super Admin, Administrator, Analyst. |
| APIs | `GET /datasets`, `GET/DELETE /datasets/{id}`, `GET /datasets/{id}/preview`, `PATCH /datasets/{id}`, plus `GET /organizations/{id}/members` for the uploader filter and `GET /users` for resolving uploaders not in the directory when permitted |

**List (`#/datasets`).**

- Header “Datasets” with copy “Two files in, one controlled reconciliation out. Uploaded files are kept unchanged.” Primary action “Upload dataset” links to `#/datasets/upload` for permitted roles.
- Filter bar: search (`q`, name/filename), format select (All formats, CSV, XLSX), uploader select (All uploaders plus organization members loaded lazily), uploaded date range (`date_from`, `date_to`), and Clear filters. Sort options: Newest uploaded (default), Name A–Z, Most rows, Largest file; sort order toggle where meaningful. URL query keeps state.
- Table columns: Dataset (name link + original filename in muted mono), Format (CSV/XLSX badge with file icon), Rows, Columns, Size (human-readable with exact bytes in `title`), Uploaded by, Uploaded at, and a row menu for permitted users with “Delete dataset.”
- Empty state (no datasets): “No datasets yet” with Upload dataset button for permitted roles; read-only copy for Viewer: “No datasets have been uploaded in this organization.” No matches: “No datasets match these filters” with Clear filters.
- **Delete flow.** Confirmation dialog names the dataset and filename and warns, “The stored file and its column profile will be permanently deleted. This cannot be undone.” On `204`, remove the row, adjust pagination if the page becomes empty, toast “Dataset deleted,” and refresh. On `409 dataset_in_use`, show a dialog: “This dataset is used by reconciliation jobs and cannot be deleted. Jobs reference the dataset and its evidence file.” Include links to the blocking job IDs when present in error details, plus a link to filter reconciliation jobs by this dataset; close returns to the list.

**Detail (`#/datasets/:datasetId`).**

- Breadcrumb “Datasets / <name>”. Header: dataset name, format badge, original filename, uploaded by and uploaded date, and actions “Edit details” and danger “Delete dataset” for permitted roles; “Back to datasets” link.
- Notice: “Source file is immutable. Preview and reconciliation read this file as stored; nothing on this page edits it.”
- **Metadata panel**: original filename, format and sheet name (XLSX: `Sheet: <name> · first worksheet`; CSV: “Comma-delimited UTF-8”), file size, SHA-256 (truncated with Copy button and full value in title), row count, column count, exact duplicate row groups, exact duplicate rows.
- **Validation summary panel**: total empty cells; warnings shown as a list with warning icon, warning code context, column name, and message; duplicate samples up to 20 groups rendered as “Rows 7, 8 (2 identical rows)”; format notes. If there are no warnings and no duplicates, show a positive “No structural warnings detected.” line. Warning copy is always text-safe.
- **Column profile** table: Position, Column name (mono), Inferred type (plain label with icon where helpful), Empty, Distinct, Type profile (only non-zero type counts as text, for example `integer 998 · string 2`), Sample values (up to five distinct values as clamped text chips; each raw value shown with safe rendering, or “No non-empty values”). Explain that inferred types are profiling hints and do not change mapping rules.
- **Preview panel**: heading “Preview raw rows,” subtitle “Values shown exactly as stored. Empty cells are labelled Empty.” Page size select (10, 25 default, 50, 100), pagination summary “Rows X–Y of Z” using the preview response. Table columns come from `columns` in file order; each row is keyed by column name and renders strings as raw text with empty cells as the Empty label; long values clamp to two lines with an expansion control. Horizontal scroll with a keyboard-focusable wrapper. Preview loading shows a skeleton table; preview errors appear inline inside the panel with Retry while metadata remains visible. If the file cannot be read, the API's `500 internal_error` is shown with request ID and no invented rows.

**Edit details dialog.** Name (required 2–150) and Description (optional ≤ 500); `PATCH` only changed fields. Success reloads dataset and list cache, shows toast. Closing with unsaved changes asks to discard. The filename, file bytes, format, and profile are never editable.

---

### P06 — Dataset Upload

| Attribute | Specification |
|---|---|
| Route | `#/datasets/upload` |
| Purpose | Upload and validate one CSV or XLSX file through the streaming API. |
| Access | Super Admin, Administrator, Analyst. Viewers are redirected to the Forbidden state. |
| API | `POST /datasets/upload` as `multipart/form-data` (`file`, optional `name`, optional `description`) |

**Layout.** Breadcrumb “Datasets / Upload dataset.” Centered working column (maximum 880 px) with an `<h1>Upload a dataset</h1>` and the note “Both files in a reconciliation are kept exactly as uploaded. Nothing here changes the source file.”

**Form.**

1. **File** — a large, keyboard-operable dropzone (`<label>` for a visually hidden file input with visible button-style cue “Choose CSV or XLSX file”) plus drag-and-drop support on the zone. Accept `.csv,.xlsx`. After selection, show a file card with file icon, sanitized filename as text, human size, and “Replace file” / “Remove” buttons.
2. **Dataset name (optional)** — 2–150 characters; placeholder shows the filename without extension. Helper: “Leave blank to use the filename.”
3. **Description (optional)** — ≤ 500 characters with counter.
4. Accepted formats and limits note: “Accepted: `.csv` (UTF-8, comma-delimited) and `.xlsx` (non-macro; first worksheet only). Default limits: 25 MB per file, 100,000 data rows, 100 columns, 32,767 characters per cell. The server enforces the configured limits.”

Client-side checks are limited to: a file is selected; the extension is `.csv` or `.xlsx`; the file is not empty; name/description lengths. File content validation always happens on the server. Zero-byte files are rejected before upload with an inline message.

**Submit flow.**

- Button “Upload and validate” becomes “Uploading and validating…” with progress feedback. The upload uses `XMLHttpRequest` so an upload progress bar (`role="progressbar"` with percentage) can reflect bytes sent; after 100% uploaded, the bar switches to an indeterminate “Validating file…” state because parsing progress is not reported by the API.
- While a request is in flight, the form and navigation guard prevent accidental double submission; leaving the route aborts the request after a confirmation. The copy says “Keep this page open until validation finishes.”
- On `201 DatasetDetail`: show toast “Dataset uploaded” and navigate to `#/datasets/{id}`, passing a transient flag so the detail page reveals the validation summary section first. The detail page is the source of warnings and counts.
- On `413 payload_too_large`: form-level error with the server's limit message and the selected file's size. On `422 dataset_validation_failed`: error summary at the top (“The file could not be accepted”) with each `details[].message` in a list; focus moves to the summary. On `422 validation_error`: field-level mapping for name/description. On `429`: countdown from `Retry-After`. On `401`: redirect to Login with return route. Other errors: generic alert with Retry and request ID.
- On any failure the selected file and valid fields remain so the user can correct or retry; no dataset row is implied to exist, and the page does not show a fake success state.

**Accessibility.** Dropzone has visible focus; the hidden input is reachable via its label and does not trap keyboard users. Drag-and-drop is an enhancement, not the only method. Progress updates are throttled to avoid constant screen-reader announcements; the validation status is announced once when it changes.

---

### P07 — Column Mapping

| Attribute | Specification |
|---|---|
| Routes | `#/mappings` (list), `#/mappings/new` (create), `#/mappings/:mappingId` (read-only detail), `#/mappings/:mappingId/edit` (edit) |
| Purpose | Define reusable field pairs and comparison rules; preserve job history when mappings change. |
| Access | List and read-only detail for all organization roles; create/edit/duplicate/delete for Super Admin, Administrator, Analyst. Viewers navigating to `…/edit` see Forbidden. |
| APIs | `GET /mappings`, `POST /mappings`, `GET/PUT/DELETE /mappings/{id}`, `POST /mappings/{id}/duplicate`, plus `GET /datasets/{id}` for the optional guidance helper |

**List (`#/mappings`).**

- Header “Column mappings” with copy “Mappings describe how two exports relate. Jobs keep a snapshot, so editing a mapping never rewrites history.” Primary action “New mapping” links to `#/mappings/new` for permitted roles.
- Filter bar: search (`q`, name/description), scenario select (All scenarios + five scenarios), sort (`Recently updated` default, `Name A–Z`, `Newest`). Table columns: Mapping (name link), Scenario, Fields, Key fields (up to three key chips + “+N”), Created by, Updated, row menu (View, Edit, Duplicate, Delete depending on role).
- Row name link opens `#/mappings/:id/edit` for permitted roles and `#/mappings/:id` for Viewers. Empty states mirror other lists: “No mappings yet” with New mapping for permitted roles, or “No mappings match these filters” with Clear filters.

**Read-only detail (`#/mappings/:mappingId`).** Header with mapping name, scenario badge, description, “Read-only” badge, and permitted actions (Edit, Duplicate). Below it, the same rule summary used in the editor: key fields and a table of fields (Position, Dataset A column, Dataset B column, Key, Type, Normalize case, Normalize whitespace, Required, Tolerance or Date formats). No disabled inputs; plain text is easier to read.

**Create/edit editor (`#/mappings/new`, `#/mappings/:mappingId/edit`).**

- Breadcrumb “Mappings / New mapping” or “Mappings / <name> / Edit”. If editing an existing mapping, load it and populate the form; if it has been deleted, show Not Found.
- **Profile section**: Name (required, 2–150), Description (optional ≤ 500), Scenario select (Custom default unless chosen) with plain-language descriptions. Scenario options are presentation presets only; they do not prefill expected columns.
- **Optional dataset guidance panel**: two selectors “Guide with Dataset A” and “Guide with Dataset B” (native selects populated from the dataset list loaded for the organization; optional). Choosing a dataset loads its detail columns. Helper: “Pick two datasets to get column suggestions and try matching pairs. Guidance is not saved with the mapping.”
  - When guidance is loaded, each column input gets a `<datalist>` of the corresponding dataset's columns.
  - Button “Suggest pairs” becomes enabled when both datasets have columns. The client normalizes each column name by trimming, lowercasing, replacing runs of non-alphanumeric characters with `_`, and trimming underscores. It proposes pairs with equal normalized names that are not already used in the draft, appends them in Dataset A column order with type `string`, whitespace normalization on, and a visible “Suggested — review” chip. It never marks a key, never overwrites an existing row, and never saves. If no matches exist, show “No name matches found. Add fields manually.” Existing draft rows are preserved.
- **Fields section**: heading “Fields” with count `N of 50`, “Add field” button (disabled at 50), and explanatory text: “At least one key field is required. Key fields are compared as text so leading zeros are preserved. Duplicate detection is based on the normalized key.”
  - Each field is a bordered group (`<fieldset>` with legend “Field 1” and position controls “Move up”/“Move down” with accessible labels naming the field). Layout on desktop is a 12-column grid; on narrow screens it stacks.
  - Controls per field: Dataset A column (required text input with datalist when guidance exists), Dataset B column (same), Key (checkbox), Comparison type (string, number, date, boolean; defaults to string), Normalize whitespace (default on), Normalize case (default off; disabled and forced off for number/date/boolean), Required (default off; disabled for key fields, which are always required), Remove field button (hidden/disabled when only one row remains? Allowed to remove down to zero and show validation; simplest: enabled unless it is the only row, where it is disabled with helper “A mapping needs at least one field.”).
  - When **Key** is checked: type is forced to `string`, Required shows “Always required” and is disabled, and helper text notes composite keys are ordered by field position. At least one key is required at save.
  - When **type = number**: show “Tolerance” input (`inputmode=decimal`, text value, placeholder `0`, helper “Absolute allowed difference; 0 means exact. Up to 15 integer digits and 6 decimals. Values must be plain numbers with no commas or currency symbols.”) Client checks a non-negative decimal with at most six fractional places.
  - When **type = date**: show “Date formats” input (comma-separated patterns, max 10, each ≤ 32 chars; placeholder `%d/%m/%Y, %m/%d/%Y`) and helper listing supported directives (`%Y %y %m %d %H %M %S %f %z %%`). If left empty, built-in ISO, `YYYY/MM/DD`, `DD-MM-YYYY`, and `DD.MM.YYYY` parsers apply. Client validates count/length/percent directives before submit.
  - Switching type away from number/date clears the hidden tolerance/date value so forbidden option combinations are never sent. Switching to key clears date formats/tolerance and sets type string.
  - “Remove field” removes the row after confirmation only if it contains entered data beyond defaults; removing renumbers fields and moves focus to the next Add/adjacent control.
  - Reordering moves the field one position and updates what “Field N” means; positions are saved as array order.
- **Save**: sticky footer actions “Cancel” and “Save mapping” (“Saving…” while in flight). Create uses `POST`; edit uses `PUT` with the full replacement payload. Request payload includes only defined fields, `date_formats` only for date fields, `numeric_tolerance` only for number fields (omitted when blank, letting the server default to 0). On success: toast “Mapping created/updated,” clear dirty state, and navigate to read-only detail `#/mappings/{id}` where permitted actions (Edit, Duplicate, Delete) are available.
- **Dirty-state guard.** Any change marks the editor dirty. Internal navigation prompts with a Discard changes? dialog (Stay / Discard). Browser reload/close triggers the native beforeunload prompt. After successful save the guard is cleared before navigating.
- **Validation and errors.** Client checks before submit: at least one field, at least one key, key type string, no blank column names, no duplicate Dataset A or Dataset B column names, at most 50 fields, tolerance/date format syntax. Errors appear in a summary at the top of Fields and on the specific controls. Server `422 mapping_invalid` details are shown as a bulleted form-level alert (focusing it) and the first related field is highlighted; `422 validation_error` maps by field path; `409 mapping_name_exists` maps to Name.
- **Duplicate** (from list row menu or read-only/detail header): dialog with New name (required, default “<original name> copy”, ≤ 150) and preview of the source mapping name. `POST /mappings/{id}/duplicate`; on `201`, toast and navigate to the new mapping's read-only detail page.
- **Delete** (from list row menu, read-only/detail header, or editor header): confirmation names the mapping and explains “Existing reconciliation jobs keep their saved configuration and are not affected. Only this reusable mapping is removed.” `DELETE` → toast, refresh list, navigate to `#/mappings` if deleting from a detail page. No delete control for Viewers.

**Accessibility.** Each field group uses a fieldset/legend; moving fields does not lose focus; reordering updates DOM focus to the moved row's “Move up/down” control. `aria-describedby` connects helpers and errors. Suggested rows are announced as a single status message (“3 suggested pairs added. Review before saving.”) rather than focus jumps.

---

### P08 — Reconciliation Configuration

| Attribute | Specification |
|---|---|
| Route | `#/reconciliation/new` |
| Purpose | Validate a mapping against two chosen datasets and create a queued reconciliation job with snapshotted configuration. |
| Access | Super Admin, Administrator, Analyst. Viewers are redirected to Forbidden. |
| APIs | `GET /mappings` (async lookup), `GET /mappings/{id}`, `GET /datasets` (async lookup), `GET /datasets/{id}`, `POST /reconciliation` |

**Layout.** Breadcrumb “Reconciliation / New job.” Header “New reconciliation” with supporting copy: “Choose what to compare and how. The job runs in the background, never edits either file, and saves a snapshot of the rules it ran with.” A two-column layout follows: the form (8 columns) with three numbered sections and a sticky review panel (4 columns); below 1200 px the review panel moves below the form.

**Step 1 — Choose mapping.** An `AsyncCombobox` labelled “Mapping” searches `GET /mappings?q=…` and shows recent mappings initially (name, scenario, field count). Selecting one loads `GET /mappings/{id}`. Below, a compact summary shows scenario, key fields as chips, and count of comparison vs key fields. A “View mapping” link opens `#/mappings/{id}` in a new tab (read-only). Changing mapping clears compatibility status until recomputed.

**Step 2 — Choose datasets.** Two `AsyncCombobox` controls, “Dataset A (source)” and “Dataset B (comparison),” search `GET /datasets?q=…` and show recent datasets with name, format, row count, upload date. Each selected dataset loads `GET /datasets/{id}`. Rules:

- Selecting the same dataset for both sides shows an inline error “Dataset A and Dataset B must be different.” and disables submission; both pickers keep the selection so the user can change one.
- When a mapping and both datasets are selected, compute compatibility client-side from dataset `columns` and mapping fields: list every missing mapping column for Dataset A and Dataset B. If any are missing, show a danger callout “This mapping cannot run on these datasets” with two lists (Dataset A missing columns, Dataset B missing columns, each with field name and mapped column) and disable submission. If compatible, show a success callout “All mapped columns exist in both datasets.”
- Dataset summary cards beneath the pickers show filename, format, rows, columns, upload date, and SHA-256 prefix. No preview is embedded here.
- Selecting Dataset A/B never changes the dataset; this page only reads metadata.

**Step 3 — Name and run.** Job name input (required, 2–150, helper with an example), then an acknowledgement line: “I understand this creates a new reconciliation job and that source files are never modified.” Is an extra checkbox necessary? It adds friction and isn't in API/requirements. Do not add an acknowledgement checkbox; instead show a static notice. Primary button “Run reconciliation” appears in the review panel and bottom action bar on mobile. On submit, send `{name, dataset_a_id, dataset_b_id, mapping_id}` after rechecking local validity.

**Review panel.** Sticky card titled “Run review” containing:

- Mapping name, scenario, key fields.
- Ordered rule summary: each field's A → B pair, type, and active options in short form (for example, “number · tolerance 0.01 · required” or “date · formats %d/%m/%Y”).
- Datasets A and B names with row counts.
- Ignored columns for each side (columns in the dataset not referenced by the mapping) as muted chips, or “None.”
- Static notice: “The job snapshots this mapping and both dataset metadata at creation. Later edits do not change this run.”
- Submit button and a secondary Cancel link.

**States and errors.**

- While submitting, disable the button and show “Creating job…”. On `202`, show toast “Reconciliation job created and queued” and navigate to `#/reconciliation/{job_id}`. Do not wait for job completion on this page.
- `422 mapping_incompatible` → danger callout listing `details[]` messages and a link back to Step 1/2 as appropriate (server is authoritative if data changed since load).
- `422 dataset_pair_invalid` → inline error under datasets; `404 not_found` → inline alert that a selected dataset or mapping is no longer available, with controls to clear/select again; `422 validation_error` maps to name/fields; `429` countdown; other errors generic alert with request ID.
- Dirty-state guard covers a chosen mapping, datasets, or entered name. After successful creation the guard is cleared before navigation.

**Accessibility.** Numbered sections are `<section>` elements with headings referenced by `aria-labelledby`. Async comboboxes follow the shared pattern in section 6. Compatibility callouts use `role="status"` for success and `role="alert"` for blocking errors. The review panel is not a live region for every keystroke; only submission errors are announced.

---

### P09 — Reconciliation Results

| Attribute | Specification |
|---|---|
| Routes | `#/reconciliation` (jobs list) and `#/reconciliation/:jobId` (job detail, results, snapshots) |
| Purpose | Monitor job status, inspect every classified record and difference, and generate reports from a completed run. |
| Access | View for all organization roles; New reconciliation and Generate report for Super Admin, Administrator, Analyst. |
| APIs | `GET /reconciliation`, `GET /reconciliation/{id}`, `GET /reconciliation/{id}/results`, `POST /reports`, `GET /reports/{id}/download` |

**Job list (`#/reconciliation`).**

- Header “Reconciliation results” with copy “Every run keeps its own results and exception trail.” Primary action “New reconciliation” for permitted roles.
- Filters: search (`q`, job name), status (All, Queued, Running, Completed, Failed), scenario, dataset (AsyncCombobox; matches Dataset A or B), created date range. Sort: Newest (default), Name, Recently completed, Success rate; sort order. URL query state.
- Table columns: Job (name link, scenario), Status badge, Datasets (Dataset A “↔” Dataset B, each name truncated with title), Result groups, Success rate (`—` when null), Created, Completed. Failed jobs show the Failed badge; error text is shown on detail, not in the table.
- While any job row on the page is `queued` or `running` and the document is visible, refresh the current list every 5 seconds, updating rows in place without resetting scroll, filters, or focus. Stop polling when none are active or the page is hidden; refresh immediately on visibility return. A manual Refresh button is always present. If a background refresh fails, keep rows and show a small stale-data banner; do not spam toasts.
- Empty states: no jobs yet → “No reconciliations yet” with a New reconciliation button for permitted roles; no matches → Clear filters. Viewer read-only copy when no jobs exist.

**Job detail header (`#/reconciliation/:jobId`).**

- Breadcrumb “Reconciliation / <job name>”. Header shows job name, status badge, scenario, created by and created time. Actions depend on status: for completed jobs, a “Generate report” dropdown (XLSX, CSV, PDF) for permitted roles; “New reconciliation” link; Refresh button.
- If `queued` or `running`: show a status banner. Queued: “Waiting for a worker to pick up this job.” When `retry_count > 0` and `next_attempt_at` is set, add “Retrying after a transient failure. Next attempt at <local time> (retry X of 3).” Running: “The worker is processing this job. Results appear all at once when it finishes.” Show attempt count and started time when available; show an elapsed timer derived from `started_at` or `created_at`. There is no percentage progress bar because the API does not report progress. Poll `GET /reconciliation/{id}` every 3 seconds while visible; stop on terminal status, pause on hidden document, and refresh immediately on visibility return or manual Refresh. Status changes are announced once in a polite live region. A polling error keeps the last state and shows a non-blocking “Connection interrupted — retrying” indicator with manual retry.
- If `failed`: show a danger panel with `error_message`, failed time, attempt count, and guidance: “No results were stored for this job. Review the message, correct the cause, and create a new job.” Link “Create a new job” for permitted roles. Do not render results controls or generate-report actions.
- If `completed`: show a KPI strip: **Success rate** (`success_rate` or “—” with “No result groups”), **Result groups** (`result_count`), **Rows checked** (`rows_a + rows_b` with breakdown “A: rows_a · B: rows_b”), and **Attempts** (`attempt_count`). Also show started/completed times and duration from `duration_ms` formatted as `3.2 s`, `1 m 04 s`, etc.

**Classification controls (completed only).**

- A horizontal set of filter buttons with counts from `job.counts`: All (`result_count`), Matched, Mismatched, Missing in A, Missing in B, Duplicate, Invalid, Unprocessed. Each uses its status icon and label, has `aria-pressed`, and updates `classification` in the hash query, resets to page 1, and reloads results. On narrow screens the set scrolls horizontally inside its own region, not the page.
- If the whole job has zero result groups (defensive; completed jobs with empty results are not expected under upload limits), show “No results were produced” and keep snapshots visible.

**Results panel (completed only).**

- Toolbar: search by record key (`q`, placeholder “Search record key”), sort select (Result order default, Record key, Classification, Difference count), sort direction toggle, page size (10, 20 default, 50, 100), Refresh results. Search/sort changes reset page. The table shows “Loading results…” skeleton rows during fetch; filter changes keep previous rows dimmed with `aria-busy` until new data arrives.
- Results table columns: expand toggle, Record key (mono key chip; null shows “No usable key” in muted italic), Classification badge, Differences count, Dataset A rows, Dataset B rows, Exception. Row numbers render as `[3]`-style mono text; null side shows “—”. Exception column shows the exception status badge and a link “Investigate” to `#/exceptions/{exception_id}` for non-matched results; matched results show “—”.
- Each row has a disclosure button (chevron, accessible name “Show details for record <key or row>”) with `aria-expanded` and `aria-controls`. Expanding reveals a full-width detail panel inside a second table row:
  - A compact detail table with columns Field, Detail type, Dataset A value, Dataset B value, Difference description. `field_name` null shows “Record-level”; values use the raw-value renderer with Empty labels, expansion for long text, and copy buttons. `difference_description` is plain text. For matched results, show a success line “No differences were found for this record.” rather than an empty table.
  - The panel header repeats record key, row numbers, counts, and the exception link/status. The disclosure state survives paging only within the current page and is reset on new data.
- Paging footer shows total result groups for the active filter and standard pagination.
- Empty classification view: if the current filter has no items, show “No <classification label> results in this job” with a “Show all results” button. A load error shows an inline error with Retry; if a prior page is visible, keep it with a stale-data label.
- The list is intentionally rendered as one semantic table per page; details come from the same results response (already included), so expanding a row makes no extra request.

**Snapshots and run details (completed or failed, below results).**

- `<details>` sections styled as panels, collapsed by default except on direct deep link not required:
  - **Configuration snapshot** — mapping name/scenario, ordered fields table (position, A column, B column, key, type, normalize whitespace, normalize case, required, tolerance/date formats), key fields, and ignored columns A/B. A note states “This is the configuration stored with the job; editing the mapping later does not change it.”
  - **Dataset snapshots** — two cards for A and B: name, original filename, format, sheet name when present, row/column counts, file size, upload date, SHA-256 with copy, and column list as chips. `storage_key` is never shown because the API never returns it.
  - **Run details** — created by, created/started/completed/failed timestamps, duration, attempt count, and status-specific message if failed.

**Generate report.**

- The dropdown lists XLSX (full detail), CSV (flat detail rows), PDF (summary and up to the configured detail-line cap; a note says “PDF may truncate detail lines with a clear notice”). Selecting a format calls `POST /reports` with `{job_id, format}`. While pending, the control is disabled and shows “Generating XLSX…” with a spinner. `429` shows Retry-After guidance; `500 report_generation_failed` shows an inline alert “The report could not be generated. A failed attempt was recorded in Reports,” with request ID and link to `#/reports?job_id={id}`; `409 report_requires_completed_job` triggers a job refresh.
- On `201`, show a persistent success banner near the header: “Report ready: <filename>” with a **Download** button and a link “Open Reports.” Do not auto-download; the user explicitly clicks Download. The Download button calls the download API as a blob (section 6), reports errors inline/in a toast, and shows its own busy state. PDF reports whose creation later shows `row_limit_applied` display the truncation note on the Reports page.

**Not found.** A job outside the active organization returns `404 not_found` and renders the Not Found state with a link back to `#/reconciliation`.

---

### P10 — Exception Management

| Attribute | Specification |
|---|---|
| Routes | `#/exceptions` (inbox) and `#/exceptions/:exceptionId` (case detail) |
| Purpose | Give every non-matched result an owned, auditable investigation with status, comments, and history. |
| Access | View for all organization roles; assign/unassign, change status, and comment for Super Admin, Administrator, Analyst. |
| APIs | `GET /exceptions`, `GET /exceptions/{id}`, `PATCH /exceptions/{id}`, `POST /exceptions/{id}/comments`, `GET /reconciliation/{jobId}` (job summary), `GET /organizations/{id}/members` (assignee and assignee-filter lookup) |

**Inbox (`#/exceptions`).**

- Header “Exceptions” with copy “Every difference has an owner and a trail. Exceptions are created by completed reconciliations and are never deleted.” No create button exists.
- Filter bar (collapsible sheet on narrow screens) with: search (`q` — title, record key, or numeric exception ID), Status (All, Open, In progress, Resolved, Reopened, Closed), Category (All, Field mismatch, Missing in A, Missing in B, Duplicate key, Invalid data, Unprocessed), Job (AsyncCombobox searching jobs by name; when arriving with `?job_id=` it is preselected and its label is loaded from `GET /reconciliation/{jobId}`), Assignee (AsyncCombobox searching organization members; disabled when “Unassigned only” is checked), “Unassigned only” checkbox, Created from / Created to date inputs, and Clear filters. The UI never sends both `assignee_id` and `unassigned=true`.
- Sort: Recently updated (default), Newest created, Status, ID; sort direction toggle; page size. URL query reflects all active filters, sort, and page so links from the Dashboard (“Unprocessed”), job detail (“job_id”), and organization audit share the same URL format.
- Table columns: Exception (linked title plus muted `#id`), Category, Status badge, Record key (key chip or “No usable key”), Job (name link), Assignee (name or muted “Unassigned”), Updated. Dates show local time with full UTC in `title`.
- Results header shows “N exceptions match” from `total`. Loading skeleton rows; background refresh failures keep data with a stale banner; page initial error with Retry. No automatic polling is required; a Refresh button is provided.
- Empty states: when no filters are active and `total` is 0, “No exceptions yet” with explanation that exceptions appear when a completed reconciliation has differences, plus a link to `#/reconciliation/new` for permitted roles or read-only copy for Viewers. With filters active, “No exceptions match these filters” and Clear filters.

**Case detail (`#/exceptions/:exceptionId`).**

- Breadcrumb “Exceptions / #<id>”. Header: title (`<h1>`), category label, status badge, record key chip (or “No usable key”), job link `#/reconciliation/{job_id}`, assignee summary, created/updated timestamps, and Refresh button. When resolved or closed, show the corresponding timestamps in the meta strip.
- Layout at ≥ 1200 px: main evidence column (8 columns) and workflow panel (4 columns, sticky within reason). Below 1200 px the workflow panel follows the evidence column. Read-only users see the workflow panel as a read-only “Case state” summary with no form controls.

**Evidence column.**

1. **Record and differences panel.** Shows classification badge, record key, Dataset A row numbers and Dataset B row numbers (or “—”), and detail count. Below, a table of result details from `result.details`: Field (`field_name` or “Record-level”), Detail type label (`Value mismatch`, `Invalid value`, `Duplicate key`, `Record error`, `Unprocessed`), Dataset A value, Dataset B value, Difference description. Values use the safe raw-value renderer: `Empty` labels, line-clamp with disclosure, preserve whitespace, Copy buttons for non-empty values. The difference description is plain text. Defensive empty state if `details` is empty: “No detail rows are attached to this result.” 
2. **Case activity panel** with an accessible tablist of two tabs: **Comments** (with count) and **History** (with count). The active tab is reflected in `?tab=comments|history` (default `comments`); Left/Right arrow keys move between tabs and activate them, with roving tabindex and proper `aria-controls`/`aria-labelledby`.
   - **Comments tab** lists `comments` in chronological order: author name (or “Unknown user” if absent), timestamp, body with preserved line breaks. Newest comment is not auto-scrolled into view on initial load; after posting, focus moves to the new comment. Below the list (for permitted roles) is the composer: label “Add a comment,” textarea (1–4,000 characters, character counter), and button “Add comment” with busy state. Client blocks empty-after-trim and over-limit input; `POST /exceptions/{id}/comments` sends `{body}`. On `201`, append/reload detail, clear the textarea, update tab counts, toast “Comment added,” and keep focus in the Comments tab. Comments cannot be edited or deleted. Viewers see the list and a note “Viewers can read comments but cannot add them.”
   - **History tab** lists `history` in chronological order as a vertical timeline. Each entry shows an icon, a sentence derived from `action` and fields, actor (“System” when actor is null, otherwise full name), and local timestamp with UTC tooltip:
     - `created` — “Exception created from the reconciliation result” with status `to_label`/`open`.
     - `assigned` — “<actor> assigned this exception: <from_label> → <to_label>.”
     - `unassigned` — “<actor> unassigned this exception from <from_label>.”
     - `status_changed` — “<actor> changed status: <from_value> → <to_value>.” with `note` shown as a quoted block when present.
     - `commented` — “<actor> added a comment” with the note shown as a quoted block.
     Labels map status values to their display names; unknown assignment labels fall back to raw value or “Unknown user.” History is never editable.
- The comments/history data come from the single detail response; after any successful mutation the page re-fetches `GET /exceptions/{id}` to refresh evidence, assignee, available transitions, timestamps, comments, and history together.

**Workflow panel — “Case actions” (Super Admin, Administrator, Analyst only).**

- **Assignee** (`AsyncCombobox`): placeholder “Search administrators and analysts,” options are active organization members whose role is `administrator` or `analyst` (providers query both roles as described in section 6), plus a fixed “Unassigned” option to clear assignment. The current assignee is shown as the selected value even before the list is reopened. Helper: “Only active Administrators and Analysts can be assigned. A new assignee may be notified by email when notifications are enabled.” Client-side same-value selection is treated as unchanged.
- **Status** select: first option “No status change” (empty value), followed by `available_transitions` from the latest detail response mapped to labels (for example “Start investigation → In progress,” “Resolve,” “Close,” “Reopen”). When no transitions are available (closed has one transition, so this is only a defensive case), show “No further transitions are listed.” Helpers list the configured flow: Open → In progress or Resolved; In progress → Resolved; Resolved → Closed or Reopened; Closed → Reopened; Reopened → In progress or Resolved.
- **Note** textarea (max 4,000, counter). Its label and helper adapt to the selected target:
  - target `resolved`: “Resolution note (required)” — “Explain how the difference was resolved.”
  - target `closed`: “Closing note (required)” — “Confirm the case is complete. Closed cases can only be reopened.”
  - target `reopened`: “Reopening note (required)” — “Explain why this case needs more work.”
  - target `in_progress` or no status change: “Note (optional)” — “Add context for the history entry.”
  - When a required note is missing on submit, show a field error without sending; the server remains authoritative with `422 note_required`.
- **Update exception** button is disabled when nothing has changed (assignee equals current and status is blank) or while submitting. On click, build the PATCH body from changed fields only: include `assignee_id` (integer or `null` when Unassigned chosen) only if changed; include `status` only if chosen; include `note` only when a status is chosen and the trimmed note is non-empty. This supports combined assignment and status changes in one validated request. If no actual change is present, do not call the API.
- Server outcomes:
  - `200 ExceptionDetail`: replace detail state, clear the note, reset status to “No status change,” close nothing, show toast: “Exception updated” (or “Exception assigned to <name>” / “Exception unassigned” when only assignment changed / “Status changed to <label>” when only status changed), and focus the status badge in the header so screen-reader users hear the new state. If both changed, the toast names both.
  - `409 invalid_status_transition`: alert in the panel: “This exception changed since you loaded it. The latest state is shown now — review it and try again.” automatically reload the detail so the status badge and available transitions are current.
  - `422 invalid_assignee`: field error on Assignee: “Choose an active Administrator or Analyst from this organization.” and refresh assignee suggestions.
  - `422 note_required` or `422 validation_error`: map to Note or the related field. `404 not_found` or `403`: show a state-level error with a link back to the inbox and refresh if access was removed.
  - `429` (if applied): Retry-After countdown; generic 5xx: panel alert with Retry and request ID; state remains what it was before submission.
- **Keyboard & focus.** After submit success, focus returns to the header status badge; after a field error, focus moves to that field. While submitting, the button and form controls are disabled and show “Updating…”. Unsaved note text is not silently discarded on reload; internal navigation with non-empty note text prompts to discard.

**Metadata strip / read-only state.** All roles see exception ID, created/updated, resolved/closed timestamps (or “—”), and links to the related job and record. Viewers and users without mutation permission do not see disabled form controls; they see the current assignee and a message that their role is view-only.

---

### P11 — Report Management

| Attribute | Specification |
|---|---|
| Route | `#/reports` |
| Purpose | Generate report files from stored results, browse the report library, inspect failed attempts, and download ready files. |
| Access | View/download for all organization roles; generate for Super Admin, Administrator, Analyst. |
| APIs | `GET /reports`, `POST /reports`, `GET /reports/{id}`, `GET /reports/{id}/download`; `GET /reconciliation?status=completed` for the job picker; `GET /organizations/{id}/members` / `GET /users` only if resolving generator names not embedded in response (generator object is embedded, so no extra call) |

**Header.** “Reports” with copy “Generated from stored job results and snapshots — never by re-running reconciliation.” Primary action “Generate report” for permitted roles. A short notice explains formats: XLSX contains Summary, Results, Details, Exceptions, and Configuration sheets; CSV is one flattened row per detail (with a row for results that have no details); PDF is a presentation report whose detail table may be capped with an explicit notice.

**Filter bar.** Search is not supported by the API and is not shown. Filters: Date from / Date to (report creation), Job (AsyncCombobox searching `GET /reconciliation?q=…`, any status), Job status (All, Queued, Running, Completed, Failed), Format (All, XLSX, CSV, PDF), Report status (All, Ready, Failed), Clear filters. Sort: Newest generated (default), Format, Status; sort order toggle; page size. URL query state, including `job_id` when arriving from a job or after a failed generation; the Job combobox resolves its label from `GET /reconciliation/{id}`. Super Admin has no cross-organization filter; changing the organization switcher reloads the library for the selected organization.

**Table columns.** Report (filename as a button opening a details dialog in read-only mode, plus `#id`), Format (file icon + XLSX/CSV/PDF), Job (job name link to `#/reconciliation/{job_id}`), Status badge (Ready/Failed), Size (or “—” for failed), Generated by, Generated at, Rows note / truncation, Actions.
- For a ready PDF with `row_limit_applied` not null, show a short warning line under the format or in the Rows column: “Details capped at N rows.” For XLSX/CSV, show “Complete” or simply the format; do not imply they share the PDF cap. For non-truncated reports, leave the row clean and explain in the dialog.
- Actions: “Download” button for ready reports (spinner + “Downloading…” while in flight). For failed reports, the Download button is replaced by a muted “No file” label with accessible description; a row menu includes “View details.”
- Loading uses skeleton rows; errors keep prior data with stale banner; initial error includes Retry. Empty library: “No reports yet” with Generate report button for permitted roles or read-only copy for Viewers. No matches: Clear filters.

**Report details dialog.** Read-only definition list: report ID, format, status, filename, job (link), generated by, generated at, file size, SHA-256 (truncated with copy), truncation cap (when applied, with wording “PDF includes at most N detail lines; XLSX and CSV include every detail”), and, for failed reports, the full safe `error_message` in a danger callout explaining that no file exists. Footer has Download (if ready) and Close. Focus is trapped and restored to the triggering filename button.

**Generate report dialog.**

- Fields: Job (AsyncCombobox with provider `GET /reconciliation?status=completed&q=…`, showing completed jobs only; a preselected job from `?job_id=` is shown if it is completed, otherwise the dialog explains that reports require a completed job) and Format as three radio cards with plain-language descriptions:
  - **XLSX** — “Workbook with Summary, Results, Details, Exceptions, and Configuration sheets. Best for analysis; includes every detail.”
  - **CSV** — “Flat file with one row per detail, with summary columns repeated; results without details get one row. Includes every detail.”
  - **PDF** — “Readable summary, configuration overview, and detail table capped at the configured limit. When capped, the report states this explicitly.”
- Submit button “Generate report” becomes “Generating…” and is disabled during the request. The copy notes that larger jobs may take several seconds and asks the user to keep the dialog open.
- On `201 ReportDetail`: close dialog, reload the list (preserving filters, or clearing filters only if the new row would not be visible — simplest: reload with current filters and show a success banner naming the report plus a Download button and “View in library” button that clears `job_id`/other filters if needed), toast “Report ready. You can download it now.” Do not auto-download. If the report has `row_limit_applied`, include a persistent warning in the banner: “PDF detail lines were capped at N; XLSX and CSV include all details.” 
- On `500 report_generation_failed`: keep the dialog open, show an inline error: “The report could not be generated. A failed attempt has been recorded in the report library.” with request ID and a link/button to close the dialog and view the failed row. Refresh the library behind the dialog so the failed row exists when the user closes it. On `409 report_requires_completed_job`: explain that the job is no longer completed and clear/refresh the selected job. On `422 validation_error`: map to fields. On `429`: countdown from `Retry-After` on the submit button. On `404`: selected job unavailable, refresh job options. Other errors: inline alert with Retry and request ID.
- Generation is synchronous from the browser's perspective. Closing the dialog or navigating away during generation is blocked with a confirmation; the request continues only if the user explicitly confirms leaving. The library will show the result and audit trail on return.

**Download behavior.** Download buttons call the shared `downloadReport` helper (section 6): authenticated blob fetch, `Content-Disposition` filename fallback to `download_filename`, error JSON handling. On success the browser saves the file and the button returns to idle with a polite “Download started” status. On `410 report_file_missing`, show a toast plus an inline alert in the row/dialog: “The stored report file is no longer available. Generate a new report from the job if needed.” and reload the list. On `409 report_not_available`, reload the list because the row is not ready. On `404`, remove the row after reload and show a toast. Downloads are never performed by linking directly to a storage path.

---

### P12 — User Management

| Attribute | Specification |
|---|---|
| Route | `#/users` |
| Purpose | Let a Super Admin administer platform-wide accounts and the global `system_role`. |
| Access | Super Admin only. Other authenticated roles who enter the URL directly see the Forbidden state; no user API call is made. |
| APIs | `GET /users`, `PATCH /users/{id}` |

**Header.** Breadcrumb “Administration / Users.” `<h1>User management</h1>` with copy “Platform accounts and global roles. Organization roles are managed inside each organization’s member list.” An info callout distinguishes the two role layers: “Super Admin is a platform role that can enter every organization. Administrator, Analyst, and Viewer are organization roles.”

**Filters and table.**

- Search (`q`: name or email), System role (All, User, Super Admin), Status (All, Active, Inactive), Sort (Name default, Email, Newest created, Recently signed in), sort order, page size. URL query state.
- Table columns: User (full name in emphasis + email in muted text), System role badge (`Super Admin` uses a strong shield/star icon treatment; `User` is neutral), Status (Active/Inactive with icon), Last sign-in (local time or “Never”), Created, row action menu with “Manage user.” No create, delete, invite, password-view, or password-reset controls exist; accounts are created by Registration and passwords are changed only by their owners.
- Loading/error/empty states follow the shared patterns. Initial error with Retry; refresh error keeps rows with stale banner. No match: Clear filters. Empty directory is not expected in a working installation but shows “No users found.”

**Manage user dialog.**

- Header: user’s full name and email, read-only. Fields: Full name (2–150), System role select (User, Super Admin) with explanations, Active status switch (`is_active`) with helper “Inactive users cannot sign in or use API tokens. Deactivating also invalidates every existing session.” Only changed fields are sent in `PATCH /users/{id}`. Save button disabled when nothing changed or while saving (“Saving…”).
- Dynamic warnings inside the dialog:
  - Choosing Super Admin when the user is currently User shows a danger-toned callout: “Super Admin grants access to every organization, including platform audit logs and user management.”
  - Turning Active off shows: “This signs the user out everywhere and blocks future sign-in until reactivated.”
- On `200`: update the row, refresh `/auth/me` if the edited user is the current user (to update the header/user menu name or role), toast “User updated,” and close the dialog. If the current Super Admin changes their own name, the sidebar identity updates immediately.
- `409 last_super_admin`: inline alert “At least one active Super Admin must remain. Promote or reactivate another Super Admin first.” 
- `409 cannot_deactivate_self`: inline alert “You cannot deactivate your own account. Ask another Super Admin if this account must be removed from service.” 
- `422 validation_error`, `404`, `403`, `429`, `5xx`: shared error handling. On `403`/`404`, close the dialog and reload the list; if access was lost, route guard redirects to Forbidden on reload.
- A Super Admin editing their own role to User is allowed only if another active Super Admin exists; after success the app re-bootstraps `/auth/me` and organizations and redirects to an accessible workspace route (the Users page becomes inaccessible).

**Accessibility.** The Active control is a labelled switch/checkbox with visible state text, not color-only. Warning callouts are associated with the relevant controls and announced when they change. Initial focus goes to the full name input; Escape closes only when no request is in flight.

---

### P13 — Audit Logs

| Attribute | Specification |
|---|---|
| Route | `#/audit-logs` |
| Purpose | Provide an append-only, filterable record of security and business actions for the active organization (Administrators) or across the platform (Super Admins). |
| Access | Super Admin and organization Administrator (active organization). Other roles are redirected to Forbidden. |
| APIs | `GET /audit-logs`; `GET /organizations` for the Super Admin organization filter and resolving organization names; `GET /organizations/{id}/members` and, for Super Admin, `GET /users` for resolving actor filter options |

**Header.** Breadcrumb “Administration / Audit logs.” `<h1>Audit logs</h1>` with copy “Append-only record of access and business changes. Entries cannot be edited or deleted from the application.” An info line states the active scope in words, for example “Scope: Acme Analytics” or “Scope: All organizations, including platform events.”

**Scope controls (Super Admin only).** A segmented control or radio group “Scope”: “This organization” (`scope=organization`, default) and “All organizations” (`scope=all`). In All organizations mode, an optional Organization filter (AsyncCombobox searching `GET /organizations?q=…`) appears and sends `organization_id` only when scope is `all`. In This organization mode the control is absent and the query uses the active organization header. Changing the active organization from the top bar resets `scope` to `organization` and clears the organization filter. For Administrators no scope controls exist; the UI never sends `scope=all` or `organization_id`, and if a crafted URL contains them they are ignored client-side (server still returns `403 forbidden_query_parameter`).

**Filter bar.**

- Action select: “All actions” plus the complete catalog from the API blueprint grouped by area in `<optgroup>` labels (Authentication, Organizations & members, Users, Datasets, Mappings, Reconciliation, Exceptions, Reports); option values are the exact action strings. Grouping is presentation only; at least one action per catalog key is listed.
- Entity type select (All, Dataset, Column mapping, Reconciliation job, Exception, Report, User, Organization, Organization member).
- Entity ID text input (string up to 64; trimmed), Actor (Super Admin: any user via AsyncCombobox against `GET /users`; Administrator: organization members via `GET /organizations/{orgId}/members`; selecting a member sends `actor_user_id`), search `q` (action/summary text, max 200), Created from/to dates, Clear filters. Sort: Newest first (default) or Action A–Z; page size.
- URL query state reflects scope, organization_id (only for Super Admin with scope=all), filters, sort, page. On load, each value is validated against the allowlists/enums before building the API query. Unknown action or entity type values are dropped with a subtle notice.

**Table.** In organization scope: columns Time, Actor, Action, Summary, Entity, Details (`+` disclosure button per row). In All organizations scope, add Organization column showing the organization name or “Platform” when `organization` is null. 
- Time: local timestamp, title shows full UTC timestamp. Actor: full name + email (or “System” when actor null and the action is a worker/system action; “Anonymous” when actor null for failed login/rate-limit events; the UI distinguishes by action prefix `auth.login_failed`/`auth.rate_limited` and otherwise shows “System”). Action rendered as a mono chip/label. Summary plain text. Entity “type #id” or “—.” 
- Each row has a disclosure button (“Show details for audit entry 812”) with `aria-expanded` and `aria-controls`; expanding inserts a full-width panel below the row showing: metadata as pretty-printed JSON in a `<pre>` using `textContent` (or “No metadata”), IP address (or “—”), request ID (or “—”), and full UTC timestamp. Long summaries wrap rather than overflow.
- Loading skeleton rows; stale banner if refresh fails; empty states: no entries for org (“No audit entries yet”) or platform scope, and no matches (“No audit entries match these filters”, Clear filters). Pagination summary and controls follow the shared pattern. No export button exists because no export endpoint is defined.

**Accessibility.** Scope and filters are labelled; toggling All organizations announces the new scope sentence via a polite status message and refreshes the list. The action `<select>` groups are readable; expanded metadata is keyboard-scrollable (`tabindex="0"`) and not auto-focused. Row disclosures preserve focus on the toggle when collapsed.

---

### P14 — Account Settings

| Attribute | Specification |
|---|---|
| Route | `#/settings` |
| Purpose | Manage the signed-in user's profile, appearance preference, password, and view organization memberships. |
| Access | Any authenticated user. |
| APIs | `GET /auth/me`, `PATCH /auth/me`, `POST /auth/change-password`, `GET /organizations` |

**Header.** Eyebrow “Account,” `<h1>Account settings</h1>` with copy “Manage your profile, appearance, password, and workspace memberships.”

**Layout.** Two-column grid at ≥ 1200 px: left column (8) contains Profile and Password panels; right column (4) contains Appearance and Memberships panels. On narrower screens panels stack: Profile, Appearance, Password, Memberships.

**Profile panel.**

- Email shown as read-only text with helper “Email addresses cannot be changed in v1. Ask a Super Admin if your account must be recreated.” (No fake edit button.)
- Account type shown as a read-only badge: “Super Admin” or “User,” with helper explaining that organization-level roles are listed in Memberships.
- Full name input (2–150 after trim) prefilled from `/auth/me`, with Save button enabled only when changed and valid. `PATCH /auth/me` sends `{full_name}`. On `200`, update in-memory user, sidebar identity, greeting source, and top bar initials; toast “Profile updated.” Errors inline; while saving “Saving…”. Enter submits the form. Unsaved-changes guard applies to route changes.
- Display “Member since” from `user.created_at`.

**Appearance panel.**

- Theme preference radio group (segmented cards): **System** (default until the user chooses otherwise), **Light**, **Dark**, each with a small visual swatch and text. Selecting one immediately calls the theme manager: `system` removes `datasync.theme` and follows `matchMedia('(prefers-color-scheme: dark)')`; `light`/`dark` set `data-theme` and `data-bs-theme` on `<html>` and store `"light"`/`"dark"` in `localStorage`. A `change` listener on the media query updates the UI only in System mode.
- Copy: “Appearance is stored only in this browser. Charts update immediately and reduce motion follows your operating system setting.”
- Theme toggles in the top bar switch directly between light and dark (setting an explicit preference); choosing System requires this panel. The toggle updates its accessible label/pressed state.

**Password panel.**

- Fields: Current password (`autocomplete=current-password`), New password (`autocomplete=new-password`), Confirm new password (`autocomplete=new-password`), each with show/hide buttons. New password uses the same live policy checklist as Registration (12–128, upper, lower, digit, special); helper says “Changing your password signs you out everywhere.” Client checks that new equals confirm, satisfies the policy, and differs from current before submitting; server remains authoritative.
- Button “Change password” becomes “Changing password…”. POST body `{current_password, new_password}`. 
- `400 current_password_invalid` → inline error on Current password: “Current password is incorrect.” `422 validation_error` → map to fields (for example policy/new same as current); `429` → countdown; 401 → redirect Login. Password fields are cleared after any response.
- On `204`: all tokens are now invalid by the server. Clear in-memory session state, show no sensitive data, and navigate to `login.html?reason=password_changed`. Login displays “Your password was changed. Sign in again with your new password.” Password fields are cleared before navigation.
- No “sessions” list, “sign out everywhere,” MFA, or API-key controls are shown because those capabilities are not implemented in v1.

**Memberships panel.**

- Lists each accessible organization from `GET /organizations`: name, slug, role badge (`Administrator`/`Analyst`/`Viewer` for non-Super-Admins; for Super Admin show `Super Admin access` plus any membership role as secondary text if useful), and an “Active” badge for the selected organization. If there are no organizations, show “No organization memberships” and a short explanation.
- Each row has “Open organization” link to `#/organizations/{id}` and a “Use this organization” button that sets the active organization (if not already active), updates the switcher, and navigates to `#/dashboard` with a toast “Working in <name>.” The API request to switch does not exist; this is local selection only.
- A “Refresh memberships” button re-fetches `/organizations` and updates the switcher, useful after another tab changed membership. If the active organization disappeared, membership bootstrap selects the first accessible organization or shows No Workspace.

**Sign out.** Available from the user menu on every authenticated page; Account Settings repeats a secondary “Sign out” button in the footer area of the Profile panel. It uses the shared logout flow (CSRF-protected POST, clears state, navigates to Login) and shows a busy state.

---

## 6. Frontend architecture and security

### 6.1 Planned file layout

```text
frontend/
├── login.html
├── register.html
├── index.html                      # authenticated application shell
└── assets/
    ├── css/
    │   ├── tokens.css              # color, type, spacing, motion variables
    │   ├── base.css                # reset, typography, focus, accessibility utilities
    │   ├── layout.css              # shell, rail, top bar, grids, responsive breakpoints
    │   ├── components.css          # buttons, forms, tables, badges, dialogs, charts, toasts
    │   └── pages.css               # page-specific compositions (dashboard, mapping editor, auth)
    ├── img/
    │   └── brand-mark.svg          # static first-party mark
    ├── js/
    │   ├── theme-init.js           # tiny classic script in <head>; applies theme before paint
    │   ├── app.js                  # entry module for login, register, and index
    │   ├── router.js               # hash router, guards, leave guards, focus/title handling
    │   ├── api.js                  # fetch/XHR client, errors, org header, CSRF, downloads
    │   ├── state.js                # in-memory session/workspace state and bootstrap
    │   ├── permissions.js          # pure UI permission predicates
    │   ├── theme.js                # System/Light/Dark preference manager
    │   ├── format.js               # safe labels, icons, dates, bytes, duration, percentages
    │   ├── ui.js                   # DOM builders, focus helpers, formatter glue
    │   ├── components/
    │   │   ├── async-combobox.js
    │   │   ├── chart.js            # Chart.js wrappers and theme rebuilds
    │   │   ├── confirm-dialog.js
    │   │   ├── data-state.js       # skeletons, empty/error/stale states
    │   │   ├── download-report.js
    │   │   ├── form.js             # field errors, busy controls, dirty tracking
    │   │   ├── pagination.js
    │   │   ├── raw-value.js
    │   │   ├── status-badge.js
    │   │   └── toast.js
    │   └── pages/
    │       ├── login.js
    │       ├── register.js
    │       ├── dashboard.js
    │       ├── organizations.js
    │       ├── organization-detail.js
    │       ├── datasets.js
    │       ├── dataset-detail.js
    │       ├── dataset-upload.js
    │       ├── mappings.js
    │       ├── mapping-detail.js
    │       ├── mapping-edit.js
    │       ├── reconciliation-new.js
    │       ├── reconciliation-list.js
    │       ├── reconciliation-detail.js
    │       ├── exceptions.js
    │       ├── exception-detail.js
    │       ├── reports.js
    │       ├── users.js
    │       ├── audit-logs.js
    │       └── settings.js
    └── vendor/
        ├── bootstrap/              # pinned CSS + bundle JS + license
        ├── bootstrap-icons/        # pinned CSS + font files + license
        ├── chart.js/               # pinned UMD build + license
        └── fonts/                  # Manrope + JetBrains Mono woff2 + OFL texts
```

Rules: no CDN URLs, no web fonts fetched from third parties, no npm build, no transpiler, no framework runtime. Every vendor file carries its version and license. Third-party CSS/JS is included through local static files only.

### 6.2 Module responsibilities

| Module | Responsibility |
|---|---|
| `theme-init.js` | Classic external script loaded in `<head>` before CSS. Reads `localStorage.datasync.theme`; if absent uses `matchMedia('(prefers-color-scheme: dark)')`; sets `data-theme` and `data-bs-theme` on `<html>` to prevent a light flash. Contains no user data and never throws if storage is blocked. |
| `app.js` | Detects the page from `<body data-page="login|register|index">`; applies theme wiring; installs global error/rejection handlers; on `DOMContentLoaded` (when vendor scripts are ready) runs either the auth-page controller or `bootstrapSession` + router; cleans up on unload. |
| `state.js` | Holds the authenticated user, memberships, accessible organizations, active organization ID and effective role, session-ready flag, and in-memory lookup helpers. Performs `GET /auth/me` + `GET /organizations`, resolves the stored active organization, clears all state on sign-out/401, and emits change events so the shell updates. |
| `permissions.js` | Pure predicates only: `isSuperAdmin`, `canCreateOrganization` (Super Admin or Administrator in at least one organization), `canManageOrganization(orgId)`, `canViewAuditLogs` (Super Admin or Administrator in active organization), `canManageUsers`, `canUploadDatasets`, `canManageMappings`, `canRunReconciliation`, `canManageExceptions`, `canGenerateReports`. The API remains authoritative. |
| `router.js` | Route table with lazy dynamic imports for page modules; URL/hash parsing; query serialization; auth, role, and active-organization guards; route abort controllers; dirty-leave guards; focus and title updates; NotFound and Forbidden views; initial redirect logic. |
| `api.js` | Single HTTP boundary; no page calls `fetch` directly. Adds base path, org header, CSRF header, JSON handling, error normalization, 401 coordination, uploads, and downloads. |
| `ui.js` | Safe DOM creation (`el(tag, attrs, children)`), clearing/replacing nodes, `setBusy(button, label)`, focus helpers, alert builders, icon creation, event listener cleanup. |
| `format.js` | Label/icon maps for enums; local date/time formatting with UTC title; `formatDurationMs`; `formatBytes`; `formatPercent`; status tone lookup; no data fetching. |
| `theme.js` | Theme preference read/write, system media-query listener, top-bar toggle state, chart refresh event dispatch. |
| `components/*` | Reusable accessible UI pieces described in sections 3 and 6.4. Components accept data and callbacks; they never fetch directly. |
| `pages/*` | One module per route/view. Each exports a mount function receiving `{root, route, signal}` and returns optional cleanup. Pages own view state, call `api.js`, render safe DOM, and wire components. Page modules do not read cookies, tokens, or `localStorage` except through state/theme helpers. |

### 6.3 API client contract

- **Base and authentication.** All calls go to `/api/v1` on the same origin with `credentials: 'same-origin'`, `cache: 'no-store'`, and `Accept: application/json`. The UI never sends an `Authorization` header and never reads the `datasync_access_token` cookie.
- **Organization scope.** Org-context calls pass `org: true`; `api.js` adds `X-Organization-Id` from in-memory `state.activeOrganizationId`. If that value is missing, the client throws a local error before sending, and the page shows the No Workspace state. Organization-management calls do not set this header; reports and audit calls always do.
- **CSRF.** For methods other than GET/HEAD/OPTIONS, if the `datasync_csrf` cookie is present, the client adds `X-CSRF-Token` with its exact value. Login, registration, and token requests have no session cookie yet and simply omit the header. The CSRF cookie is never stored elsewhere.
- **Query building.** `undefined`, `null`, and empty-string parameters are omitted; `false` is kept when a parameter is explicitly included; callers trim `q` and validate values against allowlists before calling. IDs are validated as positive safe integers. No API path is built by string-concatenating raw user text.
- **Errors.** Non-2xx responses are converted to an `ApiError` with `status`, `code`, `message`, `details`, `requestId` (from the JSON envelope or `X-Request-ID`), and `retryAfter` (seconds from `Retry-After`, defaulting to 60 only when a 429 lacks the header). Network failures become `ApiError` with code `network_error`; aborted requests become `AbortError` and are ignored by pages. Non-JSON error bodies (for example an Nginx 413/502/504 page) are mapped by HTTP status to safe generic copy; the UI never renders the response body as HTML.
- **401 coordination.** `api.js` calls a registered unauthorized handler for 401 responses from endpoints other than login, registration, token, logout, and password change. The handler clears session state, preserves only the current internal route as `returnTo`, and sends the browser to `login.html`. Endpoints that handle their own 401 (login wrong credentials are 401 `invalid_credentials`; token endpoint) show local errors. Logout tolerates 204 without further action.
- **429 handling.** Pages use `retryAfter` to start a countdown on the triggering button and announce when it is available again. The countdown stops on route cleanup.
- **Uploads.** Only `POST /datasets/upload` uses `XMLHttpRequest`: same-origin credentials, CSRF header, `Accept: application/json`, no manually set `Content-Type` (the browser adds the multipart boundary), upload progress callback, abort signal support, and JSON response parsing identical to `fetch` errors.
- **Downloads.** `downloadReport(report, {signal})` fetches `/api/v1/reports/{id}/download` with the org header and cookies, without the CSRF header (GET). On success it returns `{blob, filename}` where filename is parsed from `Content-Disposition` with `report.download_filename` as fallback and sanitized to a basename. The component creates an object URL, clicks a temporary `<a download>`, and revokes the URL on a timer. On failure the JSON error envelope is parsed with the same `ApiError` mapping. There is no direct hyperlink to a report file.

### 6.4 Shared components

| Component | Contract and accessibility notes |
|---|---|
| `AsyncCombobox` | Single-select async picker used for mapping, dataset, job, organization, member, and actor lookups. Props: `id`, `label`, `provider({q, signal})` returning `{items:[{value,label,subtitle?}], total}`, optional fixed choice, `onChange`, `placeholder`, `clearable`, `selected`. Renders a labelled text input with `role="combobox"`, `aria-expanded`, `aria-controls`, `aria-autocomplete="list"`, `aria-activedescendant`; a popup listbox with options; a clear button; and a selected-value summary where needed. Opens on click/ArrowDown, fetches initial recent options when empty, debounces typing by 250 ms, aborts previous requests, ignores stale responses by sequence number, and shows loading, “No matches,” or an inline error with Retry. Keyboard: Up/Down move the active option, Enter selects, Escape closes and restores the input text, Tab closes without trapping focus. Selection is communicated via the input value and a polite status message. String values are compared as strings. |
| `StatusBadge` | Renders icon + label + tone from the enum tables; unknown values fall back to neutral text rather than throwing. |
| `Pagination` | Given page/page_size/total/pages and callbacks, renders “Showing X–Y of Z,” Previous/Next, and compact page numbers with `aria-current="page"`. Hidden when total is 0. |
| `DataState` | Standard skeleton, empty, error, and stale-banner blocks with request ID, Retry button, and optional actions. Ensures error and empty content are announced politely. |
| `Form` helpers | `showFieldError(input, message)`, `clearFieldError`, `applyServerErrors(form, error, mapping)`, `focusFirstError`, `setBusy`, and dirty tracking. Server `details[].field` paths are matched against a page-supplied field map. |
| `RawValue` | Renders a source cell safely: non-empty → clamped text with “Show value” toggle and Copy button; empty → muted `Empty` label. Owns no HTML injection path. |
| `ConfirmDialog` | Accessible Bootstrap modal wrapper with title, consequence text, confirm/cancel labels, danger variant, busy state, focus trap/restore, Escape = cancel. |
| `Toast` | Fixed polite/assertive live regions; success and info are polite, errors may be assertive; dismiss button; auto-dismiss timers cleared on navigation. |
| `DownloadReport` | Button + shared download helper with busy state, error mapping for 409/410/404/429/5xx, and “Download started” status. Supports inline placement on job detail and reports page/dialog. |
| `Chart` wrapper | Creates/destroys Chart.js instances from a canvas, token-derived colors, responsive resize, accessible label, and rebuild on `datasync:themechange`; the page supplies the data table equivalent. |

### 6.5 State, URL, and navigation lifecycle

- **In-memory only:** user identity, organization list, active organization, memberships, and page data exist only in memory. A page reload re-bootstraps from `/auth/me` and `/organizations`.
- **Persisted keys:** only `datasync.theme` (`"light"` or `"dark"`; absent means System) and `datasync.active_organization_id` (numeric string). Nothing else is written to `localStorage`, `sessionStorage`, IndexedDB, or the Cache API.
- **Organization switch:** router aborts the current page's controllers, clears page view data, sets the new active organization in state, persists its ID, rebuilds the shell role-dependent navigation, and re-mounts the current route (or sends org-specific routes such as Users/Organizations to a safe destination where the header is irrelevant). Audit logs reset to organization scope. Any in-flight mutation from the previous page must finish or be explicitly confirmed before switching; the switcher is disabled while a mutation is pending.
- **Session loss:** 401 from any normal request clears all in-memory data and cancels pending page requests; back navigation to cached DOM is prevented by re-running the guard on `hashchange`/`pageshow` and by `Cache-Control: no-store` on HTML.
- **Logout:** POST first; on success clear state and navigate; on network failure keep the page and show a retryable error (the user can retry). Local state is not cleared to masquerade a successful server revocation.
- **Back/forward:** all list filters live in the hash query; browser history works. Dialogs are not history entries, so Back closes nothing unexpectedly and returns to the previous page; closing a dialog restores focus.
- **Mutations:** after create/update/delete, pages reload the affected API data rather than patching optimistic copies, except for obvious in-place UI state (button busy, dialog close). Counts and badges therefore always reflect the server response view.
- **Polling:** job detail polls every 3 seconds, job list every 5 seconds while active rows exist, each only while the document is visible and not during an in-flight poll. Controllers abort on route change; polls stop on terminal status or repeated visibility hidden. Dashboard is manual-refresh only. No other page polls.

### 6.6 Frontend security requirements

1. **DOM injection.** Application code never uses `innerHTML`, `outerHTML`, `insertAdjacentHTML`, `document.write`, `eval`, `new Function`, or string-based timers. All API-derived text is set with `textContent` or created as text nodes via `el()`. Attribute names are allowlisted by the builder; `on*` attributes and `javascript:` URLs are impossible. Links are constructed only from fixed routes and integer IDs encoded with `encodeURIComponent`.
2. **Raw and rich data.** Exception descriptions, API error messages, metadata JSON, and file/dataset names are rendered as text. Metadata is displayed in `<pre>` via `textContent`. Uploaded file contents are never rendered as HTML; preview cells are plain text.
3. **Credentials.** Access tokens are never readable by JavaScript, never stored in web storage, never put in URLs, and never logged. CSRF token values are read only from the readable cookie by `api.js` and used only in the header. Password fields are cleared after submission and on failure; no password appears in console logs, toasts, or error details.
4. **CSRF and origin.** Every unsafe cookie-authenticated request includes `X-CSRF-Token`; pages cannot bypass `api.js`. Auth pages post directly through the same client.
5. **External resources.** None at runtime. Vendor assets are pinned locally; the CSP in the architecture stays same-origin for scripts, fonts, images (except `data:` used by Chart.js if needed), and connections. Inline styles remain allowed only because Bootstrap/Chart.js set style attributes at runtime; app code changes classes and CSS custom properties instead of writing style strings with untrusted content.
6. **New windows and clipboard.** Any new-tab link (for example “View mapping”) uses `target="_blank"` with `rel="noopener noreferrer"`; the app never calls `window.open` with API data. Clipboard writes happen only on explicit user action, copy raw cell/key text, and show a toast.
7. **Client logs.** Production code logs nothing containing API payloads, names, emails, keys, values, tokens, or metadata. A global error boundary shows a safe message; unexpected exceptions are not rendered verbatim.
8. **Caching and remnants.** API requests use `cache: 'no-store'`; object URLs are revoked; page controllers clear intervals, listeners, charts, and AbortControllers on unmount. After sign-out or organization switch, prior-organization DOM is replaced, not merely hidden.
9. **Third-party UI text.** Content rendered inside Bootstrap tooltips/popovers/modals is text-only via the DOM builders; tooltip `title` attributes are set with `setAttribute` after plain text, never HTML strings.
10. **Transport.** Production serves the site over HTTPS with `COOKIE_SECURE=true`; the client never weakens cookie handling or attempts to bypass mixed-content protections.

### 6.7 Accessibility and interaction quality gates

The following are checked in Phase 11 using keyboard-only passes, screen-reader smoke checks (NVDA or VoiceOver), browser zoom, and contrast tooling:

- Every page has one `<h1>`, landmark regions (`nav`, `header`, `main`), a skip link, and a logical heading order.
- All controls are reachable and operable by keyboard; focus order matches visual order; focus is always visible; modals trap focus and restore it; route changes focus the page heading.
- Forms use persistent labels, required text, helper/error associations, and move focus to the first error after a failed submit.
- Status is never conveyed by color alone; charts have text summaries and data tables; live regions announce status changes without flooding.
- At 360 px width and 200% text zoom, no primary workflow requires two-dimensional page scrolling; tables have their own labelled scroll region.
- Light and dark themes both meet contrast targets; forced-colors mode remains usable; `prefers-reduced-motion` removes non-essential motion.
- Browser acceptance checks cover current Chrome, Edge, Firefox, and Safari; any known browser-specific limitation is recorded in the Phase 11 verification report rather than hidden.

### 6.8 Frontend verification approach

- **Static checks:** JavaScript modules pass syntax checking; HTML has no inline scripts or event-handler attributes; grep/static checks confirm no `innerHTML` usage with data, no third-party URLs, no tokens in storage, and vendor licenses present.
- **API-backed browser acceptance:** the Phase 11 checklist exercises every page, permission state, empty/loading/error state, poll transition, form validation path, download, light/dark theme, mobile layout, and keyboard flow against the running application.
- **Regression:** each phase that adds a page adds browser checks for that page and re-runs the earlier page flows it could affect (for example, an org switch does not break authenticated pages; a session expiry returns to Login and back).
- **No hardcoded data:** acceptance includes a static search for production metrics and a review that every KPI, chart series, list, and detail value originates from an API response.

---

## 7. Document change control

This UI blueprint and [05-api-blueprint.md](05-api-blueprint.md) are the design contracts for Phases 4–11. A change discovered during implementation is handled by a short entry in `docs/decisions.md` (created when the first amendment is needed) describing the old rule, the new rule, and affected requirement/test IDs. No page may silently diverge from the routes, permissions, error handling, or security rules defined here.

