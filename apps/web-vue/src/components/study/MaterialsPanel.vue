<script setup lang="ts">
import { nextTick, onBeforeUnmount, ref } from 'vue'
import { Alert, Badge, Button, Dialog } from 'frappe-ui'
import { FileText, RefreshCw, Trash2, UploadCloud, X } from '@lucide/vue'
import { deleteDocument, getDocuments, uploadDocument, type DocumentItem } from '@/lib/api'
import { pendingDocument, pollDelay, validatePdf } from '@/lib/study'
import { authState } from '@/stores/auth'
import { courseLoader } from '@/stores/courses'

const { courseId, owner } = defineProps<{ courseId: string; owner: string }>()
const docs = defineModel<DocumentItem[]>({ required: true })
const emit = defineEmits<{ close: []; deleted: [] }>()
const input = ref<HTMLInputElement>()
defineExpose({ choosePdf: () => input.value?.click() })
const selected = ref<File>()
const dragging = ref(false)
const busy = ref(false)
const refreshing = ref(false)
const error = ref('')
const refreshError = ref('')
const removing = ref<DocumentItem>()
const confirmOpen = ref(false)
const lifetime = new AbortController()
let request: AbortController | undefined
let timer: number | undefined
let attempts = 0

function active() {
  return !lifetime.signal.aborted && authState.user?.id === owner
}

function pause() {
  window.clearTimeout(timer)
  request?.abort()
  refreshing.value = false
}

async function schedule() {
  // A v-model write reaches this panel through the parent on the next render.
  await nextTick()
  window.clearTimeout(timer)
  const delay = pollDelay(docs.value, attempts)
  if (delay && active() && !document.hidden && navigator.onLine && !busy.value) {
    timer = window.setTimeout(refresh, delay)
  }
}

async function refresh() {
  if (busy.value || refreshing.value || !active()) return
  window.clearTimeout(timer)
  const current = new AbortController()
  request = current
  refreshing.value = true
  try {
    const result = await getDocuments(courseId, current.signal, authState.accessToken)
    if (!current.signal.aborted && active()) {
      docs.value = result
      refreshError.value = ''
    }
  } catch {
    if (!current.signal.aborted) refreshError.value = 'Could not refresh files. Check your connection and refresh.'
  } finally {
    if (!current.signal.aborted) {
      refreshing.value = false
      attempts++
      schedule()
    }
  }
}

function resume() {
  if (document.hidden || !navigator.onLine) window.clearTimeout(timer)
  else if (docs.value.some(pendingDocument) || refreshError.value) void refresh()
}

document.addEventListener('visibilitychange', resume)
window.addEventListener('online', resume)
window.addEventListener('offline', resume)
schedule()
onBeforeUnmount(() => {
  lifetime.abort()
  pause()
  document.removeEventListener('visibilitychange', resume)
  window.removeEventListener('online', resume)
  window.removeEventListener('offline', resume)
})

function choose(files: FileList | null) {
  dragging.value = false
  if (!files?.length || busy.value) return
  removing.value = undefined
  error.value = validatePdf(Array.from(files))
  selected.value = error.value ? undefined : files[0]
  if (input.value) input.value.value = ''
}

async function changeDocument(remove?: DocumentItem) {
  const file = selected.value
  if (!active() || busy.value || (!remove && !file)) return
  pause()
  busy.value = true
  error.value = ''
  try {
    if (remove) {
      await deleteDocument(remove.id, authState.accessToken, lifetime.signal)
      if (!active()) return
      docs.value = docs.value.filter(doc => doc.id !== remove.id)
      emit('deleted')
    } else if (file) {
      const result = await uploadDocument(courseId, file, authState.accessToken, lifetime.signal)
      if (!active()) return
      if (result.course_id !== courseId || !result.document_id) throw new Error('Refresh to check the upload.')
      selected.value = undefined
      docs.value = [{
        id: result.document_id, course_id: courseId, filename: file.name,
        status: result.status, page_count: 0, created_at: '',
      }, ...docs.value.filter(doc => doc.id !== result.document_id)]
    }
    courseLoader.clear()
    attempts = 0
    refreshError.value = ''
  } catch (err) {
    error.value = err instanceof Error && !(err instanceof TypeError)
      ? err.message : 'Connection lost. Refresh files to check the result before retrying.'
  } finally {
    busy.value = false
    confirmOpen.value = false
    removing.value = undefined
    schedule()
  }
}
</script>

<template>
  <aside aria-label="Course materials" class="materials">
    <header class="flex items-center gap-1">
      <h2 class="flex-1 font-semibold">Course materials</h2>
      <Button variant="ghost" aria-label="Refresh files" :disabled="busy" :loading="refreshing" @click="refresh">
        <template #icon><RefreshCw :size="14" /></template>
      </Button>
      <Button variant="ghost" aria-label="Close materials" @click="emit('close')">
        <template #icon><X :size="15" /></template>
      </Button>
    </header>
    <input ref="input" type="file" accept=".pdf,application/pdf" hidden @change="choose(input?.files ?? null)" />
    <button type="button" class="drop" :class="{ dragging }" :disabled="busy"
      @click="input?.click()" @dragover.prevent="dragging = true" @dragleave="dragging = false"
      @drop.prevent="choose($event.dataTransfer?.files ?? null)">
      <UploadCloud :size="21" aria-hidden="true" />
      <strong>{{ selected?.name || 'Choose a PDF' }}</strong>
      <span>{{ selected ? 'Choose a different file' : 'or drop a PDF here' }}</span>
    </button>
    <Button v-if="selected" class="mt-2 w-full" variant="solid" label="Upload PDF"
      :loading="busy && !removing" :disabled="busy" @click="changeDocument()" />
    <p v-if="error" role="alert" class="mt-2 text-sm text-[var(--ink-red-6)]">{{ error }}</p>
    <Alert v-if="refreshError" class="mt-2" theme="amber" :title="refreshError" />
    <p class="my-3 text-xs text-[var(--muted)]">Use course files you have permission to share. Avoid confidential material.</p>
    <ul aria-live="polite">
      <li v-for="doc in docs" :key="doc.id" class="file-row">
        <FileText :size="16" class="mt-1 shrink-0 text-[var(--muted)]" aria-hidden="true" />
        <div class="min-w-0 flex-1">
          <p class="mb-1 font-medium">{{ doc.filename }}</p>
          <Badge :theme="doc.status === 'ready' ? 'green' : doc.status === 'failed' ? 'red' : 'gray'"
            :label="doc.status.charAt(0).toUpperCase() + doc.status.slice(1)" />
          <span v-if="doc.status === 'ready'" class="ml-2 text-xs text-[var(--muted)]">{{ doc.page_count }} {{ doc.page_count === 1 ? 'page' : 'pages' }}</span>
          <p v-if="doc.status === 'failed'" class="mt-1 text-xs text-[var(--muted)]">Processing failed. Choose a readable PDF and upload it again.</p>
        </div>
        <Button variant="ghost" :aria-label="'Delete ' + doc.filename" :disabled="busy || pendingDocument(doc)"
          @click="removing = doc; confirmOpen = true">
          <template #icon><Trash2 :size="14" /></template>
        </Button>
      </li>
    </ul>
    <Dialog v-model:open="confirmOpen" title="Delete document?" :dismissible="!busy" :show-close-button="!busy">
      <p class="break-words">Remove {{ removing?.filename }} and its indexed passages? This clears the current chat from view. Past saved answers remain until you delete their chats.</p>
      <template #actions>
        <Button label="Cancel" :disabled="busy" @click="confirmOpen = false; removing = undefined" />
        <Button label="Delete document" theme="red" variant="solid" :loading="busy" @click="changeDocument(removing)" />
      </template>
    </Dialog>
  </aside>
</template>

<style scoped>
.materials { padding: 16px; overflow: auto; overflow-wrap: anywhere; }
.drop {
  margin-top: 14px;
  padding: 20px 8px;
  width: 100%;
  border: 1px dashed var(--outline-gray-3);
  border-radius: 9px;
  display: grid;
  justify-items: center;
  gap: 4px;
  font-size: 13px;
  color: var(--muted);
  background: var(--surface-gray-1);
}
.drop strong { color: var(--ink-gray-9); font-weight: 550; }
.drop:hover, .dragging { border-color: var(--ink-blue-6); background: var(--surface-gray-2); }
.file-row { display: flex; gap: 8px; padding: 13px 0; border-top: 1px solid var(--line); font-size: 13px; }
</style>
