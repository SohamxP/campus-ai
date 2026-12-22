<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Alert, Badge, Button, TextInput } from 'frappe-ui'
import AppShell from '@/components/AppShell.vue'
import { authState, initAuth } from '@/stores/auth'
import { isSupabaseConfigured } from '@/lib/env'
import { getSupabase } from '@/lib/supabase'
import { authError, normalizeEmail, recoveryTokens } from '@/lib/auth-flow.mjs'

const route = useRoute()
const router = useRouter()

const email = ref('')
const password = ref('')
const busy = ref(false)
const error = ref('')
const notice = ref('')

const isResetRoute = computed(() => Boolean(route.meta.resetMode))
const hasRecoveryFragment = computed(() => Boolean(recoveryTokens(window.location.hash)))

function safeNext(): string {
  const next = typeof route.query.next === 'string' ? route.query.next : '/'
  return next.startsWith('/') && !next.startsWith('//') ? next : '/'
}

watch(
  () => authState.user,
  user => {
    if (user && !isResetRoute.value) {
      router.replace(safeNext())
    }
  },
  { immediate: true },
)

async function handleSignIn() {
  if (!isSupabaseConfigured || busy.value) return
  error.value = ''
  notice.value = ''
  const normalized = normalizeEmail(email.value)
  if (!normalized || !password.value) {
    error.value = 'Enter your email and password.'
    return
  }
  busy.value = true
  try {
    await initAuth()
    const { error: signInError } = await getSupabase().auth.signInWithPassword({
      email: normalized,
      password: password.value,
    })
    if (signInError) {
      error.value = authError(signInError)
      return
    }
    router.replace(safeNext())
  } catch {
    error.value = 'Could not reach authentication service.'
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <AppShell :breadcrumb="isResetRoute ? 'Reset password' : 'Sign in'">
    <section class="mx-auto max-w-md rounded-xl border border-[var(--outline-gray-1)] bg-[var(--surface-base)] p-6">
      <Badge theme="gray" variant="subtle" :label="isResetRoute ? 'Recovery callback' : 'Authentication'" />
      <h1 class="mt-3 text-2xl font-semibold tracking-tight text-[var(--ink-gray-9)]">
        {{ isResetRoute ? 'Reset your password' : 'Sign in to CampusAI' }}
      </h1>
      <p class="mt-1 text-sm text-[var(--ink-gray-6)]">
        {{
          isResetRoute
            ? 'Password recovery callback route verified. Full reset flow arrives in Milestone 3.'
            : 'Use your existing CampusAI account to access your courses.'
        }}
      </p>

      <Alert
        v-if="!isSupabaseConfigured"
        class="mt-4"
        theme="amber"
        title="Supabase not configured"
        description="Set VITE_SUPABASE_URL and VITE_SUPABASE_ANON_KEY in apps/web-vue/.env.local to sign in."
      />

      <Alert
        v-if="isResetRoute && !hasRecoveryFragment"
        class="mt-4"
        theme="blue"
        title="Recovery link required"
        description="Open the password reset link from your email to continue."
      />

      <Alert v-if="error" class="mt-4" theme="red" title="Sign in failed" :description="error" />
      <Alert v-if="notice" class="mt-4" theme="green" :title="notice" />

      <form v-if="!isResetRoute" class="mt-5 space-y-4" @submit.prevent="handleSignIn">
        <div>
          <label for="auth-email" class="mb-1.5 block text-xs font-medium text-[var(--ink-gray-7)]">
            Email
          </label>
          <TextInput
            id="auth-email"
            v-model="email"
            type="email"
            autocomplete="email"
            placeholder="you@university.edu"
            :disabled="busy || !isSupabaseConfigured"
          />
        </div>
        <div>
          <label for="auth-password" class="mb-1.5 block text-xs font-medium text-[var(--ink-gray-7)]">
            Password
          </label>
          <TextInput
            id="auth-password"
            v-model="password"
            type="password"
            autocomplete="current-password"
            placeholder="Your password"
            :disabled="busy || !isSupabaseConfigured"
          />
        </div>
        <Button
          type="submit"
          variant="solid"
          class="w-full"
          :loading="busy"
          :disabled="!isSupabaseConfigured"
          label="Sign in"
        />
      </form>

      <div class="mt-5 flex items-center justify-between border-t border-[var(--outline-gray-1)] pt-4 text-xs text-[var(--ink-gray-6)]">
        <Button variant="ghost" label="Engineering Lab" @click="router.push('/engineering-lab')" />
        <Button variant="ghost" label="Overview" @click="router.push('/welcome')" />
      </div>
    </section>
  </AppShell>
</template>
