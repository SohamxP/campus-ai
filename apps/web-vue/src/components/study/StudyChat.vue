<script setup lang="ts">
import { computed, nextTick, onBeforeUnmount, ref, shallowRef } from 'vue'
import { Alert, Button, Dialog, Select, Skeleton, Textarea } from 'frappe-ui'
import { ArrowUp, BookOpen, History, MessageSquarePlus, Square, Trash2 } from '@lucide/vue'
import {
  createSavedChat, deleteSavedChat, listSavedChats, loadSavedChat, streamConversation,
  type ConversationReply, type SavedChat,
} from '@/lib/api'
import { validateReply } from '@/lib/study'
import { authState } from '@/stores/auth'
import StudyAnswer from './StudyAnswer.vue'

const props = defineProps<{
  courseId: string; owner: string; ready: number; processing: boolean; empty: boolean; loading: boolean
}>()
defineEmits<{ materials: [] }>()
const turns = shallowRef<ConversationReply[]>([])
const current = ref<SavedChat>()
const chats = ref<SavedChat[]>([])
const historyOpen = ref(false)
const historyLoading = ref(false)
const historyError = ref('')
const managing = ref(false)
const error = ref('')
const draft = ref('')
const mode = ref<'auto' | 'standalone' | 'followup'>('auto')
const modes = [
  { label: 'Automatic', value: 'auto' }, { label: 'Follow-up', value: 'followup' },
  { label: 'New topic', value: 'standalone' },
]
const pending = ref('')
const partial = ref('')
const stage = ref('')
const log = ref<HTMLElement>()
const generating = computed(() => !!pending.value)
const busy = computed(() => generating.value || managing.value)
const needsReload = ref(false)
const full = computed(() => (current.value?.revision ?? 0) >= 50)
const disabled = computed(() => !props.ready || busy.value || needsReload.value || full.value)
const lifetime = new AbortController()
let stream: AbortController | undefined
let listing: AbortController | undefined
let frame = 0

function active() {
  return !lifetime.signal.aborted && authState.user?.id === props.owner
}

onBeforeUnmount(() => {
  lifetime.abort()
  stream?.abort()
  listing?.abort()
  cancelAnimationFrame(frame)
})

function scrollDown(force = false) {
  const el = log.value
  if (!el || (!force && el.scrollHeight - el.scrollTop - el.clientHeight > 80)) return
  nextTick(() => { el.scrollTop = el.scrollHeight })
}

function message(err: unknown) {
  if (err instanceof SyntaxError) return 'The answer stream contained an invalid event.'
  if (err instanceof TypeError) return 'The connection was interrupted. Check your network and try again.'
  return err instanceof Error ? err.message : 'Could not finish this request.'
}

async function listHistory() {
  if (!active() || historyLoading.value) return
  const request = new AbortController()
  listing = request
  historyLoading.value = true
  historyError.value = ''
  try {
    const result = await listSavedChats(props.courseId, props.owner, authState.accessToken, request.signal)
    if (active() && !request.signal.aborted) chats.value = result.conversations
  } catch (err) {
    if (active() && !request.signal.aborted) historyError.value = message(err)
  } finally {
    if (listing === request) historyLoading.value = false
  }
}
void listHistory()

function remember(chat: SavedChat) {
  chats.value = [chat, ...chats.value.filter(item => item.id !== chat.id)]
}

function switchChat(chat?: SavedChat, replies: ConversationReply[] = []) {
  current.value = chat
  turns.value = replies
  draft.value = ''
  error.value = ''
  needsReload.value = false
  mode.value = 'auto'
  historyOpen.value = false
  scrollDown(true)
}

type Change = { kind: 'new' | 'create' } | { kind: 'load' | 'delete'; chat: SavedChat }
const confirmation = ref<Change>()
const confirming = computed({
  get: () => !!confirmation.value,
  set: value => { if (!value) confirmation.value = undefined },
})

function requestChange(change: Change) {
  if (busy.value) return
  if (change.kind === 'delete' || change.kind === 'create' || (!current.value && turns.value.length) || draft.value.trim()) {
    historyOpen.value = false
    confirmation.value = change
  } else void changeChat(change)
}

async function changeChat(change: Change) {
  if (!active() || busy.value) return
  confirmation.value = undefined
  if (change.kind === 'new') return switchChat()
  managing.value = true
  error.value = ''
  const { courseId, owner } = props
  const { signal } = lifetime
  try {
    if (change.kind === 'load') {
      const chat = await loadSavedChat(courseId, owner, change.chat.id, authState.accessToken, signal)
      if (!active()) return
      if (chat.id !== change.chat.id || !Array.isArray(chat.turns)) throw new Error('Invalid conversation.')
      const { turns: replies, ...summary } = chat
      switchChat(summary, replies.map(turn => validateReply(turn)))
    } else if (change.kind === 'create') {
      const chat = await createSavedChat(courseId, owner, authState.accessToken, signal)
      if (!active()) return
      listing?.abort()
      remember(chat)
      switchChat(chat)
    } else if (change.kind === 'delete') {
      await deleteSavedChat(courseId, owner, change.chat.id, authState.accessToken, signal)
      if (!active()) return
      listing?.abort()
      chats.value = chats.value.filter(item => item.id !== change.chat.id)
      if (current.value?.id === change.chat.id) switchChat()
    }
  } catch (err) {
    if (active()) {
      historyOpen.value = false
      error.value = message(err)
    }
  } finally {
    managing.value = false
  }
}

async function send() {
  const question = draft.value.trim()
  if (!active() || disabled.value || !question || question.length > 2000) return
  const request = new AbortController()
  stream = request
  pending.value = question
  draft.value = ''
  error.value = ''
  stage.value = 'retrieving'
  scrollDown(true)
  let buffer = ''
  try {
    const reply = await streamConversation(props.courseId, question, turns.value, mode.value, props.owner,
      current.value, request.signal, text => {
        if (request.signal.aborted) return
        buffer = (buffer + text).slice(0, 16000)
        if (!frame) frame = requestAnimationFrame(() => {
          frame = 0
          if (!active() || request.signal.aborted) return
          partial.value = buffer
          scrollDown()
        })
      }, next => { stage.value = next }, authState.accessToken)
    if (!active()) return
    request.signal.throwIfAborted()
    turns.value = [...turns.value, reply].slice(current.value ? -50 : -20)
    if (current.value && reply.conversation) {
      current.value = reply.conversation
      remember(reply.conversation)
    }
    mode.value = 'auto'
    scrollDown()
  } catch (err) {
    if (!active()) return
    draft.value = question
    error.value = request.signal.aborted ? 'Generation stopped.' : message(err)
    needsReload.value = !!current.value
  } finally {
    cancelAnimationFrame(frame)
    frame = 0
    stream = undefined
    pending.value = ''
    partial.value = ''
    stage.value = ''
  }
}

function handleEnter(event: KeyboardEvent) {
  if (event.shiftKey || event.isComposing) return
  event.preventDefault()
  void send()
}
</script>

<template>
  <section class="chat" aria-label="Study conversation">
    <header class="chat-bar">
      <div class="min-w-0 flex-1">
        <h2 class="truncate font-semibold">{{ current?.title || 'Temporary chat' }}</h2>
        <p class="muted">{{ current ? 'Saved · ' + current.revision + '/50 turns' : 'In memory only' }}</p>
      </div>
      <Button variant="ghost" aria-label="New temporary chat" title="New temporary chat" :disabled="busy"
        @click="requestChange({ kind: 'new' })">
        <template #prefix><MessageSquarePlus :size="16" /></template>
        <span class="hidden sm:inline">New chat</span>
      </Button>
      <Button variant="outline" label="History" :disabled="busy" @click="historyOpen = true; listHistory()">
        <template #prefix><History :size="14" /></template>
      </Button>
    </header>
    <div ref="log" class="thread" tabindex="0" role="region" aria-label="Messages">
      <div v-if="loading" class="space-y-3" role="status" aria-label="Loading course materials">
        <Skeleton class="h-5 w-2/3 rounded" /><Skeleton class="h-5 w-1/2 rounded" />
      </div>
      <div v-else-if="!turns.length && !pending" class="welcome">
        <BookOpen :size="25" class="mb-3 text-[var(--ink-gray-6)]" aria-hidden="true" />
        <h3>{{ ready ? 'What would you like to understand?' : processing ? 'Preparing your materials' : empty ? 'Start with a course PDF' : 'No ready PDFs' }}</h3>
        <p>{{ ready ? 'Ask about your readings and open citations to check the original passages.'
          : processing ? 'You can ask questions as soon as a document is ready.'
          : 'Upload lecture slides, readings or notes to ask questions about this course.' }}</p>
        <Button v-if="!ready" class="mt-4" :label="empty ? 'Add a PDF' : 'View materials'" @click="$emit('materials')" />
        <div v-else class="mt-4 flex flex-wrap justify-center gap-2">
          <Button v-for="prompt in ['Summarize the key ideas', 'Explain a difficult concept']" :key="prompt"
            variant="outline" :label="prompt" @click="draft = prompt" />
        </div>
      </div>
      <article v-for="(turn, index) in turns" :key="index + ':' + turn.question" class="turn">
        <p class="question">{{ turn.question }}</p>
        <p class="speaker">CampusAI{{ turn.context_mode === 'followup' ? ' · Follow-up' : '' }}</p>
        <StudyAnswer :turn="turn" :course-id="courseId" :owner="owner" />
      </article>
      <article v-if="pending" class="turn">
        <p class="question">{{ pending }}</p>
        <p class="speaker" role="status">{{ stage === 'retrieving' ? 'Finding course material…' : 'Generating answer · citations pending' }}</p>
        <p class="whitespace-pre-wrap leading-6">{{ partial }}</p>
      </article>
    </div>
    <form class="composer" @submit.prevent="send">
      <div v-if="error" class="mb-2 text-xs text-[var(--ink-red-6)]" role="alert">
        {{ error }}
        <template v-if="needsReload && current">
          A completed answer may have been saved.
          <Button label="Reload saved chat" :disabled="busy" @click="changeChat({ kind: 'load', chat: current })" />
        </template>
      </div>
      <p v-if="full" class="muted mb-2">This chat is full. Start a new chat to continue.</p>
      <div class="input-box">
        <Textarea v-model="draft" :disabled="disabled" :rows="2" :maxlength="2000" aria-label="Question"
          :placeholder="ready ? 'Ask about your course…' : 'Waiting for a ready PDF…'" @keydown.enter="handleEnter" />
        <div class="input-actions">
          <Select v-if="turns.length" v-model="mode" :options="modes" aria-label="Question context" :disabled="busy" />
          <span v-else class="muted">{{ ready }} ready {{ ready === 1 ? 'PDF' : 'PDFs' }}</span>
          <Button v-if="generating" type="button" label="Stop" @click="stream?.abort()">
            <template #prefix><Square :size="12" /></template>
          </Button>
          <Button v-else type="submit" label="Send" variant="solid" :disabled="disabled || !draft.trim()">
            <template #suffix><ArrowUp :size="14" /></template>
          </Button>
        </div>
      </div>
      <p class="muted mt-2">Recent questions, answers and course excerpts may be sent to Google Gemini. Free-tier content may help improve Google products. Avoid confidential material.</p>
    </form>
    <Dialog v-model:open="historyOpen" title="Conversation history" size="md">
      <p class="mb-3 text-sm text-[var(--ink-gray-6)]">Temporary chats stay in memory. Saved chats persist across devices until deleted. Removing a document leaves past saved answers intact.</p>
      <Button label="Start saved chat" variant="solid" :disabled="busy" @click="requestChange({ kind: 'create' })" />
      <Skeleton v-if="historyLoading" class="mt-4 h-10 w-full rounded" />
      <div v-else-if="historyError" class="mt-3 space-y-2">
        <Alert title="History unavailable" :description="historyError" theme="amber" />
        <Button label="Retry" @click="listHistory" />
      </div>
      <p v-else-if="!chats.length" class="mt-4 text-sm">No saved chats yet.</p>
      <div v-for="chat in chats" v-else :key="chat.id" class="history-row">
        <button type="button" class="min-w-0 flex-1 break-words text-left text-sm hover:underline"
          :disabled="busy" @click="requestChange({ kind: 'load', chat })">
          {{ chat.title }} <small class="block text-[var(--ink-gray-6)]">{{ chat.revision }} {{ chat.revision === 1 ? 'turn' : 'turns' }}</small>
        </button>
        <Button variant="ghost" :aria-label="'Delete ' + chat.title" :disabled="busy" @click="requestChange({ kind: 'delete', chat })">
          <template #icon><Trash2 :size="15" /></template>
        </Button>
      </div>
    </Dialog>
    <Dialog v-model:open="confirming" :title="confirmation?.kind === 'delete' ? 'Delete saved chat?' : confirmation?.kind === 'create' ? 'Start saved chat?' : 'Switch conversations?'">
      <p v-if="confirmation?.kind === 'delete'" class="break-words">Permanently delete “{{ confirmation.chat.title }}” and its saved answers?</p>
      <p v-else>Switching clears the current draft and any temporary messages.
        <template v-if="confirmation?.kind === 'create'">New questions and answers will be saved across devices until you delete the chat.</template>
      </p>
      <template #actions>
        <Button label="Cancel" @click="confirming = false" />
        <Button :label="confirmation?.kind === 'delete' ? 'Delete chat' : 'Continue'" variant="solid"
          :theme="confirmation?.kind === 'delete' ? 'red' : 'gray'" @click="confirmation && changeChat(confirmation)" />
      </template>
    </Dialog>
  </section>
</template>

<style scoped>
.chat { display: flex; flex-direction: column; min-height: 0; overflow: hidden; }
.chat-bar, .history-row, .input-actions { display: flex; align-items: center; gap: 8px; }
.chat-bar { padding: 12px 16px; border-bottom: 1px solid var(--line); }
.muted { color: var(--muted); font-size: 12px; line-height: 1.4; }
.thread { overflow: auto; flex: 1; min-height: 0; padding: 18px; overflow-wrap: anywhere; }
.welcome { min-height: 100%; display: flex; flex-direction: column; justify-content: center; align-items: center; text-align: center; }
.welcome h3 { font-size: 19px; font-weight: 600; letter-spacing: -0.02em; }
.welcome p { margin-top: 6px; max-width: 44ch; color: var(--muted); }
.turn + .turn { margin-top: 24px; }
.question { width: fit-content; max-width: 90%; margin-left: auto; white-space: pre-wrap; padding: 9px 13px; background: var(--surface-gray-2); border-radius: 12px 12px 3px 12px; }
.speaker { font-weight: 600; margin: 15px 0 6px; font-size: 13px; }
.composer { padding: 10px 16px 14px; }
.input-box { padding: 6px 8px 8px; border: 1px solid var(--outline-gray-3); border-radius: 12px; }
.input-box:focus-within { border-color: var(--ink-gray-6); }
.input-box :deep(textarea) { border: none; background: transparent; resize: none; outline: none; box-shadow: none; }
.input-box :deep(textarea::placeholder) { color: var(--muted); }
.input-actions { justify-content: space-between; }
.history-row { padding: 12px 0; border-bottom: 1px solid var(--outline-gray-2); }
@media (max-width: 600px) {
  .thread, .chat-bar, .composer { padding: 12px; }
  .muted { font-size: 11.5px; }
}
</style>
