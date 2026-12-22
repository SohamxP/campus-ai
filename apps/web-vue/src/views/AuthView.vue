<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { RouterLink, useRoute, useRouter } from 'vue-router'
import { createClient, type SupabaseClient } from '@supabase/supabase-js'
import { Alert, Badge, Button, Password, TextInput } from 'frappe-ui'
import PublicLayout from '@/components/PublicLayout.vue'
import { authState, initAuth } from '@/stores/auth'
import { isSupabaseConfigured, SUPABASE_ANON_KEY, SUPABASE_URL } from '@/lib/env'
import { getSupabase } from '@/lib/supabase'
import {
  authError,
  cooldownMs,
  isPrivateAccountError,
  normalizeEmail,
  recoveryTokens,
  resendMessage,
  resetMessage,
  secondsRemaining,
  signupMessage,
  validateNewPassword,
} from '@/lib/auth-flow.mjs'

type Mode = 'login' | 'signup' | 'forgot' | 'resend'

const modeCopy: Record<Mode, { badge: string; title: string; description: string; action: string }> = {
  login: {
    badge: 'Sign in',
    title: 'Welcome back',
    description: 'Sign in to continue studying from your courses.',
    action: 'Sign in',
  },
  signup: {
    badge: 'Create account',
    title: 'Create your account',
    description: 'Save your course PDFs, citations, flashcards, and study progress.',
    action: 'Create account',
  },
  forgot: {
    badge: 'Password reset',
    title: 'Reset your password',
    description: 'Enter your email address to request a secure reset link.',
    action: 'Send reset link',
  },
  resend: {
    badge: 'Email confirmation',
    title: 'Confirm your email',
    description: 'Request another confirmation link for your account.',
    action: 'Resend confirmation',
  },
}

const route = useRoute()
const router = useRouter()

const isResetRoute = computed(() => Boolean(route.meta.resetMode))
const initialMode = (): Mode => {
  const m = route.query.mode
  if (m === 'signup' || m === 'forgot' || m === 'resend') return m
  return 'login'
}

const mode = ref<Mode>(initialMode())
const email = ref('')
const password = ref('')
const confirmation = ref('')
const busy = ref(false)
const error = ref('')
const notice = ref('')
const deadline = ref(0)
const now = ref(0)
let cooldownTimer: number | null = null

const remaining = computed(() => secondsRemaining(deadline.value, now.value))
const isEmailAction = computed(() => mode.value !== 'login')

// Isolated in-memory recovery client so an expired link cannot modify a
// different session already signed in on this browser.
const recoveryStatus = ref<'checking' | 'ready' | 'invalid' | 'done'>('checking')
const recoveryEmail = ref('')
let recoveryClient: SupabaseClient | null = null

function safeNext(): string {
  const next = typeof route.query.next === 'string' ? route.query.next : '/'
  return next.startsWith('/') && !next.startsWith('//') ? next : '/'
}

function stopTimer() {
  if (cooldownTimer !== null) {
    window.clearInterval(cooldownTimer)
    cooldownTimer = null
  }
}

function startCooldown() {
  const start = Date.now()
  now.value = start
  deadline.value = start + cooldownMs
  stopTimer()
  cooldownTimer = window.setInterval(() => {
    now.value = Date.now()
    if (now.value >= deadline.value) stopTimer()
  }, 1000)
}

function switchMode(next: Mode) {
  if (busy.value) return
  mode.value = next
  password.value = ''
  confirmation.value = ''
  error.value = ''
  notice.value = ''
}

watch(
  () => route.query.mode,
  value => {
    if (isResetRoute.value || busy.value) return
    if (value === 'signup' || value === 'forgot' || value === 'resend' || value === 'login') {
      switchMode(value)
    }
  },
)

watch(
  () => authState.user,
  user => {
    if (user && !isResetRoute.value) {
      router.replace(safeNext())
    }
  },
  { immediate: true },
)

async function openRecoverySession() {
  const tokens = recoveryTokens(window.location.hash)
  window.history.replaceState(window.history.state, '', window.location.pathname)
  if (!tokens || !isSupabaseConfigured) {
    recoveryStatus.value = 'invalid'
    return
  }
  try {
    const client = createClient(SUPABASE_URL, SUPABASE_ANON_KEY, {
      auth: {
        persistSession: false,
        autoRefreshToken: false,
        detectSessionInUrl: false,
        storageKey: 'campusai-recovery',
      },
    })
    const { data, error: sessionError } = await client.auth.setSession(tokens)
    if (sessionError || !data.session || !data.user?.email) {
      recoveryStatus.value = 'invalid'
      return
    }
    recoveryClient = client
    recoveryEmail.value = data.user.email
    recoveryStatus.value = 'ready'
  } catch {
    recoveryStatus.value = 'invalid'
  }
}

onMounted(() => {
  if (isResetRoute.value) {
    void openRecoverySession()
  }
})

onUnmounted(() => {
  stopTimer()
  recoveryClient = null
})

async function handleAuthSubmit() {
  if (busy.value || (isEmailAction.value && Date.now() < deadline.value)) return
  if (!isSupabaseConfigured) {
    error.value = 'Set VITE_SUPABASE_URL and VITE_SUPABASE_ANON_KEY to connect authentication.'
    return
  }
  error.value = ''
  notice.value = ''

  const address = normalizeEmail(email.value)
  if (!address) {
    error.value = 'Enter your email address.'
    return
  }
  if (mode.value === 'signup') {
    const issue = validateNewPassword(password.value, confirmation.value)
    if (issue) {
      error.value = issue
      return
    }
  } else if (mode.value === 'login' && !password.value) {
    error.value = 'Enter your password.'
    return
  }

  busy.value = true
  try {
    await initAuth()
    const supabase = getSupabase()
    if (mode.value === 'login') {
      const { error: signInError } = await supabase.auth.signInWithPassword({
        email: address,
        password: password.value,
      })
      if (signInError) throw signInError
      router.replace(safeNext())
      return
    }

    startCooldown()
    const emailRedirectTo = new URL('/auth', window.location.origin).href

    if (mode.value === 'signup') {
      const { data, error: signUpError } = await supabase.auth.signUp({
        email: address,
        password: password.value,
        options: { emailRedirectTo },
      })
      if (signUpError && !isPrivateAccountError(signUpError)) throw signUpError
      if (data?.session) {
        router.replace(safeNext())
        return
      }
      notice.value = signupMessage
    } else if (mode.value === 'forgot') {
      const { error: resetError } = await supabase.auth.resetPasswordForEmail(address, {
        redirectTo: new URL('/auth/reset-password', window.location.origin).href,
      })
      if (resetError && !isPrivateAccountError(resetError)) throw resetError
      notice.value = resetMessage
    } else {
      const { error: resendError } = await supabase.auth.resend({
        type: 'signup',
        email: address,
        options: { emailRedirectTo },
      })
      if (resendError && !isPrivateAccountError(resendError)) throw resendError
      notice.value = resendMessage
    }

    password.value = ''
    confirmation.value = ''
  } catch (err) {
    error.value = authError(err)
  } finally {
    busy.value = false
  }
}

async function handleRecoverySubmit() {
  if (recoveryStatus.value !== 'ready' || !recoveryClient || busy.value) return
  const issue = validateNewPassword(password.value, confirmation.value)
  if (issue) {
    error.value = issue
    return
  }
  busy.value = true
  error.value = ''
  try {
    const { error: updateError } = await recoveryClient.auth.updateUser({ password: password.value })
    if (updateError) throw updateError
    password.value = ''
    confirmation.value = ''
    recoveryStatus.value = 'done'
    try {
      await recoveryClient.auth.signOut({ scope: 'local' })
    } catch {
      // Isolated session is never persisted.
    }
    recoveryClient = null
  } catch (err) {
    error.value = authError(err)
  } finally {
    busy.value = false
  }
}

const currentHeader = computed(() => {
  if (isResetRoute.value) {
    return {
      badge: 'Recovery callback',
      title: 'Choose a new password',
      description: 'Set a unique password for your CampusAI account.',
    }
  }
  return modeCopy[mode.value]
})
</script>

<template>
  <PublicLayout compact>
    <div class="auth-wrap">
      <section class="auth-panel" aria-labelledby="auth-heading">
        <Badge theme="gray" variant="subtle" :label="currentHeader.badge" />
        <h1 id="auth-heading" class="auth-title">{{ currentHeader.title }}</h1>
        <p class="auth-description">{{ currentHeader.description }}</p>

        <Alert
          v-if="!isSupabaseConfigured"
          class="mt-4"
          theme="amber"
          title="Authentication not configured"
          description="Set VITE_SUPABASE_URL and VITE_SUPABASE_ANON_KEY in apps/web-vue/.env.local to connect your account."
        />

        <!-- Password recovery callback flow -->
        <template v-if="isResetRoute">
          <div v-if="recoveryStatus === 'checking'" class="mt-6 text-sm text-[var(--ink-gray-6)]" role="status">
            Checking recovery link…
          </div>

          <Alert
            v-else-if="recoveryStatus === 'invalid'"
            class="mt-5"
            theme="red"
            title="Recovery link unavailable"
            description="This recovery link is invalid or expired. Return to sign in and request a new password reset email."
          />

          <Alert
            v-else-if="recoveryStatus === 'done'"
            class="mt-5"
            theme="green"
            title="Password updated"
            description="Your password has been updated. You can now sign in with your new password."
          />

          <form
            v-else
            class="mt-6 space-y-4"
            :aria-busy="busy"
            @submit.prevent="handleRecoverySubmit"
          >
            <p class="recovery-target">
              Resetting password for <strong>{{ recoveryEmail }}</strong>
            </p>
            <Password
              id="new-password"
              v-model="password"
              label="New password"
              size="md"
              variant="subtle"
              placeholder="At least 12 characters"
              description="Use at least 12 characters. A unique passphrase works well."
              :disabled="busy"
            />
            <Password
              id="confirm-new-password"
              v-model="confirmation"
              label="Confirm password"
              size="md"
              variant="subtle"
              placeholder="Re-enter your password"
              :disabled="busy"
            />
            <Alert v-if="error" theme="red" title="Could not update password" :description="error" />
            <Button
              type="submit"
              variant="solid"
              size="md"
              class="w-full"
              :loading="busy"
              label="Update password"
            />
          </form>

          <div class="auth-links">
            <RouterLink to="/auth" class="auth-link">Back to sign in</RouterLink>
            <RouterLink to="/engineering-lab" class="auth-link">Engineering Lab</RouterLink>
          </div>
        </template>

        <!-- Sign in / register / reset request / resend confirmation flow -->
        <template v-else>
          <form class="mt-6 space-y-4" :aria-busy="busy" @submit.prevent="handleAuthSubmit">
            <TextInput
              id="auth-email"
              v-model="email"
              type="email"
              size="md"
              variant="subtle"
              label="Email"
              placeholder="you@university.edu"
              :disabled="busy || !isSupabaseConfigured"
            />

            <Password
              v-if="mode === 'login' || mode === 'signup'"
              :key="mode"
              id="auth-password"
              v-model="password"
              size="md"
              variant="subtle"
              label="Password"
              :placeholder="mode === 'signup' ? 'At least 12 characters' : 'Your password'"
              :description="mode === 'signup' ? 'Use at least 12 characters (max 72 UTF-8 bytes).' : undefined"
              :disabled="busy || !isSupabaseConfigured"
            />

            <Password
              v-if="mode === 'signup'"
              id="auth-confirmation"
              v-model="confirmation"
              size="md"
              variant="subtle"
              label="Confirm password"
              placeholder="Re-enter your password"
              :disabled="busy || !isSupabaseConfigured"
            />

            <Alert v-if="error" theme="red" title="Request failed" :description="error" />
            <Alert v-if="notice" theme="green" title="Check your email" :description="notice" />

            <Button
              type="submit"
              variant="solid"
              size="md"
              class="w-full"
              :loading="busy"
              :disabled="!isSupabaseConfigured || (isEmailAction && remaining > 0)"
              :label="isEmailAction && remaining > 0 ? `Try again in ${remaining}s` : modeCopy[mode].action"
            />
          </form>

          <div class="auth-links">
            <button
              v-if="mode !== 'login'"
              type="button"
              class="auth-link"
              :disabled="busy"
              @click="switchMode('login')"
            >
              Back to sign in
            </button>
            <button
              v-if="mode === 'login'"
              type="button"
              class="auth-link"
              :disabled="busy"
              @click="switchMode('signup')"
            >
              Need an account? Create one
            </button>
            <button
              v-if="mode !== 'forgot'"
              type="button"
              class="auth-link"
              :disabled="busy"
              @click="switchMode('forgot')"
            >
              Forgot password?
            </button>
            <button
              v-if="mode !== 'resend'"
              type="button"
              class="auth-link"
              :disabled="busy"
              @click="switchMode('resend')"
            >
              Resend confirmation email
            </button>
          </div>
        </template>
      </section>

      <aside class="auth-aside" aria-label="Account privacy and lab access">
        <h2 class="aside-title">Private by default</h2>
        <p class="aside-body">
          Courses, uploaded PDFs, saved chats, and quiz history are isolated per account. Responses
          for sign-up, reset, and confirmation requests stay consistent so account existence is not
          exposed.
        </p>
        <div class="aside-divider" />
        <h3 class="aside-subtitle">Just evaluating CampusAI?</h3>
        <p class="aside-body">
          Explore retrieval benchmarks, vector scaling reports, and reliability traces without
          creating an account.
        </p>
        <RouterLink to="/engineering-lab" class="aside-link">Open Engineering Lab →</RouterLink>
      </aside>
    </div>
  </PublicLayout>
</template>

<style scoped>
.auth-wrap {
  width: 100%;
  max-width: 880px;
  margin: 0 auto;
  padding: 0 24px;
  display: grid;
  grid-template-columns: minmax(0, 1.15fr) minmax(0, 0.85fr);
  gap: 40px;
  align-items: start;
}

.auth-panel {
  border: 1px solid var(--outline-gray-1);
  border-radius: 12px;
  background: var(--surface-base);
  padding: 32px;
}

.auth-title {
  margin: 14px 0 0;
  font-size: 26px;
  font-weight: 660;
  letter-spacing: -0.025em;
  color: var(--ink-gray-9);
}

.auth-description {
  margin: 8px 0 0;
  font-size: 14.5px;
  line-height: 1.55;
  color: var(--ink-gray-6);
}

.recovery-target {
  margin: 0;
  font-size: 13.5px;
  color: var(--ink-gray-7);
  word-break: break-all;
}

.auth-links {
  display: flex;
  flex-direction: column;
  align-items: flex-start;
  gap: 10px;
  margin-top: 22px;
  padding-top: 18px;
  border-top: 1px solid var(--outline-gray-1);
}

.auth-link {
  padding: 0;
  border: 0;
  background: transparent;
  color: var(--ink-gray-7);
  font-size: 13.5px;
  font-weight: 500;
  text-decoration: underline;
  text-underline-offset: 3px;
  cursor: pointer;
}

.auth-link:hover {
  color: var(--ink-gray-9);
}

.auth-link:disabled {
  opacity: 0.5;
  cursor: not-allowed;
}

.auth-aside {
  padding-top: 20px;
}

.aside-title {
  margin: 0;
  font-size: 15px;
  font-weight: 620;
  color: var(--ink-gray-9);
}

.aside-subtitle {
  margin: 0;
  font-size: 14px;
  font-weight: 620;
  color: var(--ink-gray-9);
}

.aside-body {
  margin: 8px 0 0;
  font-size: 13.5px;
  line-height: 1.6;
  color: var(--ink-gray-6);
}

.aside-divider {
  height: 1px;
  margin: 22px 0;
  background: var(--outline-gray-1);
}

.aside-link {
  display: inline-block;
  margin-top: 12px;
  font-size: 13.5px;
  font-weight: 550;
  color: var(--ink-gray-9);
  text-decoration: underline;
  text-underline-offset: 3px;
}

@media (max-width: 780px) {
  .auth-wrap {
    padding: 0 16px;
    grid-template-columns: minmax(0, 1fr);
    gap: 28px;
  }

  .auth-panel {
    padding: 24px 20px;
  }

  .auth-aside {
    padding-top: 0;
  }
}
</style>
