<script setup lang="ts">
import { computed, onMounted, onUnmounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import {
  Alert,
  Badge,
  Button,
  Dropdown,
  Progress,
  Select,
  Skeleton,
  TabButtons,
  TextInput,
  Tooltip,
} from 'frappe-ui'
import {
  ArrowRight,
  BookOpen,
  Clock,
  FileText,
  LayoutGrid,
  List,
  MoreHorizontal,
  Pencil,
  Plus,
  RefreshCw,
  Search,
  Trash2,
  X,
} from '@lucide/vue'
import AppShell from '@/components/AppShell.vue'
import CourseDialogs, { type CourseDialogMode } from '@/components/CourseDialogs.vue'
import { authState } from '@/stores/auth'
import {
  applyCourseCreated,
  applyCourseDeleted,
  applyCourseUpdated,
  coursesState,
  loadCoursesOverview,
  markCourseOpened,
} from '@/stores/courses'
import {
  createCourse,
  removeCourse,
  updateCourse,
  type Course,
} from '@/lib/api'
import {
  courseTone,
  filterCourses,
  formatDocCount,
  type CourseSort,
} from '@/lib/dashboard.mjs'

const route = useRoute()
const router = useRouter()

const section = ref<'all' | 'recent'>(route.query.section === 'recent' ? 'recent' : 'all')
const query = ref('')
const sort = ref<CourseSort>('newest')
const view = ref<'grid' | 'list'>('grid')

const dialogMode = ref<CourseDialogMode>(null)
const saving = ref(false)
const dialogError = ref('')
const notice = ref<{ theme: 'green' | 'gray'; text: string } | null>(null)

let controller: AbortController | null = null
let noticeTimer: number | null = null

const sortOptions = [
  { label: 'Newest first', value: 'newest' },
  { label: 'Name A–Z', value: 'name' },
  { label: 'Recently opened', value: 'recent' },
]

const viewOptions = [
  { value: 'grid', label: 'Grid view', icon: LayoutGrid },
  { value: 'list', label: 'List view', icon: List },
]

const recentCourses = computed<Course[]>(() => {
  const byId = new Map(coursesState.courses.map(c => [c.id, c]))
  return coursesState.recentIds
    .map(id => byId.get(id))
    .filter((c): c is Course => Boolean(c))
})

const visibleCourses = computed<Course[]>(() => {
  const base = section.value === 'recent' ? recentCourses.value : coursesState.courses
  return filterCourses(base, query.value, section.value === 'recent' ? 'recent' : sort.value, coursesState.recentIds)
})

const showContinueRow = computed(() =>
  section.value === 'all' &&
  !query.value.trim() &&
  !coursesState.loading &&
  recentCourses.value.length > 0 &&
  coursesState.courses.length > 1,
)

const metricsComplete = computed(() =>
  !coursesState.metricsPending &&
  coursesState.courses.every(c => coursesState.metrics[c.id]?.documents != null),
)

const attemptsComplete = computed(() =>
  !coursesState.metricsPending &&
  coursesState.courses.every(c => coursesState.metrics[c.id]?.attempts != null),
)

const totalDocs = computed(() =>
  coursesState.courses.reduce((sum, c) => sum + (coursesState.metrics[c.id]?.documents ?? 0), 0),
)

const totalAttempts = computed(() =>
  coursesState.courses.reduce((sum, c) => sum + (coursesState.metrics[c.id]?.attempts ?? 0), 0),
)

const overallAccuracy = computed<number | null>(() => {
  if (coursesState.loading || !attemptsComplete.value) return null
  let attempts = 0
  let weightedCorrect = 0
  for (const c of coursesState.courses) {
    const stat = coursesState.metrics[c.id]
    if (stat?.attempts && stat.accuracy != null) {
      attempts += stat.attempts
      weightedCorrect += (stat.accuracy / 100) * stat.attempts
    }
  }
  return attempts > 0 ? Math.round((weightedCorrect / attempts) * 100) : null
})

function showNotice(text: string, theme: 'green' | 'gray' = 'green') {
  notice.value = { text, theme }
  if (noticeTimer) window.clearTimeout(noticeTimer)
  noticeTimer = window.setTimeout(() => {
    notice.value = null
  }, 4000)
}

async function load(force = false) {
  const ownerId = authState.user?.id
  if (!ownerId) return
  controller?.abort()
  controller = new AbortController()
  await loadCoursesOverview({
    ownerId,
    accessToken: authState.accessToken || undefined,
    force,
    signal: controller.signal,
  })
}

function openCourse(course: Course) {
  const ownerId = authState.user?.id
  if (ownerId) markCourseOpened(ownerId, course.id)
  router.push(`/courses/${encodeURIComponent(course.id)}`)
}

function openDialog(mode: CourseDialogMode) {
  dialogError.value = ''
  dialogMode.value = mode
}

function courseMenuOptions(course: Course) {
  return [
    {
      label: 'Open course',
      icon: ArrowRight,
      onClick: () => openCourse(course),
    },
    {
      label: 'Edit course',
      icon: Pencil,
      onClick: () => openDialog({ kind: 'edit', course }),
    },
    {
      label: 'Delete course',
      icon: Trash2,
      theme: 'red' as const,
      onClick: () => openDialog({ kind: 'delete', course }),
    },
  ]
}

async function handleDialogSubmit(payload: { name: string; code: string }) {
  const mode = dialogMode.value
  const ownerId = authState.user?.id
  if (!mode || !ownerId || saving.value) return

  saving.value = true
  dialogError.value = ''
  const token = authState.accessToken || undefined

  try {
    if (mode.kind === 'create') {
      const created = await createCourse(payload.name, payload.code, token)
      if (authState.user?.id !== ownerId) return
      applyCourseCreated(ownerId, created)
      section.value = 'all'
      query.value = ''
      dialogMode.value = null
      showNotice(`Created "${created.name}".`)
    } else if (mode.kind === 'edit') {
      const updated = await updateCourse(mode.course.id, payload.name, payload.code, token)
      if (authState.user?.id !== ownerId) return
      applyCourseUpdated(ownerId, updated)
      dialogMode.value = null
      showNotice(`Saved changes to "${updated.name}".`)
    } else {
      await removeCourse(mode.course.id, token)
      if (authState.user?.id !== ownerId) return
      applyCourseDeleted(ownerId, mode.course.id)
      dialogMode.value = null
      showNotice(`Deleted "${mode.course.name}".`, 'gray')
    }
    // Revalidate in background so aggregate server counts stay exact.
    void load(true)
  } catch (err) {
    dialogError.value = err instanceof Error ? err.message : 'Something went wrong. Please try again.'
  } finally {
    saving.value = false
  }
}

function handleEmptyAction() {
  if (query.value.trim()) {
    query.value = ''
  } else if (section.value === 'recent') {
    section.value = 'all'
    router.replace({ path: '/' })
  } else {
    openDialog({ kind: 'create' })
  }
}

function onSelectSection(next: 'all' | 'recent') {
  section.value = next
  query.value = ''
}

function formatCreated(iso: string) {
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return ''
  return date.toLocaleDateString(undefined, { month: 'short', day: 'numeric', year: 'numeric' })
}

watch(
  () => route.query.section,
  value => {
    section.value = value === 'recent' ? 'recent' : 'all'
  },
)

watch(
  () => route.query.action,
  value => {
    if (value === 'new' && authState.user) {
      openDialog({ kind: 'create' })
      router.replace({ path: '/', query: section.value === 'recent' ? { section: 'recent' } : undefined })
    }
  },
  { immediate: true },
)

watch(
  () => authState.user?.id,
  nextId => {
    if (!nextId) router.replace('/auth')
  },
  { immediate: true },
)

onMounted(() => {
  void load(false)
})

onUnmounted(() => {
  controller?.abort()
  if (noticeTimer) window.clearTimeout(noticeTimer)
})
</script>

<template>
  <AppShell
    :breadcrumb="section === 'all' ? 'Workspace / My courses' : 'Workspace / Recently opened'"
    :active-section="section"
    @create-course="openDialog({ kind: 'create' })"
    @select-section="onSelectSection"
  >
    <div class="dashboard">
      <header class="dash-header">
        <div>
          <p class="dash-kicker">Personal workspace</p>
          <h1 class="dash-title">{{ section === 'all' ? 'My courses' : 'Recently opened' }}</h1>
          <p class="dash-subtitle">
            {{
              section === 'all'
                ? 'Organize lecture materials, track real study activity, and open a course to practice.'
                : 'Courses you have opened on this device, ordered by most recent visit.'
            }}
          </p>
        </div>
        <div class="dash-actions">
          <Tooltip text="Refresh courses">
            <Button
              variant="outline"
              aria-label="Refresh courses"
              :loading="coursesState.refreshing"
              :disabled="coursesState.loading || !authState.user"
              @click="load(true)"
            >
              <template #icon>
                <RefreshCw :size="15" />
              </template>
            </Button>
          </Tooltip>
          <Button
            variant="solid"
            label="New course"
            :disabled="!authState.user"
            @click="openDialog({ kind: 'create' })"
          >
            <template #prefix>
              <Plus :size="15" />
            </template>
          </Button>
        </div>
      </header>

      <Alert
        v-if="notice"
        :theme="notice.theme"
        :title="notice.text"
        dismissible
        @dismiss="notice = null"
      />

      <Alert
        v-if="coursesState.staleNotice"
        theme="amber"
        title="Refresh unavailable"
        :description="coursesState.staleNotice"
        dismissible
        @dismiss="coursesState.staleNotice = ''"
      />

      <section v-if="section === 'all' && !coursesState.error" class="stats-strip" aria-label="Study overview">
        <div class="stat-cell">
          <div class="stat-label">
            <BookOpen :size="14" />
            <span>Courses</span>
          </div>
          <div class="stat-value">
            <Skeleton v-if="coursesState.loading" class="h-6 w-10 rounded" />
            <span v-else>{{ coursesState.courses.length }}</span>
          </div>
          <div class="stat-note stat-note--hint">In your workspace</div>
        </div>

        <div class="stat-cell">
          <div class="stat-label">
            <FileText :size="14" />
            <span>Documents</span>
          </div>
          <div class="stat-value">
            <Skeleton v-if="coursesState.loading || coursesState.metricsPending" class="h-6 w-12 rounded" />
            <span v-else>{{ metricsComplete ? totalDocs : '—' }}</span>
          </div>
          <div v-if="!coursesState.loading && !coursesState.metricsPending && !metricsComplete" class="stat-note">
            Not all counts available
          </div>
          <div v-else class="stat-note stat-note--hint">Uploaded materials</div>
        </div>

        <div class="stat-cell">
          <div class="stat-label">
            <Clock :size="14" />
            <span>Quiz questions</span>
          </div>
          <div class="stat-value">
            <Skeleton v-if="coursesState.loading || coursesState.metricsPending" class="h-6 w-12 rounded" />
            <span v-else>{{ attemptsComplete ? totalAttempts : '—' }}</span>
          </div>
          <div class="stat-note">
            <template v-if="coursesState.loading || coursesState.metricsPending">
              Checking quiz history…
            </template>
            <template v-else-if="!attemptsComplete">
              Not all results available
            </template>
            <template v-else-if="overallAccuracy != null">
              {{ overallAccuracy }}% weighted accuracy
            </template>
            <template v-else>
              No attempts recorded yet
            </template>
          </div>
        </div>
      </section>

      <section v-if="showContinueRow" class="continue-band" aria-label="Continue studying">
        <div class="continue-head">
          <span class="continue-title">Continue studying</span>
          <button
            type="button"
            class="continue-link"
            @click="onSelectSection('recent')"
          >
            View all recent
          </button>
        </div>
        <div class="continue-grid">
          <button
            v-for="course in recentCourses.slice(0, 3)"
            :key="course.id"
            type="button"
            class="continue-card"
            :data-tone="courseTone(course.id)"
            @click="openCourse(course)"
          >
            <div class="min-w-0 flex-1 text-left">
              <div class="flex items-center gap-2">
                <span class="continue-code">{{ course.code || 'Course' }}</span>
              </div>
              <div class="continue-name truncate">{{ course.name }}</div>
            </div>
            <ArrowRight :size="15" class="continue-arrow" />
          </button>
        </div>
      </section>

      <section class="library" aria-label="Course library">
        <div v-if="!coursesState.error" class="toolbar">
          <div class="toolbar-search">
            <TextInput
              v-model="query"
              type="search"
              placeholder="Search by course name or code…"
              aria-label="Search courses"
              size="sm"
            >
              <template #prefix>
                <Search :size="14" class="text-[var(--ink-gray-6)]" />
              </template>
              <template #suffix>
                <button
                  v-if="query"
                  type="button"
                  aria-label="Clear search"
                  class="clear-btn"
                  @click="query = ''"
                >
                  <X :size="13" />
                </button>
              </template>
            </TextInput>
          </div>

          <div class="toolbar-controls">
            <div v-if="section === 'all'" class="toolbar-sort">
              <Select
                v-model="sort"
                :options="sortOptions"
                size="sm"
                aria-label="Sort courses"
              />
            </div>

            <TabButtons
              v-model="view"
              :options="viewOptions"
              size="sm"
            />
          </div>
        </div>

        <div v-if="!coursesState.error" class="library-meta">
          <span class="library-count">
            <template v-if="coursesState.loading">Loading courses…</template>
            <template v-else>
              {{ visibleCourses.length }} {{ visibleCourses.length === 1 ? 'course' : 'courses' }}
              <span v-if="query.trim()" class="text-[var(--ink-gray-6)]"> matching "{{ query.trim() }}"</span>
            </template>
          </span>
          <span v-if="coursesState.refreshing" class="refresh-pill">Updating…</span>
        </div>

        <div
          v-if="coursesState.error"
          class="empty-state"
          role="alert"
        >
          <div class="empty-icon empty-icon--error">
            <RefreshCw :size="20" />
          </div>
          <h2 class="empty-title">Could not load courses</h2>
          <p class="empty-body">{{ coursesState.error }}</p>
          <Button variant="outline" label="Try again" @click="load(true)" />
        </div>

        <div
          v-else-if="coursesState.loading"
          :class="['course-grid', view === 'list' && 'course-grid--list']"
          role="status"
          aria-label="Loading courses"
        >
          <div
            v-for="i in 6"
            :key="i"
            class="course-card course-card--skeleton"
          >
            <div class="flex items-center justify-between gap-2">
              <Skeleton class="h-5 w-20 rounded" />
              <Skeleton class="h-6 w-6 rounded" />
            </div>
            <Skeleton class="mt-3 h-5 w-3/4 rounded" />
            <Skeleton class="mt-2 h-3.5 w-28 rounded" />
            <div class="mt-5 flex items-center justify-between border-t border-[var(--outline-gray-1)] pt-3">
              <Skeleton class="h-3.5 w-24 rounded" />
              <Skeleton class="h-3.5 w-16 rounded" />
            </div>
          </div>
        </div>

        <div
          v-else-if="visibleCourses.length === 0"
          class="empty-state"
        >
          <div class="empty-icon">
            <Search v-if="query.trim()" :size="20" />
            <Clock v-else-if="section === 'recent'" :size="20" />
            <BookOpen v-else :size="20" />
          </div>
          <h2 class="empty-title">
            {{
              query.trim()
                ? 'No matching courses'
                : section === 'recent'
                  ? 'No recently opened courses'
                  : 'Create your first course'
            }}
          </h2>
          <p class="empty-body">
            {{
              query.trim()
                ? 'Try a different course name or code, or clear your search filter.'
                : section === 'recent'
                  ? 'Courses you open on this device will appear here for quick access.'
                  : 'Add a course, upload your lecture PDFs, and study with cited answers and practice.'
            }}
          </p>
          <Button
            :variant="query.trim() || section === 'recent' ? 'outline' : 'solid'"
            :label="
              query.trim()
                ? 'Clear search'
                : section === 'recent'
                  ? 'View all courses'
                  : 'New course'
            "
            @click="handleEmptyAction"
          />
        </div>

        <div
          v-else
          :class="['course-grid', view === 'list' && 'course-grid--list']"
        >
          <article
            v-for="course in visibleCourses"
            :key="course.id"
            class="course-card"
            :data-tone="courseTone(course.id)"
            :data-view="view"
          >
            <div class="course-primary">
              <div class="course-card-top">
                <div class="flex min-w-0 items-center gap-2">
                  <BookOpen :size="16" class="course-icon" aria-hidden="true" />
                  <Badge
                    class="min-w-0 truncate"
                    :theme="courseTone(course.id)"
                    variant="subtle"
                    :label="course.code || 'Course'"
                  />
                  <span v-if="view === 'list'" class="course-date">
                    {{ formatCreated(course.created_at) }}
                  </span>
                </div>

                <Dropdown :options="courseMenuOptions(course)" side="bottom" align="end">
                  <template #default>
                    <Button
                      variant="ghost"
                      size="sm"
                      class="course-menu"
                      :aria-label="`Options for ${course.name}`"
                    >
                      <template #icon>
                        <MoreHorizontal :size="15" />
                      </template>
                    </Button>
                  </template>
                </Dropdown>
              </div>

              <h2 class="course-name">
                <button type="button" class="course-title-btn" @click="openCourse(course)">
                  <span class="sr-only">Open </span>{{ course.name }}
                </button>
              </h2>

              <p v-if="view === 'grid'" class="course-date">
                Added {{ formatCreated(course.created_at) }}
              </p>
            </div>

            <div class="course-secondary">
              <div class="course-metrics">
                <template v-if="coursesState.metricsPending && !coursesState.metrics[course.id]">
                  <Skeleton class="h-3.5 w-24 rounded" />
                </template>
                <template v-else>
                  <span class="metric-item">
                    <FileText :size="13" />
                    <span>{{ formatDocCount(coursesState.metrics[course.id]?.documents) }}</span>
                  </span>

                  <template v-if="coursesState.metrics[course.id]?.accuracy != null">
                    <div class="accuracy-wrap" title="Quiz answer accuracy">
                      <span class="accuracy-label">
                        {{ coursesState.metrics[course.id]?.accuracy }}% quiz accuracy
                      </span>
                      <div class="accuracy-bar">
                        <Progress
                          :value="coursesState.metrics[course.id]?.accuracy ?? 0"
                          size="md"
                        />
                      </div>
                    </div>
                  </template>
                </template>
              </div>

              <span class="course-open" aria-hidden="true">
                Open <ArrowRight :size="13" />
              </span>
            </div>
          </article>
        </div>
      </section>
    </div>

    <CourseDialogs
      :mode="dialogMode"
      :busy="saving"
      :error="dialogError"
      @close="dialogMode = null"
      @submit="handleDialogSubmit"
    />
  </AppShell>
</template>

<style scoped>
.dashboard {
  display: flex;
  flex-direction: column;
  gap: 20px;
}

.dash-header {
  display: flex;
  flex-wrap: wrap;
  align-items: flex-start;
  justify-content: space-between;
  gap: 16px;
}

.dash-kicker {
  margin: 0;
  font-size: 12px;
  font-weight: 550;
  color: var(--ink-gray-6);
}

.dash-title {
  margin: 2px 0 0;
  font-size: 26px;
  line-height: 1.2;
  font-weight: 650;
  letter-spacing: -0.025em;
  color: var(--ink-gray-9);
}

.dash-subtitle {
  margin: 6px 0 0;
  font-size: 13.5px;
  line-height: 1.45;
  color: var(--ink-gray-6);
  max-width: 60ch;
}

.dash-actions {
  display: flex;
  align-items: center;
  gap: 8px;
}

/* Dashboard panels use Frappe's raised surfaces in dark mode. */
[data-theme='dark'] .dashboard {
  --dashboard-panel: var(--surface-gray-2);
  --dashboard-border: var(--outline-gray-2);
}

/* Summary Strip */
.stats-strip {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  border: 1px solid var(--dashboard-border, var(--outline-gray-1));
  border-radius: 10px;
  background: var(--dashboard-panel, var(--surface-base));
  overflow: hidden;
}

.stat-cell {
  padding: 14px 16px;
  display: flex;
  flex-direction: column;
  gap: 4px;
}

.stat-cell + .stat-cell {
  border-left: 1px solid var(--outline-gray-1);
}

.stat-label {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  font-weight: 500;
  color: var(--ink-gray-6);
}

.stat-value {
  font-size: 22px;
  font-weight: 650;
  letter-spacing: -0.02em;
  color: var(--ink-gray-9);
  min-height: 28px;
  display: flex;
  align-items: center;
}

.stat-note {
  font-size: 12px;
  color: var(--ink-gray-6);
}

/* Continue Studying */
.continue-band {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

.continue-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
}

.continue-title {
  font-size: 12.5px;
  font-weight: 600;
  color: var(--ink-gray-7);
}

.continue-link {
  border: 0;
  background: transparent;
  padding: 0;
  font-size: 12px;
  font-weight: 500;
  color: var(--ink-gray-6);
  cursor: pointer;
}

.continue-link:hover {
  color: var(--ink-gray-9);
  text-decoration: underline;
}

.continue-grid {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(220px, 1fr));
  gap: 10px;
}

.continue-card {
  display: flex;
  align-items: center;
  gap: 10px;
  padding: 10px 12px;
  border-radius: 9px;
  border: 1px solid var(--dashboard-border, var(--outline-gray-1));
  border-left: 3px solid var(--card-accent, var(--outline-gray-3));
  background: var(--dashboard-panel, var(--surface-base));
  cursor: pointer;
  transition: border-color 0.14s ease, background-color 0.14s ease;
}

.continue-card:hover {
  background: var(--surface-gray-3);
}

.continue-code {
  font-size: 11px;
  font-weight: 600;
  letter-spacing: 0.02em;
  color: var(--ink-gray-6);
}

.continue-name {
  margin-top: 2px;
  font-size: 13.5px;
  font-weight: 600;
  color: var(--ink-gray-9);
}

.continue-arrow {
  color: var(--ink-gray-6);
  flex: none;
}

/* Toolbar & Library */
.library {
  display: flex;
  flex-direction: column;
  gap: 12px;
}

.toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}

.toolbar-search {
  flex: 1 1 240px;
  max-width: 400px;
}

.clear-btn {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  border: 0;
  background: transparent;
  color: var(--ink-gray-6);
  cursor: pointer;
  padding: 2px;
  border-radius: 4px;
}

.clear-btn:hover {
  color: var(--ink-gray-9);
}

.toolbar-search :deep(input::placeholder) {
  color: var(--ink-gray-6);
}

.toolbar-controls {
  display: flex;
  align-items: center;
  gap: 8px;
}

.toolbar-sort {
  width: 158px;
}

.library-meta {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
  min-height: 20px;
}

.library-count {
  font-size: 12.5px;
  font-weight: 500;
  color: var(--ink-gray-6);
}

.refresh-pill {
  font-size: 12px;
  color: var(--ink-gray-6);
}

/* Course Cards & List */
.course-grid {
  display: grid;
  grid-template-columns: repeat(3, minmax(0, 1fr));
  gap: 12px;
}

.course-grid--list {
  grid-template-columns: minmax(0, 1fr);
  gap: 8px;
}

.course-card {
  position: relative;
  isolation: isolate;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  border-radius: 10px;
  border: 1px solid var(--dashboard-border, var(--outline-gray-1));
  border-top: 3px solid var(--card-accent, var(--outline-gray-2));
  background: var(--dashboard-panel, var(--surface-base));
  padding: 14px 15px 12px;
  transition: border-color 0.14s ease, box-shadow 0.14s ease;
}

.course-card:hover {
  border-color: var(--outline-gray-2);
  border-top-color: var(--card-accent, var(--outline-gray-3));
}

.course-card[data-view='list'] {
  flex-direction: row;
  align-items: center;
  gap: 16px;
  border-top: 1px solid var(--outline-gray-1);
  border-left: 3px solid var(--card-accent, var(--outline-gray-2));
  padding: 12px 14px;
}

.course-card[data-view='list']:hover {
  border-color: var(--outline-gray-2);
  border-left-color: var(--card-accent, var(--outline-gray-3));
}

.course-card--skeleton {
  border-top: 1px solid var(--outline-gray-1);
}

[data-tone='blue'] {
  --card-accent: var(--ink-blue-5, #3b82f6);
}

[data-tone='green'] {
  --card-accent: var(--ink-green-5, #22c55e);
}

[data-tone='amber'] {
  --card-accent: var(--ink-amber-5, #f59e0b);
}

[data-tone='violet'] {
  --card-accent: var(--ink-violet-5, #8b5cf6);
}

.course-primary {
  display: flex;
  flex-direction: column;
  min-width: 0;
}

.course-card[data-view='list'] .course-primary {
  flex: 1;
}

.course-card-top {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.course-icon {
  flex: none;
  color: var(--card-accent);
}

/* Keep the menu above the title button's stretched hit area. */
.course-menu {
  position: relative;
  z-index: 2;
}

.course-title-btn {
  text-align: left;
  cursor: pointer;
}

.course-title-btn::after {
  content: '';
  position: absolute;
  inset: 0;
  border-radius: 9px;
  z-index: 1;
}

.course-title-btn:focus-visible {
  outline: none;
}

.course-title-btn:focus-visible::after {
  outline: 2px solid var(--ink-blue-6);
  outline-offset: 3px;
}

.course-title-btn:hover {
  text-decoration: underline;
  text-underline-offset: 2px;
}

.course-open {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 13px;
  font-weight: 500;
  color: var(--ink-gray-8);
}

.course-card[data-view='list'] .course-name {
  margin-top: 4px;
}

.course-name {
  margin: 10px 0 0;
  font-size: 15.5px;
  line-height: 1.3;
  font-weight: 600;
  letter-spacing: -0.01em;
  color: var(--ink-gray-9);
  overflow-wrap: anywhere;
}

.course-date {
  margin: 4px 0 0;
  font-size: 12px;
  color: var(--ink-gray-6);
}

.course-card[data-view='list'] .course-date {
  margin: 0;
}

.course-secondary {
  margin-top: 14px;
  padding-top: 10px;
  border-top: 1px solid var(--outline-gray-1);
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 10px;
}

.course-card[data-view='list'] .course-secondary {
  margin-top: 0;
  padding-top: 0;
  border-top: 0;
  flex: none;
  gap: 18px;
}

.course-metrics {
  display: flex;
  flex-direction: column;
  gap: 6px;
  min-width: 0;
}

.course-card[data-view='list'] .course-metrics {
  flex-direction: row;
  align-items: center;
  gap: 16px;
}

.metric-item {
  display: inline-flex;
  align-items: center;
  gap: 5px;
  font-size: 12px;
  color: var(--ink-gray-6);
  white-space: nowrap;
}

.accuracy-wrap {
  display: flex;
  flex-direction: column;
  gap: 3px;
  min-width: 112px;
}

.accuracy-label {
  font-size: 11.5px;
  color: var(--ink-gray-6);
  white-space: nowrap;
}

.accuracy-bar {
  width: 104px;
}

/* Empty & Error States */
.empty-state {
  display: flex;
  flex-direction: column;
  align-items: center;
  text-align: center;
  padding: 44px 20px;
  border-radius: 10px;
  border: 1px dashed var(--outline-gray-2);
  background: var(--dashboard-panel, var(--surface-base));
}

.empty-icon {
  display: grid;
  place-items: center;
  width: 44px;
  height: 44px;
  border-radius: 10px;
  background: var(--surface-gray-2);
  color: var(--ink-gray-7);
}

.empty-icon--error {
  color: var(--ink-red-6, #dc2626);
}

.empty-title {
  margin: 14px 0 0;
  font-size: 15.5px;
  font-weight: 600;
  color: var(--ink-gray-9);
}

.empty-body {
  margin: 6px 0 16px;
  font-size: 13px;
  line-height: 1.5;
  color: var(--ink-gray-6);
  max-width: 42ch;
}

@media (max-width: 1024px) {
  .course-grid,
  .continue-grid {
    grid-template-columns: repeat(2, minmax(0, 1fr));
  }
}

@media (max-width: 680px) {
  .stat-cell {
    padding: 10px 4px;
    align-items: center;
    text-align: center;
    gap: 2px;
    overflow-wrap: anywhere;
  }

  .stat-label {
    font-size: 11.5px;
  }

  .stat-label svg {
    display: none;
  }

  .stat-value {
    max-width: 100%;
    min-height: 24px;
    font-size: 19px;
  }

  .stat-note {
    font-size: 11px;
    line-height: 1.25;
  }

  .stat-note--hint {
    display: none;
  }

  .course-grid,
  .continue-grid {
    grid-template-columns: minmax(0, 1fr);
  }

  .course-card[data-view='list'] {
    flex-direction: column;
    align-items: stretch;
    gap: 12px;
  }

  .course-card[data-view='list'] .course-secondary {
    padding-top: 10px;
    border-top: 1px solid var(--outline-gray-1);
    justify-content: space-between;
  }

  .course-card[data-view='list'] .course-metrics {
    flex-direction: column;
    align-items: flex-start;
    gap: 6px;
  }

  .toolbar-search {
    max-width: none;
    flex-basis: 100%;
  }

  .toolbar-controls {
    width: 100%;
    justify-content: space-between;
  }

  .toolbar-sort {
    flex: 1;
    max-width: 220px;
  }
}
</style>
