import { reactive } from 'vue'
import type { Session, User } from '@supabase/supabase-js'
import { isSupabaseConfigured } from '@/lib/env'
import { getSupabase } from '@/lib/supabase'
import { clearCoursesState } from '@/stores/courses'

type AuthState = {
  ready: boolean
  configured: boolean
  session: Session | null
  user: User | null
  accessToken: string
  error: string
}

export const authState = reactive<AuthState>({
  ready: false,
  configured: isSupabaseConfigured,
  session: null,
  user: null,
  accessToken: '',
  error: '',
})

let initPromise: Promise<void> | null = null
let activeOwnerId = ''
let unsubscribe: (() => void) | null = null

function applySession(session: Session | null) {
  const nextOwner = session?.user?.id || ''
  if (activeOwnerId !== nextOwner) {
    // Always drop cached user-scoped course data and in-flight requests on account change or sign-out.
    clearCoursesState()
    activeOwnerId = nextOwner
  }
  authState.session = session
  authState.user = session?.user ?? null
  authState.accessToken = session?.access_token ?? ''
  authState.error = ''
}

export function initAuth(): Promise<void> {
  if (initPromise) return initPromise
  initPromise = (async () => {
    if (!isSupabaseConfigured) {
      authState.ready = true
      return
    }
    try {
      const supabase = getSupabase()
      const { data: { subscription } } = supabase.auth.onAuthStateChange((_event, session) => {
        // Defer state transitions out of the Supabase auth callback.
        window.setTimeout(() => applySession(session), 0)
      })
      unsubscribe = () => subscription.unsubscribe()
      const { data, error } = await supabase.auth.getSession()
      if (error) {
        authState.error = 'Could not check your session. Please refresh.'
      } else {
        applySession(data.session)
      }
    } catch {
      authState.error = 'Authentication service is unavailable.'
    } finally {
      authState.ready = true
    }
  })()
  return initPromise
}

export async function signOut(): Promise<boolean> {
  if (!isSupabaseConfigured) {
    applySession(null)
    return true
  }
  const { error } = await getSupabase().auth.signOut()
  if (error) {
    authState.error = 'Could not sign out. Please try again.'
    return false
  }
  applySession(null)
  return true
}

export function disposeAuth() {
  unsubscribe?.()
  unsubscribe = null
}
