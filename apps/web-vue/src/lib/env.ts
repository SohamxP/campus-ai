export const SUPABASE_URL = import.meta.env.VITE_SUPABASE_URL?.trim() || ''
export const SUPABASE_ANON_KEY = import.meta.env.VITE_SUPABASE_ANON_KEY?.trim() || ''
export const AI_API_URL = (import.meta.env.VITE_AI_API_URL?.trim() || 'http://127.0.0.1:8001').replace(/\/$/, '')

export const isSupabaseConfigured = Boolean(SUPABASE_URL && SUPABASE_ANON_KEY)
