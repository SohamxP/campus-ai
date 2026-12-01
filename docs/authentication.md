# CampusAI authentication deployment checklist

The web client uses Supabase email/password auth with implicit-flow email links. No database migration, credentials change, or paid service is required for the application code.

## Supabase configuration (verify before deployment)

In Authentication → URL Configuration, set Site URL to the canonical production origin (`https://campusai.sohampanchal.dev`), and allow these exact redirect URLs:

- `https://campusai.sohampanchal.dev/auth`
- `https://campusai.sohampanchal.dev/auth/reset-password`
- `https://campus-ai-peach.vercel.app/auth`
- `https://campus-ai-peach.vercel.app/auth/reset-password`
- `http://localhost:3000/auth`
- `http://localhost:3000/auth/reset-password`

If the production domain changes, use its exact corresponding URLs. For previews, explicitly allow trusted preview origins only when needed. Confirm signup and recovery email templates still use Supabase's `{{ .ConfirmationURL }}`. The reset screen intentionally accepts the implicit recovery fragment, not PKCE codes or custom token-hash templates. Do not disable confirmation to work around email delivery. Check custom SMTP configuration before expecting public signup or recovery to work reliably. Default Supabase SMTP is restricted and rate-limited; custom SMTP is a separate operational decision.

## Automated checks

From `apps/web`, run `npm ci`, `npm test`, and `npm run build` with the usual public Supabase and AI service environment variables. CI runs the regression tests before the web build. The tests cover input validation, account-private messages, cooldown, and recovery-fragment parsing; they do not simulate the entire browser or deliver live email.

## Live smoke test (use a dedicated test account)

1. Sign in with an existing confirmed account, including one whose original password is shorter than 12 characters. Verify course access is unchanged.
2. Submit signup for an existing verified email: no new-account or delivery guarantee should appear. Try wrong credentials and confirm recovery is offered.
3. Sign up with an unused test email, confirm that the email actually arrives, follow the link, and confirm the app opens the signed-in home page. Check Auth Logs if email does not arrive.
4. Request a new confirmation from an eligible unconfirmed test account. Confirm the 60-second UI cooldown; server limits remain authoritative.
5. Request a password reset, open the email link in a fresh browser, confirm the displayed email, reject weak or mismatched passwords, and save a new password. Check that the old password fails and the new one succeeds.
6. Open the reset route without a recovery link and with an expired/used link while another account is signed in. Verify no password form is shown and the unrelated account is unchanged. Refreshing a consumed recovery page requires a new link because recovery credentials are held only in memory.
7. Confirm production and localhost links land on their intended origins. Verify sign-out and existing authorization controls.

The stronger minimum applies to new passwords in the frontend, not to existing login passwords. A matching server-side minimum, custom SMTP, and live email testing require separate configuration review.
