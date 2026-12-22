import type { Course, CourseMetrics, CourseOverview, DocumentItem, MasteryItem } from './api'

type Snapshot = {
  read(owner: string): CourseOverview | null
  readCourse(owner: string, courseId: string): Course | null
  write(owner: string, value: CourseOverview): void
  clear(): void
}

export type LoadOverviewOptions = {
  owner: string
  accessToken?: string
  force?: boolean
  signal?: AbortSignal
  onPrimary?: (courses: Course[]) => void
  onMetrics?: (metrics: Record<string, CourseMetrics>) => void
}

export type LoadOverviewResult = {
  cached: CourseOverview | null
  data: CourseOverview | null
  deduplicated: boolean
}

export type CourseLoader = {
  loadOverview(options: LoadOverviewOptions): Promise<LoadOverviewResult>
  readCached(owner: string): CourseOverview | null
  readCourse(owner: string, courseId: string): Course | null
  writeCached(owner: string, overview: CourseOverview): void
  cancelOwner(owner: string): void
  clear(): void
  hasInflight(): boolean
}

export function createCourseLoader(deps: {
  snapshot: Snapshot
  getCourseOverview: (ownerId: string, signal?: AbortSignal, accessToken?: string) => Promise<CourseOverview | null>
  listCourses: (signal?: AbortSignal, accessToken?: string) => Promise<Course[]>
  getDocuments: (courseId: string, signal?: AbortSignal, accessToken?: string) => Promise<DocumentItem[]>
  getMastery: (courseId: string, signal?: AbortSignal, accessToken?: string) => Promise<MasteryItem[]>
  batchSize?: number
}): CourseLoader
