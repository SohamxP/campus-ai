export const signupMessage = "If confirmation is required and this address can receive email, a link will be sent. Already registered? Sign in or reset your password.";
export const resetMessage = "If an account can receive email at this address, a password reset link will be sent.";
export const resendMessage = "If this address is eligible for confirmation, a new link will be sent.";
export const cooldownMs = 60_000;

/** @param {string} email */
export function normalizeEmail(email) { return email.trim().toLowerCase(); }

/** @param {string} password @param {string} confirmation */
export function validateNewPassword(password, confirmation) {
  if ([...password].length < 12) return "Use at least 12 characters.";
  if (new TextEncoder().encode(password).length > 72) return "Use a password of at most 72 UTF-8 bytes.";
  if (password !== confirmation) return "Passwords do not match.";
  return "";
}

/** @param {number} deadline @param {number} now */
export function secondsRemaining(deadline, now) {
  return Math.max(0, Math.ceil((deadline - now) / 1000));
}

/** @param {unknown} error */
export function errorCode(error) {
  return error && typeof error === "object" && "code" in error && typeof error.code === "string" ? error.code : "";
}

/** @param {unknown} error */
export function authError(error) {
  switch (errorCode(error)) {
    case "invalid_credentials": return "Email or password is incorrect. Try again or reset your password.";
    case "email_not_confirmed": return "Check your inbox for the confirmation link or request another below.";
    case "over_email_send_rate_limit":
    case "over_request_rate_limit": return "Too many requests. Please wait before trying again.";
    case "weak_password": return "Choose a stronger password.";
    case "same_password": return "Choose a password different from your current password.";
    case "email_address_invalid": return "Check the email address and try again.";
    default: return "The request could not be completed. Please try again later.";
  }
}

/** @param {unknown} error */
export function isPrivateAccountError(error) {
  return ["user_already_exists", "email_exists", "user_not_found", "email_not_confirmed"].includes(errorCode(error));
}

/** Parse only the implicit recovery fragment; never fall back to a previous session. @param {string} hash */
export function recoveryTokens(hash) {
  const params = new URLSearchParams(hash.replace(/^#/, ""));
  const access_token = params.get("access_token");
  const refresh_token = params.get("refresh_token");
  if (params.has("error") || params.has("error_code") || params.get("type") !== "recovery" || !access_token || !refresh_token) return null;
  return { access_token, refresh_token };
}

/** Allow the persistent client to consume only non-recovery implicit callbacks on /auth. @param {string} pathname @param {string} hash */
export function shouldDetectSessionInUrl(pathname, hash) {
  const normalized = pathname.replace(/\/+$/, "") || "/";
  if (normalized !== "/auth") return false;
  const params = new URLSearchParams(hash.replace(/^#/, ""));
  return params.get("type") !== "recovery";
}
