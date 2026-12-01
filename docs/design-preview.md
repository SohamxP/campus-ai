# Phase 2 design preview

The preview is an independent Vercel deployment of the feature branch, not the production domain. Open `/design-preview` on the preview deployment to explore the dashboard with explicitly labeled fictional data, without signing in or mutating the production database. This route is disabled on production and is also available in local development.

- Explore course cards, list mode, name/code search, sorting, recent courses, light/dark themes and course creation/edit/delete dialogs. Sample changes are in memory only.
- For a real signed-in workspace, open `/` on the preview deployment and use an existing account. Preview requests use restricted same-origin rewrites to the configured HTTPS study API because the backend permits the production origin rather than arbitrary Vercel preview domains. This connects to real data: do not create or delete real courses simply to test the design.
- The new course rename endpoint is included in this branch and has an ownership-constrained UPDATE. Real rename will work only after the updated Python backend is deployed; the isolated design preview allows testing the complete edit interaction now.
- Existing course documents, question answering, flashcards, quizzes and progress remain available through their existing endpoints. The preview proxy may be subject to hosting upload or execution limits; use the production origin for large uploads until verified.
- Auth email redirects on the preview origin require an explicit Supabase allowlist entry. Do not add broad wildcard redirects; use an existing login or the sample preview for design review.
- Real course totals come from the authenticated course list, document lists and quiz mastery responses. Unknown metrics display a dash, never a fake zero. Recent courses are per-account, per-browser history.
- No schema migration or new dependency is required. Course deletion uses the existing endpoint and requires an explicit confirmation dialog.

## Test before merge
Run the existing web build and regression tests, backend tests, and verify the layout at mobile and desktop widths, both themes, keyboard dialog controls, real login and course listing. Verify rename authorization against the deployed backend before production release.

## Design comparison

Use the preview-only selector to compare A (Studio, original sage sidebar), B (Library, editorial typography and top navigation), and C (Index, compact monochrome-blue list-first layout). All three share the same sample state, course actions, and theme toggle. The real workspace remains Studio until the design is selected. These options change the dashboard only; the chosen visual system will be applied to the study and authentication screens after review.

D (Scholar) is the default design-review variant, not the production default. It combines a compact sidebar and course list, warm paper-like colors, serif headings, and a recent-course resume section instead of aggregate statistics. All four alternatives remain selectable; course-level counts and quiz accuracy stay factual. The selected design will be applied to the rest of the app after approval.

## Selected direction: Index

Index is now the default for the real dashboard, as well as the design comparison. Its colors and typography apply globally to the auth pages and study panels. The new course workspace uses a compact study navigation rail and document list, with existing API-backed upload, question answering, flashcard, quiz, and progress flows. Open `/design-preview/course` on the preview deployment for the shared workspace with fictional, local-only materials, fixed example answer, interactive sample flashcards and quiz, and example progress. Sample uploads are disabled; example answers never call an AI API; sample results do not affect real accounts. Alternative dashboard designs remain available only in the design review. No production merge until user approval.
