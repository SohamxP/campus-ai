<script setup lang="ts">
import { computed, ref } from 'vue'
import { Alert, Badge, Button, Progress, Skeleton } from 'frappe-ui'
import { RefreshCw } from '@lucide/vue'
import { getDueFlashcards, getMastery, getStudyPlan, type MasteryItem, type StudyPlan } from '@/lib/api'
import { summarizeMastery } from '@/lib/dashboard.mjs'
import { practiceError, usePractice } from './usePractice'

const props = defineProps<{ owner: string; courseId: string }>()
const { active, token, signal } = usePractice(props.owner)
const loading = ref(false)
const mastery = ref<MasteryItem[]>([])
const masteryAvailable = ref(false)
const plan = ref<StudyPlan>()
const due = ref<number>()
const errors = ref<string[]>([])
const overview = computed(() => summarizeMastery(mastery.value))
const correct = computed(() => mastery.value.reduce((sum, row) => sum + row.correct, 0))
const levels = {
  insufficient_evidence: 'More evidence needed', needs_practice: 'Needs practice',
  developing: 'Developing', strong: 'Strong',
}

async function refresh() {
  if (!active() || loading.value) return
  loading.value = true
  errors.value = []
  try {
    const access = token()
    const [scores, recommendations, reviews] = await Promise.allSettled([
      getMastery(props.courseId, signal, access),
      getStudyPlan(props.courseId, access, signal),
      getDueFlashcards(props.courseId, access, signal),
    ])
    if (!active()) return
    masteryAvailable.value = scores.status === 'fulfilled'
    mastery.value = scores.status === 'fulfilled' ? scores.value : []
    plan.value = recommendations.status === 'fulfilled' ? recommendations.value : undefined
    due.value = reviews.status === 'fulfilled' ? reviews.value.due_count : undefined
    for (const response of [scores, recommendations, reviews]) {
      if (response.status === 'rejected') errors.value.push(practiceError(response.reason))
    }
  } catch (err) {
    errors.value = [practiceError(err)]
  } finally {
    loading.value = false
  }
}
void refresh()
</script>

<template>
  <section class="practice" aria-label="Learning progress">
    <header class="practice-heading">
      <h2>Learning progress</h2>
      <Button label="Refresh" variant="outline" :disabled="loading" @click="refresh">
        <template #prefix><RefreshCw :size="14" /></template>
      </Button>
    </header>
    <div v-if="loading" class="space-y-4" role="status">
      Loading progress…
      <Skeleton v-for="n in 3" :key="n" class="h-16 w-full rounded" />
    </div>
    <div v-else class="space-y-5">
      <Alert v-if="errors.length" theme="amber" title="Some progress data is unavailable" :description="errors.join(' ')" />
      <div v-if="overview.attempts || due != null" class="summary">
        <div v-if="overview.attempts">
          <strong>{{ overview.accuracy }}%</strong>
          <span>Quiz accuracy · {{ correct }}/{{ overview.attempts }} correct</span>
        </div>
        <div v-if="due != null">
          <strong>{{ due }}</strong>
          <span>{{ due === 1 ? 'Card' : 'Cards' }} due for review</span>
        </div>
      </div>
      <section v-if="mastery.length">
        <h3>Topic mastery</h3>
        <p class="caption mb-3">Course totals include repeat attempts.</p>
        <div v-for="item in mastery" :key="item.topic" class="mb-4">
          <div class="flex flex-wrap items-baseline justify-between gap-1">
            <span class="font-medium">{{ item.topic }}</span>
            <span class="caption">{{ item.correct }}/{{ item.attempts }} correct · {{ Math.round(item.mastery_score * 100) }}%</span>
          </div>
          <Progress :value="item.mastery_score * 100" size="md" class="mt-2" />
          <small v-if="item.attempts < 3" class="caption">More evidence needed</small>
        </div>
      </section>
      <p v-else-if="masteryAvailable">Answer a quiz question to start tracking your progress.</p>
      <section v-if="plan">
        <h3>Next adaptive quiz</h3>
        <div v-if="plan.next_quiz.focus.length" class="mt-2 space-y-2">
          <div v-for="focus in plan.next_quiz.focus" :key="focus.topic" class="row">
            <span>{{ focus.topic }}</span>
            <span class="caption">{{ focus.count }} questions · {{ focus.difficulty }}</span>
          </div>
          <p class="caption">{{ plan.next_quiz.general_count }} general {{ plan.next_quiz.general_count === 1 ? 'question' : 'questions' }}. Actual focus depends on available course passages.</p>
        </div>
        <p v-else class="caption">Answer at least three distinct questions in one topic to unlock targeted practice.</p>
      </section>
      <section v-if="plan?.topics.length">
        <h3>Topic review schedule</h3>
        <p class="caption">Estimates emphasize recent answers among up to 12 distinct first attempts per topic. These dates guide topic practice. Each flashcard has its own schedule.</p>
        <div v-for="topic in plan.topics" :key="topic.topic" class="row topic">
          <div>
            <strong class="font-medium">{{ topic.topic }}</strong>
            <p class="caption">{{ topic.distinct_questions }} first {{ topic.distinct_questions === 1 ? 'attempt' : 'attempts' }} · {{ levels[topic.level] }}</p>
          </div>
          <div v-if="topic.level !== 'insufficient_evidence'" class="flex items-center gap-2">
            <span class="caption">{{ Math.round(topic.estimated_mastery * 100) }}% estimate</span>
            <Badge :theme="topic.review_due ? 'amber' : 'gray'" :label="topic.review_due ? 'Review due' : 'Review in ' + topic.review_in_days + 'd'" />
          </div>
        </div>
      </section>
    </div>
  </section>
</template>

<style scoped>
h3 { font-size: 15px; font-weight: 600; margin-bottom: 4px; }
.summary, .row { display: flex; align-items: center; justify-content: space-between; gap: 8px; flex-wrap: wrap; }
.summary { padding: 14px 0; border-block: 1px solid var(--line); }
.summary > div { flex: 1; display: grid; gap: 3px; font-size: 12px; color: var(--muted); }
.summary strong { font-size: 26px; font-weight: 600; line-height: 1.15; color: var(--ink-gray-9); }
.topic { padding: 12px 0; border-bottom: 1px solid var(--line); }
</style>
