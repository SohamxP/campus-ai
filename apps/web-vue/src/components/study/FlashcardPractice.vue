<script setup lang="ts">
import { computed, nextTick, ref, watch } from 'vue'
import { Alert, Badge, Button, Progress, Skeleton, TabButtons } from 'frappe-ui'
import { ArrowLeft, ArrowRight, CheckCircle2, Layers, RefreshCw, RotateCw } from '@lucide/vue'
import {
  generateFlashcards, getDueFlashcards, getFlashcards, rateFlashcard,
  type DueFlashcard, type Flashcard, type ReviewRating,
} from '@/lib/api'
import { practiceError, usePractice } from './usePractice'

const props = defineProps<{ owner: string; courseId: string; ready: boolean }>()
const emit = defineEmits<{ changed: [] }>()
const { active, signal, token } = usePractice(props.owner)
const deck = ref<Flashcard[]>([])
const queue = ref<DueFlashcard[]>([])
const due = ref<number>()
const index = ref(0)
const flipped = ref(false)
const mode = ref('browse')
const review = computed(() => mode.value === 'review')
const card = computed(() => review.value ? queue.value[0] : deck.value[index.value])
const surface = ref<HTMLButtonElement>()
const loading = ref(false)
const generating = ref(false)
const refreshing = ref(false)
const saving = ref(false)
const deckError = ref('')
const queueError = ref('')
const ratingError = ref('')
const nextReview = ref('')
const ratings: { value: ReviewRating; label: string; hint: string }[] = [
  { value: 'again', label: 'Again', hint: 'Forgot' },
  { value: 'hard', label: 'Hard', hint: 'With effort' },
  { value: 'good', label: 'Good', hint: 'Remembered' },
  { value: 'easy', label: 'Easy', hint: 'Instant recall' },
]
const options = computed(() => [
  { value: 'browse', label: 'Browse', disabled: saving.value },
  { value: 'review', label: due.value == null ? 'Review' : 'Review · ' + due.value + ' due', disabled: generating.value },
])
let retry: { id: string; rating: ReviewRating } | undefined
let queueRequest = 0

watch(mode, () => {
  flipped.value = false
  if (review.value && !refreshing.value && !retry) void loadQueue()
})

async function loadQueue() {
  if (saving.value) return
  const attempt = ++queueRequest
  refreshing.value = true
  queueError.value = ''
  ratingError.value = ''
  try {
    const result = await getDueFlashcards(props.courseId, token(), signal)
    if (!active() || attempt !== queueRequest) return
    queue.value = result.cards
    due.value = result.due_count
    retry = undefined
    if (review.value) flipped.value = false
  } catch (err) {
    if (active() && attempt === queueRequest) {
      queueError.value = practiceError(err)
      due.value = undefined
    }
  } finally {
    if (attempt === queueRequest) refreshing.value = false
  }
}

async function loadDeck(generate = false) {
  if (loading.value || generating.value || (generate && !props.ready)) return
  generating.value = generate
  loading.value = !generate
  deckError.value = ''
  try {
    const result = generate
      ? await generateFlashcards(props.courseId, 5, token(), signal)
      : await getFlashcards(props.courseId, token(), signal)
    if (!active()) return
    deck.value = result
    index.value = 0
    if (!review.value) flipped.value = false
    if (generate) {
      emit('changed')
      void loadQueue()
    }
  } catch (err) {
    if (active()) deckError.value = practiceError(err)
  } finally {
    loading.value = false
    generating.value = false
  }
}

function move(position: number) {
  index.value = Math.max(0, Math.min(position, deck.value.length))
  flipped.value = false
  nextTick(() => surface.value?.focus())
}

async function rate(rating: ReviewRating) {
  const item = queue.value[0]
  if (!review.value || !item || !flipped.value || saving.value || refreshing.value) return
  saving.value = true
  ratingError.value = ''
  try {
    if (!retry || retry.rating !== rating) retry = { id: crypto.randomUUID(), rating }
    const state = await rateFlashcard(props.courseId, item, rating, retry.id, token(), signal)
    if (!active()) return
    if (state.version !== item.version + 1 || state.last_rating !== rating || !Number.isFinite(Date.parse(state.due_at))) {
      throw new Error('Refresh due cards to check the saved schedule.')
    }
    retry = undefined
    queue.value.shift()
    due.value = Math.max(0, (due.value ?? 1) - 1)
    nextReview.value = item.topic + ' · Next review ' + new Date(state.due_at).toLocaleString()
    flipped.value = false
    emit('changed')
  } catch (err) {
    if (active()) ratingError.value = practiceError(err)
  } finally {
    saving.value = false
    nextTick(() => surface.value?.focus())
  }
}

function shortcut(event: KeyboardEvent) {
  if (event.altKey || event.ctrlKey || event.metaKey || event.repeat || !card.value) return
  if (!review.value && ['ArrowLeft', 'ArrowRight'].includes(event.key)) {
    event.preventDefault()
    move(index.value + (event.key === 'ArrowLeft' ? -1 : 1))
  }
  if (review.value && flipped.value && /^[1-4]$/.test(event.key)) {
    event.preventDefault()
    void rate(ratings[Number(event.key) - 1].value)
  }
}

void loadDeck()
void loadQueue()
</script>

<template>
  <section class="practice" aria-label="Flashcards">
    <header class="practice-heading">
      <TabButtons v-model="mode" :options="options" />
      <Button v-if="review" variant="outline" label="Refresh due cards" :disabled="saving || refreshing" @click="loadQueue">
        <template #prefix><RefreshCw :size="14" /></template>
      </Button>
      <Button v-else label="Generate 5" variant="solid" :disabled="!ready || loading || generating"
        :loading="generating" loading-text="Generating…" @click="loadDeck(true)" />
    </header>
    <p v-if="ready && !review" class="caption mb-4">Generation sends course excerpts to Google Gemini. You can review saved material without AI requests.</p>
    <p v-else-if="!review" class="caption mb-3">Add a readable PDF to generate new cards.</p>
    <div v-if="review ? refreshing : loading || generating" role="status" class="space-y-4">
      {{ review ? 'Checking due cards…' : generating ? 'Generating flashcards…' : 'Loading flashcards…' }}
      <Skeleton class="h-56 w-full rounded-xl" />
    </div>
    <template v-else>
      <div v-if="review ? queueError : deckError" class="mb-4 space-y-2">
        <Alert theme="amber" :title="review ? queueError : deckError" />
        <Button v-if="!review" label="Reload cards" @click="loadDeck()" />
      </div>
      <div v-if="card && !(review && queueError)" class="deck" @keydown="shortcut">
        <div class="flex items-center justify-between gap-2">
          <Badge theme="blue" :label="card.topic" class="min-w-0" />
          <span class="caption shrink-0">{{ review ? due + ' due for review' : 'Card ' + (index + 1) + ' of ' + deck.length }}</span>
        </div>
        <Progress v-if="!review" :value="100 * (index + 1) / deck.length" size="sm" />
        <button ref="surface" type="button" class="card" :class="{ flipped }" :disabled="saving"
          :aria-pressed="flipped" @click="flipped = !flipped">
          <span class="caption">{{ flipped ? 'Answer' : 'Question' }}<template v-if="card.source_page"> · Page {{ card.source_page }}</template></span>
          <span aria-live="polite">{{ flipped ? card.back : card.front }}</span>
          <span class="caption flex items-center justify-center gap-2">
            <RotateCw :size="14" />{{ flipped ? 'Show question' : 'Reveal answer' }} · Space
          </span>
        </button>
        <div v-if="!review" class="flex items-center justify-between gap-2">
          <Button variant="outline" label="Previous" :disabled="index === 0" @click="move(index - 1)">
            <template #prefix><ArrowLeft :size="14" /></template>
          </Button>
          <span class="caption hidden sm:inline">← / → Navigate</span>
          <Button variant="solid" :label="index + 1 === deck.length ? 'Finish' : 'Next'" @click="move(index + 1)">
            <template #suffix><ArrowRight :size="14" /></template>
          </Button>
        </div>
        <div v-else-if="flipped" class="ratings">
          <div v-for="(rating, i) in ratings" :key="rating.value">
            <Button class="w-full" :label="(i + 1) + ' · ' + rating.label" :disabled="saving" @click="rate(rating.value)" />
            <p class="caption mt-1">{{ rating.hint }}</p>
          </div>
        </div>
        <p v-else class="caption text-center">Recall the answer, then reveal it and rate your recall with 1–4.</p>
        <Alert v-if="review && ratingError" theme="amber" title="Review not confirmed" :description="ratingError" />
      </div>
      <div v-else-if="review ? !queueError : !deckError" class="practice-state">
        <Layers v-if="!review && !deck.length" :size="26" />
        <CheckCircle2 v-else :size="26" />
        <h2 v-if="review">{{ due ? 'More cards are due' : 'You’re caught up' }}</h2>
        <h2 v-else>{{ deck.length ? 'Deck complete' : 'No flashcards yet' }}</h2>
        <p v-if="review" class="caption">{{ due ? 'Refresh to load the next batch.' : 'Refresh later to check for new reviews.' }}</p>
        <Button v-else-if="deck.length" label="Browse again" @click="move(0)" />
        <p v-else-if="ready" class="caption">Generate a deck from your course materials.</p>
      </div>
      <p v-if="review && nextReview" class="caption mt-4 text-center" role="status">{{ nextReview }}</p>
    </template>
  </section>
</template>

<style scoped>
.deck { max-width: 640px; margin: 0 auto; display: grid; gap: 14px; }
.card {
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: space-between;
  gap: 24px;
  min-height: clamp(205px, 37dvh, 370px);
  padding: 20px;
  border: 1px solid var(--line);
  background: var(--surface-gray-1);
  border-radius: 14px;
  font-size: clamp(18px, 2vw, 23px);
  line-height: 1.45;
  font-weight: 550;
  overflow-wrap: anywhere;
  min-width: 0;
  white-space: pre-wrap;
}
.flipped { background: var(--surface-gray-2); font-size: 17px; font-weight: 400; }
.ratings { display: grid; gap: 8px; grid-template-columns: repeat(auto-fit, minmax(100px, 1fr)); text-align: center; }
</style>
