<script setup lang="ts">
import { computed, nextTick, ref } from 'vue'
import { Alert, Badge, Button, Progress, Skeleton } from 'frappe-ui'
import { Check, CircleCheck, CircleX, ListChecks } from '@lucide/vue'
import {
  generateAdaptiveQuiz, generateQuiz, getQuiz, StudyRequestError, submitQuizAnswer,
  type AdaptivePlan, type QuizAnswerResult, type QuizQuestion,
} from '@/lib/api'
import { courseLoader } from '@/stores/courses'
import { practiceError, usePractice } from './usePractice'

const props = defineProps<{ owner: string; courseId: string; ready: boolean }>()
const emit = defineEmits<{ changed: [] }>()
const { active, signal, token } = usePractice(props.owner)
const panel = ref<HTMLElement>()
const questions = ref<QuizQuestion[]>([])
const answers = ref<QuizAnswerResult[]>([])
const plan = ref<AdaptivePlan>()
const selected = ref('')
const index = ref(0)
const question = computed(() => questions.value[index.value])
const result = ref<QuizAnswerResult>()
const pending = ref<'load' | 'standard' | 'adaptive' | 'grade'>()
const error = ref('')
const uncertain = ref(false)
const correct = computed(() => answers.value.filter(a => a.is_correct).length)
const missed = computed(() => [...new Set(answers.value.filter(a => !a.is_correct).map(a => a.topic))])

function resetQuestion() {
  result.value = undefined
  selected.value = ''
  error.value = ''
  uncertain.value = false
  nextTick(() => {
    if (panel.value) panel.value.scrollTop = 0
    panel.value?.querySelector<HTMLElement>('[data-question]')?.focus()
  })
}

async function load(kind: 'load' | 'standard' | 'adaptive') {
  if (pending.value || (kind !== 'load' && !props.ready)) return
  pending.value = kind
  error.value = ''
  try {
    let items: QuizQuestion[]
    let focus: AdaptivePlan | undefined
    if (kind === 'adaptive') {
      const response = await generateAdaptiveQuiz(props.courseId, 5, token(), signal)
      items = response.questions
      focus = response.plan
    } else {
      items = kind === 'standard' ? await generateQuiz(props.courseId, 5, token(), signal)
        : await getQuiz(props.courseId, token(), signal)
    }
    if (!active()) return
    questions.value = items
    plan.value = focus
    index.value = 0
    answers.value = []
    resetQuestion()
  } catch (err) {
    if (active()) error.value = practiceError(err)
  } finally {
    pending.value = undefined
  }
}

async function submit() {
  if (pending.value || !selected.value || result.value || uncertain.value || !question.value) return
  pending.value = 'grade'
  error.value = ''
  try {
    const grade = await submitQuizAnswer(question.value.id, selected.value, token(), signal)
    if (!active()) return
    answers.value.push(grade)
    result.value = grade
    nextTick(() => panel.value?.querySelector<HTMLElement>('[data-feedback]')?.focus())
  } catch (err) {
    if (!active()) return
    // A dropped response may follow a committed attempt. The answer endpoint has no replay key.
    uncertain.value = !(err instanceof StudyRequestError)
    error.value = uncertain.value
      ? 'Grade unconfirmed. Your attempt may have been recorded. Continue without counting it in this summary.'
      : practiceError(err)
  } finally {
    pending.value = undefined
    if (active() && (result.value || uncertain.value)) {
      courseLoader.clear()
      emit('changed')
    }
  }
}

function advance() {
  if (!result.value && !uncertain.value) return
  index.value++
  resetQuestion()
}

void load('load')
</script>

<template>
  <section ref="panel" class="practice" aria-label="Quiz">
    <header class="practice-heading">
      <h2>Quiz</h2>
      <div class="flex flex-wrap gap-2">
        <Button label="Generate 5" variant="outline" :disabled="!!pending || !ready" @click="load('standard')" />
        <Button label="Adaptive quiz" variant="solid" :disabled="!!pending || !ready" @click="load('adaptive')" />
      </div>
    </header>
    <p v-if="ready" class="caption mb-4">Generation sends course excerpts to Google Gemini. You can review saved material without AI requests.</p>
    <p v-else class="caption mb-4">Add a readable PDF before generating questions.</p>
    <div v-if="pending && pending !== 'grade'" class="space-y-4" role="status">
      {{ pending === 'load' ? 'Loading quiz…' : pending === 'adaptive' ? 'Preparing adaptive practice…' : 'Generating questions…' }}
      <Skeleton class="h-12 w-full rounded" />
      <Skeleton v-for="n in 4" :key="n" class="h-10 w-full rounded" />
    </div>
    <div v-else class="quiz-body">
      <div v-if="error && !uncertain" class="mb-4 space-y-2">
        <Alert theme="amber" :title="error" />
        <Button v-if="!questions.length" label="Reload quiz" @click="load('load')" />
      </div>
      <div v-if="!questions.length && !error" class="practice-state">
        <ListChecks :size="26" />
        <h2>No questions yet</h2>
        <p class="caption">Generate a standard quiz or use adaptive practice to focus on past first attempts.</p>
      </div>
      <div v-else-if="questions.length && !question" class="practice-state">
        <CircleCheck :size="28" />
        <h2 tabindex="-1" data-question>Quiz complete</h2>
        <p v-if="answers.length" class="text-xl font-semibold">{{ correct }} of {{ answers.length }} correct</p>
        <p v-if="answers.length < questions.length" class="caption">Unconfirmed grades excluded · {{ questions.length - answers.length }}</p>
        <p v-if="missed.length">Review missed topics · {{ missed.join(', ') }}</p>
        <p class="caption">Open Progress for course-wide recommendations.</p>
      </div>
      <form v-else-if="question" @submit.prevent="submit">
        <div v-if="plan" class="plan">
          <strong>{{ plan.focus.length ? 'Personalized practice' : 'General practice' }}</strong>
          <template v-if="plan.focus.length">
            <p v-for="item in plan.focus" :key="item.topic">{{ item.topic }} · {{ item.count }} questions · {{ item.difficulty }}</p>
            <p v-if="plan.general_count">{{ plan.general_count }} general {{ plan.general_count === 1 ? 'question' : 'questions' }}</p>
            <p class="caption">Difficulty is a generation target based on recent first attempts.</p>
          </template>
          <p v-else class="caption">There were too few distinct attempts or matching passages for targeted questions.</p>
        </div>
        <div class="mb-2 flex flex-wrap items-center justify-between gap-2">
          <Badge theme="blue" :label="question.topic" />
          <span class="caption">Question {{ index + 1 }} of {{ questions.length }}<template v-if="question.source_page"> · Page {{ question.source_page }}</template></span>
        </div>
        <Progress size="sm" :value="100 * (index + 1) / questions.length" />
        <fieldset class="my-5 space-y-2" :disabled="!!pending || !!result || uncertain">
          <legend class="mb-3 text-lg font-semibold leading-snug" tabindex="-1" data-question>{{ question.question }}</legend>
          <label v-for="(option, i) in question.options" :key="i" class="option"
            :class="{ selected: selected === option, right: result?.correct_answer === option,
              wrong: result && !result.is_correct && selected === option }">
            <input v-model="selected" type="radio" name="answer" class="sr-only" :value="option" />
            <span class="letter">{{ String.fromCharCode(65 + i) }}</span>
            <span class="min-w-0 flex-1">{{ option }}</span>
            <CircleX v-if="result && !result.is_correct && selected === option" :size="16" />
            <Check v-else-if="result?.correct_answer === option || selected === option" :size="16" />
          </label>
        </fieldset>
        <Button v-if="!result && !uncertain" type="submit" label="Check answer" variant="solid"
          :disabled="!selected || !!pending" :loading="pending === 'grade'" />
        <div v-else tabindex="-1" data-feedback class="space-y-3" role="status">
          <Alert v-if="uncertain" theme="amber" :title="error" />
          <template v-else-if="result">
            <strong>{{ result.is_correct ? 'Correct' : 'Incorrect' }}</strong>
            <p v-if="!result.is_correct">Correct answer · {{ result.correct_answer }}</p>
            <p class="leading-6">{{ result.explanation }}</p>
          </template>
          <Button type="button" variant="solid" :label="index + 1 === questions.length ? 'View results' : 'Next question'" @click="advance" />
        </div>
      </form>
    </div>
  </section>
</template>

<style scoped>
.quiz-body { max-width: 660px; margin: 0 auto; }
.plan { padding: 12px; margin-bottom: 18px; background: var(--surface-gray-2); border-radius: 8px; font-size: 13px; line-height: 1.6; }
.option { display: flex; align-items: center; gap: 12px; padding: 12px; border: 1px solid var(--line); border-radius: 9px; cursor: pointer; }
.option:hover { background: var(--surface-gray-2); }
.option:has(:focus-visible) { outline: 2px solid var(--ink-blue-6); outline-offset: 2px; }
.letter { font-size: 12px; font-weight: 600; color: var(--muted); }
.selected { border-color: var(--ink-blue-6); background: var(--surface-blue-1); }
.right { border-color: var(--ink-green-6); background: var(--surface-green-1); }
.wrong { border-color: var(--ink-red-6); background: var(--surface-red-1); }
</style>
