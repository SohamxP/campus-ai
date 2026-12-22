import type { Course, MasteryItem } from './api'

export type CourseTone = 'blue' | 'green' | 'amber' | 'violet'
export type CourseSort = 'newest' | 'name' | 'recent'

export function filterCourses(
  courses: Course[],
  query: string,
  sort?: CourseSort,
  recent?: string[],
): Course[]

export function recordRecent(recent: string[], id: string): string[]
export function validateCourse(name: string, code: string): string
export function summarizeMastery(items: MasteryItem[]): { attempts: number; accuracy: number | null }
export function courseTone(id: string): CourseTone
export function formatDocCount(count: number | null | undefined): string
export function readRecentIds(ownerId: string, storage?: Storage | null): string[]
export function writeRecentIds(ownerId: string, ids: string[], storage?: Storage | null): void
