import { onBeforeUnmount } from 'vue'
import { authState } from '@/stores/auth'

// The workspace remounts on course or account change. Abort even when fetch has already sent a write.
export function usePractice(owner: string) {
  const controller = new AbortController()
  onBeforeUnmount(() => controller.abort())
  const active = () => !controller.signal.aborted && authState.user?.id === owner
  function token() {
    if (!active() || !authState.accessToken) throw new Error('Your session changed. Sign in again.')
    return authState.accessToken
  }
  return { signal: controller.signal, active, token }
}

export function practiceError(error: unknown) {
  if (error instanceof TypeError) return 'Connection interrupted. Check your network.'
  return error instanceof Error ? error.message : 'Could not complete the request.'
}
