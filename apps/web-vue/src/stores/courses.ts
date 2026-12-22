import { reactive } from 'vue'
import {
  getCourseOverview,
  getDocuments,
  getMastery,
  listCourses,
  type Course,
  type CourseMetrics,
  type CourseOverview,
} from '@/lib/api'
import { courseSnapshot } from '@/lib/course-snapshot.mjs'
import { createCourseLoader } from '@/lib/course-service.mjs'
import { readRecentIds, recordRecent, writeRecentIds } from '@/lib/dashboard.mjs'

type CoursesState = {
  ownerId: string
  courses: Course[]
  metrics: Record<string, CourseMetrics>
  recentIds: string[]
  loading: boolean
  refreshing: boolean
  metricsPending: boolean
  error: string
  staleNotice: string
}

export const coursesState = reactive<CoursesState>({
  ownerId: '',
  courses: [],
  metrics: {},
  recentIds: [],
  loading: false,
  refreshing: false,
  metricsPending: false,
  error: '',
  staleNotice: '',
})

export const courseLoader = createCourseLoader({
  snapshot: courseSnapshot,
  getCourseOverview,
  listCourses,
  getDocuments,
  getMastery,
})

function syncOwner(ownerId: string) {
  if (coursesState.ownerId === ownerId) return
  courseLoader.cancelOwner(coursesState.ownerId)
  coursesState.ownerId = ownerId
  coursesState.courses = []
  coursesState.metrics = {}
  coursesState.error = ''
  coursesState.staleNotice = ''
  coursesState.loading = false
  coursesState.refreshing = false
  coursesState.metricsPending = false
  coursesState.recentIds = ownerId && typeof window !== 'undefined'
    ? readRecentIds(ownerId, window.localStorage)
    : []
}

export function clearCoursesState() {
  courseLoader.clear()
  coursesState.ownerId = ''
  coursesState.courses = []
  coursesState.metrics = {}
  coursesState.recentIds = []
  coursesState.loading = false
  coursesState.refreshing = false
  coursesState.metricsPending = false
  coursesState.error = ''
  coursesState.staleNotice = ''
}

export function setCoursesSnapshot(ownerId: string, overview: CourseOverview) {
  if (!ownerId) return
  syncOwner(ownerId)
  courseLoader.writeCached(ownerId, overview)
  coursesState.courses = overview.courses
  coursesState.metrics = overview.metrics
  coursesState.loading = false
  coursesState.refreshing = false
  coursesState.metricsPending = false
  coursesState.error = ''
  coursesState.staleNotice = ''
}

export function markCourseOpened(ownerId: string, courseId: string) {
  if (!ownerId || !courseId) return
  syncOwner(ownerId)
  const next = recordRecent(coursesState.recentIds, courseId)
  coursesState.recentIds = next
  if (typeof window !== 'undefined') {
    writeRecentIds(ownerId, next, window.localStorage)
  }
}

export async function loadCoursesOverview(options: {
  ownerId: string
  accessToken?: string
  force?: boolean
  signal?: AbortSignal
}): Promise<{ deduplicated: boolean; usedCache: boolean }> {
  const { ownerId, accessToken, force = false, signal } = options
  if (!ownerId) return { deduplicated: false, usedCache: false }

  syncOwner(ownerId)

  const cached = courseLoader.readCached(ownerId)
  if (cached) {
    coursesState.courses = cached.courses
    coursesState.metrics = cached.metrics
    coursesState.loading = false
    coursesState.refreshing = true
    coursesState.metricsPending = false
    performance.mark?.('campus:dashboard-primary')
  } else {
    coursesState.loading = true
    coursesState.refreshing = false
    coursesState.metricsPending = false
  }
  coursesState.error = ''
  coursesState.staleNotice = ''

  let emittedPrimary = Boolean(cached)

  try {
    const result = await courseLoader.loadOverview({
      owner: ownerId,
      accessToken,
      force,
      signal,
      onPrimary(items) {
        if (coursesState.ownerId !== ownerId) return
        coursesState.courses = items
        coursesState.loading = false
        coursesState.metricsPending = true
        if (!emittedPrimary) {
          emittedPrimary = true
          performance.mark?.('campus:dashboard-primary')
        }
      },
      onMetrics(nextMetrics) {
        if (coursesState.ownerId !== ownerId) return
        coursesState.metrics = nextMetrics
        coursesState.metricsPending = false
      },
    })

    if (coursesState.ownerId !== ownerId || signal?.aborted) {
      return { deduplicated: result.deduplicated, usedCache: Boolean(cached) }
    }

    if (result.data) {
      coursesState.courses = result.data.courses
      coursesState.metrics = result.data.metrics
      coursesState.metricsPending = false
      performance.mark?.('campus:dashboard-complete')
    }
    coursesState.loading = false
    coursesState.refreshing = false
    return { deduplicated: result.deduplicated, usedCache: Boolean(cached) }
  } catch (err) {
    if (err instanceof DOMException && err.name === 'AbortError') {
      return { deduplicated: false, usedCache: Boolean(cached) }
    }
    if (coursesState.ownerId !== ownerId || signal?.aborted) {
      return { deduplicated: false, usedCache: Boolean(cached) }
    }
    const message = err instanceof Error ? err.message : 'Could not load your courses. Check your connection and try again.'
    if (cached) {
      coursesState.staleNotice = 'Showing recently loaded courses. Background refresh failed; try again.'
    } else {
      coursesState.error = message
    }
    coursesState.loading = false
    coursesState.refreshing = false
    coursesState.metricsPending = false
    return { deduplicated: false, usedCache: Boolean(cached) }
  }
}

export function applyCourseCreated(ownerId: string, course: Course) {
  if (coursesState.ownerId !== ownerId) return
  const nextCourses = [course, ...coursesState.courses.filter(c => c.id !== course.id)]
  const nextMetrics: Record<string, CourseMetrics> = {
    ...coursesState.metrics,
    [course.id]: { documents: 0, attempts: 0, accuracy: null },
  }
  courseLoader.clear()
  coursesState.courses = nextCourses
  coursesState.metrics = nextMetrics
  courseLoader.writeCached(ownerId, { courses: nextCourses, metrics: nextMetrics })
}

export function applyCourseUpdated(ownerId: string, course: Course) {
  if (coursesState.ownerId !== ownerId) return
  const nextCourses = coursesState.courses.map(c => (c.id === course.id ? course : c))
  const nextMetrics = { ...coursesState.metrics }
  courseLoader.clear()
  coursesState.courses = nextCourses
  coursesState.metrics = nextMetrics
  courseLoader.writeCached(ownerId, { courses: nextCourses, metrics: nextMetrics })
}

export function applyCourseDeleted(ownerId: string, courseId: string) {
  if (coursesState.ownerId !== ownerId) return
  const nextCourses = coursesState.courses.filter(c => c.id !== courseId)
  const nextMetrics = { ...coursesState.metrics }
  delete nextMetrics[courseId]
  const nextRecent = coursesState.recentIds.filter(id => id !== courseId)
  coursesState.recentIds = nextRecent
  if (typeof window !== 'undefined') {
    writeRecentIds(ownerId, nextRecent, window.localStorage)
  }
  courseLoader.clear()
  coursesState.courses = nextCourses
  coursesState.metrics = nextMetrics
  courseLoader.writeCached(ownerId, { courses: nextCourses, metrics: nextMetrics })
}
