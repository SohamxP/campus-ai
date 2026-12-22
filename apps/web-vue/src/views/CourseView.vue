<script setup lang="ts">
import { onMounted, onUnmounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { Alert, Badge, Button } from 'frappe-ui'
import { ArrowLeft } from '@lucide/vue'
import AppShell from '@/components/AppShell.vue'
import { authState } from '@/stores/auth'
import { getCourseWorkspace, type Course, type DocumentItem } from '@/lib/api'
import { courseSnapshot } from '@/lib/course-snapshot.mjs'

const props = defineProps<{ courseId: string }>()
const router = useRouter()

const course = ref<Course | null>(null)
const documents = ref<DocumentItem[]>([])
const loading = ref(true)
const error = ref('')
let controller: AbortController | null = null

async function load(id: string) {
  const owner = authState.user?.id
  if (!owner) return
  controller?.abort()
  controller = new AbortController()
  const signal = controller.signal

  // Seed header immediately from verified single-account snapshot (M1 carry-over).
  const seeded = courseSnapshot.readCourse(owner, id)
  if (seeded) course.value = seeded
  loading.value = !seeded
  error.value = ''

  try {
    const result = await getCourseWorkspace(id, owner, signal, authState.accessToken || undefined)
    if (signal.aborted || authState.user?.id !== owner) return
    course.value = result.course
    documents.value = result.documents
  } catch (err) {
    if (!signal.aborted) {
      error.value = err instanceof Error ? err.message : 'Could not load course.'
    }
  } finally {
    if (!signal.aborted) loading.value = false
  }
}

onMounted(() => void load(props.courseId))
watch(() => props.courseId, id => void load(id))
onUnmounted(() => controller?.abort())
</script>

<template>
  <AppShell :breadcrumb="course?.name || 'Course workspace'">
    <Button variant="ghost" label="Back to courses" @click="router.push('/')">
      <template #prefix>
        <ArrowLeft :size="14" />
      </template>
    </Button>

    <Alert v-if="error" class="mt-4" theme="red" title="Could not load course" :description="error" />

    <section v-else class="mt-4 rounded-xl border border-[var(--outline-gray-1)] bg-[var(--surface-base)] p-6">
      <div v-if="loading && !course" class="space-y-3" role="status" aria-label="Loading course">
        <div class="skeleton-block h-4 w-24" />
        <div class="skeleton-block h-7 w-64" />
      </div>
      <template v-else-if="course">
        <Badge theme="gray" variant="subtle" :label="course.code || 'Course'" />
        <h1 class="mt-2 text-2xl font-semibold text-[var(--ink-gray-9)]">{{ course.name }}</h1>
        <p class="mt-2 text-sm text-[var(--ink-gray-6)]">
          {{ documents.length }} document{{ documents.length === 1 ? '' : 's' }} loaded via batched workspace endpoint.
          Conversational study workspace arrives in Milestone 5.
        </p>
      </template>
    </section>
  </AppShell>
</template>
