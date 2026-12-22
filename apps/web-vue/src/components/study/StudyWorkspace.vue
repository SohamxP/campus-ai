<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { Alert, Badge, Button, Skeleton, TabButtons } from 'frappe-ui'
import { ArrowLeft, PanelRight } from '@lucide/vue'
import AppShell from '@/components/AppShell.vue'
import { authState } from '@/stores/auth'
import { courseLoader, markCourseOpened } from '@/stores/courses'
import { getCourseWorkspace, type DocumentItem } from '@/lib/api'
import { courseTone } from '@/lib/dashboard.mjs'
import { pendingDocument } from '@/lib/study'
import MaterialsPanel from './MaterialsPanel.vue'
import StudyChat from './StudyChat.vue'
import FlashcardPractice from './FlashcardPractice.vue'
import QuizPractice from './QuizPractice.vue'
import LearningProgress from './LearningProgress.vue'

const { owner, courseId } = defineProps<{ owner: string; courseId: string }>()
const router = useRouter()
const course = ref(courseLoader.readCourse(owner, courseId))
const documents = ref<DocumentItem[]>([])
const loading = ref(true)
const error = ref('')
const panelOpen = ref(window.matchMedia('(min-width: 960px)').matches)
const ready = computed(() => documents.value.filter(doc => doc.status === 'ready').length)
const modes = [
  { label: 'Ask AI', value: 'chat' },
  { label: 'Flashcards', value: 'cards' },
  { label: 'Quiz', value: 'quiz' },
  { label: 'Progress', value: 'progress' },
]
const mode = ref('chat')
const visited = ref(new Set<string>())
const progressVersion = ref(0)
watch(mode, next => {
  visited.value.add(next)
  if (window.matchMedia('(max-width: 959px)').matches) panelOpen.value = false
})
const chatVersion = ref(0)
const materials = ref<InstanceType<typeof MaterialsPanel>>()

function showMaterials() {
  panelOpen.value = true
  if (!documents.value.length) materials.value?.choosePdf()
}
const controller = new AbortController()
onBeforeUnmount(() => controller.abort())

async function load() {
  error.value = ''
  loading.value = true
  try {
    const result = await getCourseWorkspace(courseId, owner, controller.signal, authState.accessToken)
    if (controller.signal.aborted || authState.user?.id !== owner) return
    course.value = result.course
    documents.value = result.documents
    markCourseOpened(owner, courseId)
  } catch (err) {
    if (!controller.signal.aborted) error.value = err instanceof Error ? err.message : 'Could not open course.'
  } finally {
    loading.value = false
  }
}
void load()
</script>

<template>
  <AppShell :active-course="course ?? undefined" :breadcrumb="course ? 'Workspace / ' + (course.code || course.name) : 'Course workspace'">
    <section class="study">
      <header class="flex items-center gap-2">
        <Button variant="ghost" aria-label="Back to courses" title="Back to courses" @click="router.push('/')">
          <template #icon><ArrowLeft :size="16" /></template>
        </Button>
        <div class="min-w-0 flex-1">
          <Skeleton v-if="!course && loading" class="h-6 w-32 rounded" />
          <h1 v-else class="truncate text-xl font-semibold" :title="course?.name">{{ course?.name || 'Course unavailable' }}</h1>
        </div>
        <Badge v-if="course?.code" class="hidden max-w-32 sm:inline-flex" :theme="courseTone(courseId)" :label="course.code" />
        <Button v-if="!error" :variant="panelOpen ? 'subtle' : 'outline'" aria-controls="materials"
          :aria-expanded="panelOpen" @click="panelOpen = !panelOpen">
          <template #prefix><PanelRight :size="14" /></template>
          Materials{{ loading ? '' : ' · ' + documents.length }}
        </Button>
      </header>
      <nav v-if="!error" aria-label="Study tools">
        <TabButtons v-model="mode" :options="modes" size="sm" />
      </nav>
      <div v-if="error" class="space-y-3">
        <Alert theme="red" title="Could not open course" :description="error" />
        <Button label="Try again" @click="load" />
      </div>
      <div v-else class="study-layout" :class="{ expanded: panelOpen }">
        <StudyChat :key="chatVersion" v-show="mode === 'chat'" class="study-chat" :owner="owner" :course-id="courseId"
          :loading="loading" :ready="ready" :processing="documents.some(pendingDocument)"
          :empty="!documents.length" @materials="showMaterials" />
        <FlashcardPractice v-if="visited.has('cards')" v-show="mode === 'cards'"
          :course-id="courseId" :owner="owner" :ready="!!ready" @changed="progressVersion++" />
        <QuizPractice v-if="visited.has('quiz')" v-show="mode === 'quiz'"
          :course-id="courseId" :owner="owner" :ready="!!ready" @changed="progressVersion++" />
        <LearningProgress v-if="mode === 'progress'" :key="progressVersion"
          :course-id="courseId" :owner="owner" />
        <MaterialsPanel ref="materials" v-if="!loading" v-show="panelOpen" id="materials" v-model="documents"
          :course-id="courseId" :owner="owner" @close="panelOpen = false" @deleted="chatVersion++" />
      </div>
    </section>
  </AppShell>
</template>

<style scoped>
.study {
  height: calc(100dvh - 94px);
  min-height: 430px;
  display: grid;
  grid-template-rows: auto auto minmax(0, 1fr);
  gap: 12px;
  font-size: 14px;
  --line: var(--outline-gray-2);
  --muted: var(--ink-gray-6);
}
.study-layout {
  min-height: 0;
  display: grid;
  grid-template-columns: minmax(0, 1fr);
  grid-template-rows: minmax(0, 1fr);
  gap: 14px;
}
.study-layout > * {
  background: var(--surface-elevation-2);
  border: 1px solid var(--line);
  border-radius: 12px;
  min-width: 0;
}
.study > nav { max-width: 100%; overflow-x: auto; }
.practice {
  overflow: auto;
  overflow-wrap: anywhere;
  padding: clamp(14px, 2vw, 26px);
}
.practice :deep(.practice-heading) {
  display: flex;
  align-items: center;
  justify-content: space-between;
  flex-wrap: wrap;
  gap: 10px;
  margin-bottom: 18px;
}
.practice :deep(h2) { font-size: 18px; font-weight: 600; letter-spacing: -0.02em; }
.practice :deep(.caption) { font-size: 12px; line-height: 1.5; color: var(--muted); }
.practice :deep(.practice-state) {
  min-height: 220px;
  display: grid;
  place-content: center;
  justify-items: center;
  text-align: center;
  gap: 10px;
}
@media (min-width: 960px) {
  .expanded { grid-template-columns: minmax(0, 1fr) min(32%, 308px); }
}
@media (max-width: 959px) {
  .expanded:has(#materials) > :not(#materials) { display: none; }
  .study { gap: 8px; }
}
@media (max-width: 820px) {
  .study { height: calc(100dvh - 82px); }
}
</style>
