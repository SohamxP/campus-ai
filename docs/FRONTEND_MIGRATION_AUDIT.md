# Milestone 8 — Frontend Migration Parity, Performance & Release Audit

Audit of the parallel Vue 3 / Frappe UI frontend (`apps/web-vue`) against the legacy Next.js / React frontend (`apps/web`) on branch `feat/frappe-ui-migration` (base `2698782`).

> **Scope note:** All performance comparisons, auth callback flows, study/practice journeys, and accessibility scans below ran against **local synthetic fixtures** on a single Apple M4 MacBook Air (16 GB unified memory, passive cooling). They do **not** measure live Supabase email delivery, live Google Gemini generation, network TLS/RTT, Render cold starts, or production traffic. `apps/web` is preserved unchanged until preview deployment and live parity verification succeed.

---

## 1. Functional Parity Matrix

| Area | Feature / Route | React (`apps/web`) | Vue / Frappe UI (`apps/web-vue`) | Parity & Notes |
| --- | --- | --- | --- | --- |
| Public entry | Landing page (`/welcome` vs `/`) | Static editorial page + preview | Editorial page + synthetic `ProductPreview` (`Tabs`, citations, flashcards, quiz) | Equivalent; Vue uses `/welcome` for public landing so `/` redirects unauthenticated users cleanly to `/auth`. |
| Auth | Sign in, sign up, resend, forgot (`/auth`) | Implicit flow, cooldown, anti-enumeration | Same `auth-flow.mjs` contracts, 60s cooldown, `safeNext()` restricted to `requiresAuth` routes | Improved: Vue restricts `next=` to protected router targets and blocks recovery fragments on `/auth`. |
| Auth | Password recovery (`/auth/reset-password`) | Shared client `detectSessionInUrl` defaults `true` (**race risk**) | Shared client uses `shouldDetectSessionInUrl()` (`false` outside non-recovery `/auth`); isolated in-memory client (`persistSession: false`) | **Improved & fixed in Vue.** Legacy React still has the shared-client race. |
| Dashboard | Course overview (`/`) | Cards, search, sort, CRUD, skeletons | Frappe UI cards/list toggle, search, sort, CRUD dialogs, progressive stats, per-user recent IDs, `60s` owner-scoped cache + dedup | Equivalent + M1 carry-over intact. |
| Study | Course workspace (`/courses/:courseId`) | Workspace load, streaming chat, stop, saved chats, citation modal | Concurrent workspace load, **deferred** saved history fetch on open, rAF-throttled SSE stream, Stop abort, saved chat consent & revision guard, citation dialog | Equivalent + fewer initial requests (no `/conversations` on workspace open). |
| Materials | PDF upload, delete, status polling | Single PDF upload, polling, delete | Drag-drop/pick PDF, validation, delete confirmation, serial backoff polling (`2s→30s`), pauses offline/hidden | Equivalent; failed PDFs require re-upload (no backend retry endpoint). |
| Practice | Flashcards & spaced repetition | Deck view, flip, 1–4 rating | Lazy tab, Arrow/Space/1–4 shortcuts, idempotent `request_id` retry, server `version` check | Equivalent; persistence requires optional `flashcard_review_state.sql`. |
| Practice | Standard & adaptive quizzes | Generate, grade, feedback | Lazy tab, adaptive allocation display, lost-response lock preventing duplicate un-idempotent grading | Equivalent. |
| Analytics | Learning progress & study plan | Topic mastery & due counts | Independent partial-load cards: all-attempt totals, first-attempt estimates, review dates, due count | Equivalent. |
| Engineering Lab | Overview + 5 interactive labs | `/engineering-lab/{retrieval,vectors,ingestion,reliability,architecture}` | All 6 routes, byte-identical `/lab/*.json` snapshots, **async split per-lab bundles** | Equivalent + smaller overview bundle. Note: architecture explorer documents the reference React stack at `2698782`. |
| Design preview | `/design-preview`, `/design-preview/course` | Dynamic preview routes | Replaced by inline synthetic `ProductPreview` on `/welcome` | Intentional consolidation; fictional preview stays zero-credential. |
| Themes & a11y | Light/dark theme, skip links, responsive | `ThemeProvider` (`localStorage.campusai-theme`) | Frappe `useColorScheme()` (`data-theme` + `localStorage.theme`), skip links, keyboard navigation | Improved contrast (`0` axe WCAG 2.0/2.1 A/AA violations verified on tested states). |

---

## 2. Controlled React vs Vue Performance Comparison

Raw artifacts preserved in [react_vs_vue_trials.json](../benchmarks/frontend_m8/react_vs_vue_trials.json), [summary.json](../benchmarks/frontend_m8/summary.json), and [pre_optimization_sample.json](../benchmarks/frontend_m8/pre_optimization_sample.json).

- **Setup:** 5 alternating trials per frontend (`odd`: React→Vue; `even`: Vue→React), Chromium `159.0.8154.113`, Node `v22.23.1`, `1440×900`, loopback HTTP with gzip, `50 ms` API delay, `25 ms` SSE delta interval.
- **Script:** [performance.mjs](../apps/web-vue/tests/browser/performance.mjs).

| Route / Metric (median, `n=5`) | React (`apps/web`) | Vue (`apps/web-vue`) | Delta (Vue vs React) |
| --- | ---: | ---: | ---: |
| Dashboard cold ready | `120.1 ms` (`111.5–181.7`) | `133.8 ms` (`128.4–140.3`) | `+13.7 ms` (slower) |
| Dashboard warm ready | `101.9 ms` (`91.6–106.8`) | `119.9 ms` (`111.1–122.2`) | `+18.0 ms` (slower) |
| Dashboard JS (gzip / raw) | `217.5 KB` / `783.5 KB` | `197.4 KB` / `629.6 KB` | **`-9.3%` gz / `-19.6%` raw** |
| Dashboard HTML (gzip) | `3.8 KB` | `0.4 KB` | `-89.5%` |
| Course 0 open ready / API calls | `95.3 ms` / `1` (`workspace`) | `93.7 ms` / `1` (`workspace`) | `-1.6 ms` |
| Course 1 open ready / API calls | `84.9 ms` / `1` (`workspace`) | `89.3 ms` / `1` (`workspace`) | `+4.4 ms` |
| Stream frames (first / last) | `20` (`64.5` / `557.3 ms`) | `20` (`74.2` / `574.6 ms`) | `+9.7` / `+17.3 ms` |
| Lab overview ready / JS gz (raw) | `44.7 ms` / `146.9 KB` (`512.1`) | `43.7 ms` / `131.8 KB` (`421.8`) | `-1.0 ms` / **`-10.3%` gz (`-17.6%` raw)** |
| Lab retrieval ready / net JS gz | `45.7 ms` / `15.4 KB` | `61.0 ms` / `36.8 KB` | `+15.3 ms` / `+21.4 KB` (loads shared `Select`) |
| Lab vectors ready / net JS gz | `57.7 ms` / `14.9 KB` | `74.2 ms` / `7.5 KB` | `+16.5 ms` / `-7.4 KB` |
| Lab ingestion ready / net JS gz | `48.5 ms` / `9.6 KB` | `60.6 ms` / `5.6 KB` | `+12.1 ms` / `-4.0 KB` |
| Lab reliability ready / net JS gz | `47.8 ms` / `10.0 KB` | `56.8 ms` / `3.7 KB` | `+9.0 ms` / `-6.3 KB` |
| Lab architecture ready / net JS gz | `53.9 ms` / `28.6 KB` | `57.3 ms` / `6.8 KB` | `+3.4 ms` / `-21.8 KB` |

### Pre- vs Post-Optimization Impact (Vue, `n=1` exploratory pre-sample vs `n=5` post)

- **Deferred history fetch (`StudyChat.vue`):** course-open API calls dropped from `["/courses/c0/workspace", "/query/courses/c0/conversations"]` to `["/courses/c0/workspace"]` (`-50%` initial requests).
- **Split Engineering Lab bundles (`LabView.vue`):** overview JS dropped from `191,317 B` (`186.8 KB`) gz to `134,963 B` (`131.8 KB`) gz (`-29.5%`). Per-lab async chunks: `RankingLab` `2.60 kB`, `ReliabilityLab` `3.79 kB`, `IngestionLab` `5.76 kB`, `VectorLab` `5.95 kB`, `ArchitectureLab` `6.97 kB` gz.
- **Honest trade-off:** Next.js prerendered SSG HTML delivered faster lab sub-route paint (`45.7–57.7 ms` vs `56.8–74.2 ms`) and faster cold/warm dashboard readiness (`+13.7/+18.0 ms` on loopback), while Vue shipped smaller initial JS, smaller raw JS across every route, tiny `0.4 KB` SPA HTML, and lower incremental JS on 4 of 5 lab sub-routes.
- **Follow-up optimization opportunity:** Vue's global stylesheet `dist/assets/index-*.css` is `388.54 kB` raw (`39.23 kB` gz) from Frappe UI Tailwind output; purging/tree-shaking unused utility classes could cut first-paint CSS overhead further.

---

## 3. Security, Isolation & Dependency Audit

### Application Controls (Verified in `apps/web-vue`)

- **Account isolation:** `App.vue` keys protected views by `authState.user?.id` (and `'recovery'` for password reset), forcing full remount on user switch. `auth.ts` invokes `applySession()` synchronously inside `onAuthStateChange` (local state + abort only, no Supabase API calls inside callback) to clear `courseLoader` cache and abort in-flight work before the next render. `DashboardView.vue` immediately redirects to `/auth` if `user?.id` clears.
- **Password recovery & open redirects:** `shouldDetectSessionInUrl(pathname, hash)` in `auth-flow.mjs` prevents the persistent Supabase client from consuming recovery tokens (both on `/auth/reset-password` and accidentally on `/auth`). Verified in `release.mjs` that valid and expired recovery links leave an existing signed-in user's `localStorage` session intact, and fresh recovery sessions remain strictly in memory with hashes stripped. `safeNext()` resolves against Vue Router and allows only `meta.requiresAuth` internal paths.
- **XSS / injection:** Zero uses of `v-html`, `innerHTML`, `outerHTML`, `eval`, `new Function`, `dangerouslySetInnerHTML`, or `document.write` in either frontend. `StudyAnswer.vue` renders a safe Markdown subset via Vue text interpolation; raw HTML and arbitrary links render as literal text.
- **Cancellation & duplicate mutations:** `course-service.mjs` uses ref-counted `AbortController`s and owner-scoped deduplication. `StudyChat.vue` cancels streams/history requests on unmount and Stop, rejects malformed/incomplete SSE frames, and forces reload on interrupted saved turns. `MaterialsPanel.vue` disables actions while uploading/deleting, validates single PDF selection/drop, and pauses serial polling when offline/hidden. Flashcard ratings reuse `request_id`; quiz grading locks resubmission when a response is lost (no backend idempotency key).
- **Error recovery:** `ErrorBoundary.vue`, `ConnectionNotice.vue`, Retry controls on history/sources/labs/materials/progress, and partial-failure isolation across Progress cards.

### Dependency Audit Summary

Raw summary: [dependency_audit_summary.json](../benchmarks/frontend_m8/dependency_audit_summary.json) (no `npm audit fix --force` run).

| Package | Total Advisories | Breakdown | Notes |
| --- | ---: | --- | --- |
| `apps/web-vue` (`npm ci`) | **`0`** | `0` info / `0` low / `0` moderate / `0` high / `0` critical | Verified on clean lockfile install (`386` pkgs). `@tailwindcss/typography` override pins `postcss-selector-parser@^6.1.6`. |
| `apps/web` (`npm ci`) | **`20`** | `1` low / `9` moderate / `8` high / **`2` critical** | Critical: `next` (direct, fix available `16.5.3` non-major) and `cross-spawn` (transitive). High: `postcss`, `sharp`, `brace-expansion`, `browserslist`, `js-yaml`, `nanoid`, `source-map-js`, `zod`. |

**Legacy React exposure assessment:** While `apps/web` remains deployed on Next.js `16.2.6`, it carries server/runtime advisories in `next` (App Router, Server Actions, image optimization, cache handling, middleware/proxy) plus transitive `sharp`/`postcss` advisories. Static-only `apps/web-vue` eliminates the Next.js server attack surface entirely (no Server Actions, no SSR, no image-optimization API). Do **not** expand scope to rewrite `apps/web` dependencies during this migration; keep `apps/web` strictly as a temporary rollback target and prioritize cutover to `apps/web-vue` once live preview parity is verified. (`cross-spawn` is Windows batch-file specific and low exposure on Linux/Vercel builds.)

---

## 4. Database Migrations Inventory

All migrations live under `ai-service/sql/` and are additive/backward-compatible with legacy reads.

### Required for Core M1+ Course Loading & Base AI Schema

| Migration | Purpose | Status |
| --- | --- | --- |
| `001_ai_schema.sql` | Base `courses` (incl. `code`), `documents`, `document_chunks` (`vector(384)` + `content_tsv` GIN) | Required on fresh DBs; verify existing Supabase tables before applying. |
| `007_course_loading_indexes.sql` | Composite indexes backing `course_overview` and `course_workspace` (`6–12×` faster locally) | Recommended/required for fast dashboard & workspace loading. |

### Optional Feature Migrations (Gracefully Degraded if Absent)

| Migration | Purpose | Behavior if Missing |
| --- | --- | --- |
| `saved_conversations.sql` | Persistent cross-device saved chat storage | Temporary in-memory chat continues working; History shows unavailable. |
| `flashcard_review_state.sql` | Spaced-repetition due queue & `version`/`request_id` persistence | Flashcard browsing/generation works; persistent scheduling unavailable. |

### Opt-In Backend Reliability / Lifecycle Migrations (Feature-Flagged Off by Default)

Apply sequentially **only** when activating queue ingestion, versioned lifecycle, or DB-layer RLS (see [MIGRATION_AND_ROLLOUT.md](MIGRATION_AND_ROLLOUT.md)):
`002_ingestion_queue.sql` → `003_document_lifecycle.sql` → `004_queue_lifecycle_link.sql` → `005_rls_and_runtime_reliability.sql` → `006_cache_epochs.sql`.

---

## 5. Deployment Configuration, Env Mapping & Rollback

### Vercel Project Settings for `apps/web-vue` (Preview First)

- **Root Directory:** `apps/web-vue`
- **Framework Preset:** Vite
- **Install Command:** `npm ci`
- **Build Command:** `npm run build`
- **Output Directory:** `dist`
- **SPA Rewrites & Headers:** already committed in [apps/web-vue/vercel.json](../apps/web-vue/vercel.json) (`/(.*) -> /index.html`, `X-Content-Type-Options: nosniff`, `Referrer-Policy: strict-origin-when-cross-origin`).
  - *Note:* Verify `/lab/*.json` and `/assets/*` are served statically before the rewrite fallback on Vercel (Vercel serves existing filesystem assets before `rewrites`). Confirm `Content-Type: application/json` for `/lab/*.json` in preview.

### Environment Variable Mapping

| Legacy React (`apps/web`) | Vue / Frappe UI (`apps/web-vue`) | Required? |
| --- | --- | --- |
| `NEXT_PUBLIC_SUPABASE_URL` | `VITE_SUPABASE_URL` | Required for auth/workspace (optional for zero-env Engineering Lab preview). |
| `NEXT_PUBLIC_SUPABASE_ANON_KEY` | `VITE_SUPABASE_ANON_KEY` | Required for auth/workspace (public anon key only; never service role). |
| `NEXT_PUBLIC_AI_API_URL` | `VITE_AI_API_URL` | Required for workspace/API calls. |

Also configure `FRONTEND_URL` / CORS allowed origins on `ai-service` (and `backend` if called directly) to include the preview URL and canonical domain.

### Supabase Auth Callback Compatibility

In Supabase **Authentication → URL Configuration**:
1. Keep existing `https://campusai.sohampanchal.dev/auth`, `/auth/reset-password`, and `http://localhost:3000/...` entries while React remains live.
2. Add the preview origin's `/auth` and `/auth/reset-password` URLs (and `http://localhost:5173/auth`, `http://localhost:5173/auth/reset-password` for local Vite dev).
3. Keep email templates using implicit `{{ .ConfirmationURL }}` (matches both apps).

### Cutover & Rollback Plan

1. **Preview deploy:** Deploy `apps/web-vue` to a **separate** Vercel preview project/URL without altering the production domain or removing `apps/web`.
2. **Live smoke checklist** (dedicated test account, outside synthetic suite):
   - Sign in, sign up, resend, forgot password, and password reset (including opening an expired link while another user is signed in).
   - Dashboard load, create/edit/delete course, upload/poll/delete PDF.
   - Streamed Gemini answer, Stop cancellation, citation excerpt check, saved chat create/reload/delete.
   - Flashcard rating persistence, adaptive quiz generation/grading, progress totals.
   - Anonymous `/engineering-lab` deep links & direct refresh (`SPA` rewrite check + `/lab/*.json` 200 OK).
3. **Cutover:** Point the production domain to the verified `apps/web-vue` Vercel project.
4. **Instant rollback:** Reassign the production domain back to the preserved `apps/web` Vercel project (or revert deployment in Vercel UI). Both frontends share identical backend API contracts and Supabase implicit auth callbacks — zero DB rollback is required.

---

## 6. Verification Totals

All checks below ran cleanly against the current working tree (or unchanged `apps/web` from `2698782`):

| Check | Result | Notes |
| --- | --- | --- |
| Clean `npm ci` (`apps/web-vue`) | Passed (`386` pkgs, `2s`) | `0` advisories (`web-vue-audit.json`) |
| Clean `npm ci` (`apps/web`) | Passed (`368` pkgs, `4s`) | `20` advisories incl. `2` critical (`web-audit.json`) |
| Vue `lint` / `typecheck` | `0` errors, `0` warnings | `eslint .` & `vue-tsc --noEmit` |
| Vue unit tests | **`24/24` passed** | Incl. new `shouldDetectSessionInUrl()` recovery cases |
| Vue production build | Passed (`3.32s`) | Split lab chunks; CSS follow-up `388.54 kB` raw (`39.23 kB` gz) |
| Browser `release.mjs` | **`7/7` passed** | `375/768/1440 × light/dark`, auth callbacks, recovery isolation, CRUD, offline, **0 axe violations** |
| Browser `dashboard.mjs` | **`7/7` passed** | Layout, mobile stats, contrast, keyboard nav, edit/delete cancel |
| Browser `study.mjs` | **`7/7` passed** | HTTP streaming, abort, malformed SSE, inert HTML, citations, saved chats, PDF upload/poll |
| Browser `practice.mjs` | **`7/7` passed** | Keyboard flashcards, idempotent retry, quiz lock, adaptive plan, partial progress |
| Browser `lab.mjs` | **`37/37` passed** | All 6 routes × 3 viewports × 2 themes, **0 axe violations** |
| React unit tests (`apps/web`) | **`25/25` passed** | Run from repository root |
| React build (`apps/web`) | Passed (`12/12` static pages) | Next.js `16.2.6` (verified pre-edit; `apps/web` untouched) |
| Express API `tsc --noEmit` | Passed (`0` errors) | `backend/` |
| AI service pytest (CI-safe) | **`123` passed, `18` skipped** | DB-gated tests skipped; `1` Starlette/anyio deprecation warning |

## 7. Curated Screenshots

Saved under [docs/screenshots/frappe-ui/](screenshots/frappe-ui/) (all synthetic data, light & dark, desktop & mobile):

- `welcome-desktop-light.png`, `welcome-desktop-dark.png`
- `dashboard-desktop-light.png`, `dashboard-desktop-dark.png`, `dashboard-mobile-light.png`
- `study-citation-light.png`, `study-desktop-dark.png`
- `progress-desktop-light.png`
- `lab-vectors-dark.png`
