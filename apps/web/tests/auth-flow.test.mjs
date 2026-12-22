import test from 'node:test';
import assert from 'node:assert/strict';
import { normalizeEmail, validateNewPassword, secondsRemaining, authError, isPrivateAccountError, recoveryTokens, signupMessage, resetMessage, resendMessage } from '../lib/auth-flow.mjs';

test('normalizes email but does not modify passwords', () => { assert.equal(normalizeEmail('  Person@Example.COM '), 'person@example.com'); assert.equal(validateNewPassword(' a secure password ', ' a secure password '), ''); });
test('requires 12 characters for new passwords', () => { assert.match(validateNewPassword('short', 'short'), /12/); assert.equal(validateNewPassword('abcdefghijkl', 'abcdefghijkl'), ''); });
test('rejects mismatched passwords', () => assert.match(validateNewPassword('abcdefghijkl', 'abcdefghijkl!'), /match/));
test('enforces bcrypt byte limit even for unicode', () => { const p = '😀'.repeat(19); assert.match(validateNewPassword(p, p), /72/); });
test('cooldown rounds up and never becomes negative', () => { assert.equal(secondsRemaining(60000, 1), 60); assert.equal(secondsRemaining(60000, 59999), 1); assert.equal(secondsRemaining(60000, 60001), 0); });
test('existing and missing accounts are handled without disclosure', () => { for (const code of ['user_already_exists','email_exists','user_not_found','email_not_confirmed']) assert.equal(isPrivateAccountError({code}), true); assert.equal(isPrivateAccountError({code:'over_email_send_rate_limit'}), false); });
test('email messages are conditional rather than claiming delivery', () => { for (const msg of [signupMessage, resetMessage, resendMessage]) assert.match(msg, /^If /); });
test('errors are actionable without displaying raw server details', () => { assert.match(authError({code:'invalid_credentials'}), /reset your password/); assert.match(authError({code:'over_email_send_rate_limit'}), /wait/); assert.doesNotMatch(authError({message:'secret database detail'}), /secret/); });
test('recovery accepts complete recovery tokens', () => assert.deepEqual(recoveryTokens('#type=recovery&access_token=a&refresh_token=b'), {access_token:'a',refresh_token:'b'}));
test('recovery rejects expired, partial and non-recovery links', () => { for (const hash of ['', '#error_code=otp_expired&type=recovery', '#type=recovery&access_token=a', '#type=signup&access_token=a&refresh_token=b', '#type=recovery&access_token=a&refresh_token=b&error=denied']) assert.equal(recoveryTokens(hash), null); });
