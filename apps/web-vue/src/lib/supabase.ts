import { createClient, type SupabaseClient } from '@supabase/supabase-js'
import { isSupabaseConfigured, SUPABASE_ANON_KEY, SUPABASE_URL } from './env'
import { shouldDetectSessionInUrl } from './auth-flow.mjs'

// Keep implicit flow for parity with existing Supabase recovery/confirmation links.
// Guard creation so public anonymous Engineering Lab routes render even in zero-env previews.
let client: SupabaseClient | null = null

export function getSupabase(): SupabaseClient {
  if (!isSupabaseConfigured) {
    throw new Error('Supabase environment variables (VITE_SUPABASE_URL, VITE_SUPABASE_ANON_KEY) are not configured.')
  }
  if (!client) {
    client = createClient(SUPABASE_URL, SUPABASE_ANON_KEY, {
      auth: {
        flowType: 'implicit',
        // Only confirmation belongs to the persistent client. Recovery uses an isolated client.
        detectSessionInUrl: typeof window !== 'undefined'
          && shouldDetectSessionInUrl(window.location.pathname, window.location.hash),
      },
    })
  }
  return client
}
