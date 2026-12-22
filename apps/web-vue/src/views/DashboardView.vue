<script setup lang="ts">
import { onMounted, onUnmounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { Alert, Badge, Button } from 'frappe-ui'
import { RefreshCw, ArrowRight } from '@lucide/vue'
import AppShell from '@/components/AppShell.vue'
import { authState } from '@/stores/auth'
import { getCourseOverview, type Course, type CourseMetrics } from '@/lib/api'
import { courseSnapshot } from '@/lib/course-snapshot.mjs'

const router = useRouter()
const courses = ref<Course[]>([])
const metrics = ref<Record<string, CourseMetrics>>({})
const loading = ref(true)
const error = ref('')
let controller: AbortController | null = null

async function load() {
  const owner = authState.user?.id
  if (!owner) return
  controller?.abort()
  controller = new AbortController()
  const signal = controller.signal

  const cached = courseSnapshot.read(owner)
  if (cached) {
    courses.value = cached.courses
    metrics.value = cached.metrics
    loading.value = false
  } else {
    loading.value = true
  }
  error.value = ''

  try {
    const overview = await getCourseOverview(owner, signal, authState.accessToken || undefined)
    if (signal.aborted || authState.user?.id !== owner) return
    if (overview) {
      courseSnapshot.write(owner, overview)
      courses.value = overview.courses
      metrics.value = overview.metrics
    }
  } catch (err) {
    if (!signal.aborted && !cached) {
      error.value = err instanceof Error ? err.message : 'Could not load courses.'
    }
  } finally {
    if (!signal.aborted) loading.value = false
  }
}

onMounted(() => {
  void load()
})

onUnmounted(() => {
  controller?.abort()
})
</script>

<template>
  <AppShell breadcrumb="Workspace / My courses">
    <header class="flex flex-wrap items-start justify-between gap-4">
      <div>
        <h1 class="text-2xl font-semibold tracking-tight text-[var(--ink-gray-9)]">My courses</h1>
        <p class="mt-1 text-sm text-[var(--ink-gray-6)]">
          Protected Frappe UI shell using batched overview, single-token reuse, abort cancellation, and 60s in-memory snapshot.
        </p>
      </div>
      <Button variant="outline" label="Refresh" :loading="loading" @click="load">
        <template #prefix>
          <RefreshCw :size="14" />
        </template>
      </Button>
    </header>

    <Alert v-if="error" class="mt-5" theme="red" title="Could not load courses" :description="error" />

    <div v-else-if="loading" class="mt-6 grid gap-3 sm:grid-cols-2 lg:grid-cols-3" role="status" aria-label="Loading courses">
      <div
        v-for="i in 3"
        :key="i"
        class="rounded-xl border border-[var(--outline-gray-1)] bg-[var(--surface-base)] p-4"
      >
        <div class="skeleton-block h-4 w-20" />
        <div class="skeleton-block mt-3 h-5 w-3/4" />
        <div class="skeleton-block mt-3 h-3 w-28" />
      </div>
    </div>

    <div v-else-if="courses.length === 0" class="mt-6 rounded-xl border border-dashed border-[var(--outline-gray-2)] bg-[var(--surface-base)] p-10 text-center">
      <p class="text-sm font-medium text-[var(--ink-gray-9)]">No courses yet</p>
      <p class="mt-1 text-xs text-[var(--ink-gray-6)]">Full create, search, sort, and card redesign land in Milestone 4.</p>
    </div>

    <div v-else class="mt-6 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
      <article
        v-for="course in courses"
        :key="course.id"
        class="flex flex-col rounded-xl border border-[var(--outline-gray-1)] bg-[var(--surface-base)] p-4"
      >
        <div class="flex items-center justify-between gap-2">
          <Badge theme="gray" variant="subtle" :label="course.code || 'Course'" />
          <span class="text-xs text-[var(--ink-gray-5)]">
            {{ metrics[course.id]?.documents ?? '—' }} docs
          </span>
        </div>
        <h2 class="mt-3 text-base font-semibold text-[var(--ink-gray-9)]">{{ course.name }}</h2>
        <div class="mt-4">
          <Button variant="subtle" label="Open course" @click="router.push(`/courses/${encodeURIComponent(course.id)}`)">
            <template #suffix>
              <ArrowRight :size="14" />
            </template>
          </Button>
        </div>
      </article>
    </div>
  </AppShell>
</template>
