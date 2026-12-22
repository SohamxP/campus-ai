import { AI_API_URL } from './env'
import { getSupabase } from './supabase'
import { conversationBody, validateReply } from './study'
import { readSse } from './stream-events.mjs'

export type Course = {
  id: string
  user_id: string
  name: string
  code: string | null
  created_at: string
}

export type DocumentItem = {
  id: string
  course_id: string
  filename: string
  page_count: number
  status: string
  created_at: string
}

export type Source = {
  chunk_id: string
  document_id: string
  filename: string
  page_number: number
  rrf_score: number
  reranker_score: number | null
}

export type CourseMetrics = {
  documents: number | null
  attempts: number | null
  accuracy: number | null
}

export type CourseOverview = {
  courses: Course[]
  metrics: Record<string, CourseMetrics>
}

export type Flashcard = {
  id?: string
  front: string
  back: string
  topic: string
  source_page: number
}

export type QuizQuestion = {
  id: string
  question: string
  options: string[]
  explanation?: string
  topic: string
  source_page: number
}

export type QuizAnswerResult = {
  is_correct: boolean
  correct_answer: string
  explanation: string
  topic: string
}

export type MasteryItem = {
  topic: string
  attempts: number
  correct: number
  mastery_score: number
}

export type AdaptiveFocus = {
  topic: string
  count: number
  difficulty: 'fundamentals' | 'conceptual' | 'application'
}

export type AdaptivePlan = {
  focus: AdaptiveFocus[]
  general_count: number
}

export type TopicRecommendation = {
  topic: string
  distinct_questions: number
  estimated_mastery: number
  level: 'insufficient_evidence' | 'needs_practice' | 'developing' | 'strong'
  difficulty: string
  review_due: boolean
  review_in_days: number
  priority: number
}

export type StudyPlan = {
  topics: TopicRecommendation[]
  next_quiz: AdaptivePlan
}

export type ReviewRating = 'again' | 'hard' | 'good' | 'easy'
export type DueFlashcard = Flashcard & { id: string; due_at: string | null; version: number }
export type ReviewState = { due_at: string; interval_minutes: number; version: number; last_rating: ReviewRating }

export type ConversationTurn = { question: string; answer: string; mode: 'standalone' | 'followup' }
export type SavedChat = { id: string; title: string; revision: number; updated_at: string }
export type AnswerBlock = { kind: 'paragraph' | 'heading' | 'bullet' | 'step' | 'code' | 'background'; text: string }
export type SourceExcerpt = { chunk_id: string; document_id: string; filename: string; page_number: number; excerpt: string }
export type ConversationReply = {
  blocks?: AnswerBlock[]
  question: string
  answer: string
  sources: Source[]
  context_mode: 'standalone' | 'followup'
  context_turns: number
  citation_status?: 'invalid_markers' | 'references_valid' | 'no_citations'
  cited_source_numbers?: number[]
  conversation?: SavedChat
}

// Reuses a single caller-supplied access token across a request burst (M1 optimization).
async function authHeaders(accessToken?: string): Promise<Record<string, string>> {
  if (accessToken) return { Authorization: `Bearer ${accessToken}` }
  const { data: { session } } = await getSupabase().auth.getSession()
  return session?.access_token ? { Authorization: `Bearer ${session.access_token}` } : {}
}

async function ownedHeaders(ownerId: string, accessToken?: string): Promise<Record<string, string>> {
  if (accessToken) return { Authorization: `Bearer ${accessToken}` }
  const { data: { session } } = await getSupabase().auth.getSession()
  if (!session || session.user.id !== ownerId) {
    throw new Error('Your session changed. Sign in again.')
  }
  return { Authorization: `Bearer ${session.access_token}` }
}

async function routeMissing(response: Response): Promise<boolean> {
  if (response.status !== 404) return false
  const data = await response.clone().json().catch(() => null)
  return data?.detail === 'Not Found'
}

export class StudyRequestError extends Error {}

async function studyError(response: Response, fallback: string): Promise<never> {
  let detail: unknown
  try { detail = (await response.json()).detail } catch { /* ignore non-JSON body */ }
  if ([400, 401, 404, 409, 429, 502, 503].includes(response.status) && typeof detail === 'string' && detail.length <= 300) {
    throw new StudyRequestError(detail)
  }
  throw new StudyRequestError(`${fallback} (HTTP ${response.status}).`)
}

export async function listCourses(signal?: AbortSignal, accessToken?: string): Promise<Course[]> {
  const response = await fetch(`${AI_API_URL}/courses`, { cache: 'no-store', signal, headers: await authHeaders(accessToken) })
  if (!response.ok) throw new Error('Could not load your courses.')
  const data = await response.json()
  return data.courses
}

export async function createCourse(name: string, code: string, accessToken?: string): Promise<Course> {
  const response = await fetch(`${AI_API_URL}/courses`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', ...(await authHeaders(accessToken)) },
    body: JSON.stringify({ name, code: code || null }),
  })
  if (!response.ok) throw new Error('Failed to create course')
  return response.json()
}

export async function updateCourse(courseId: string, name: string, code: string, accessToken?: string): Promise<Course> {
  const response = await fetch(`${AI_API_URL}/courses/${encodeURIComponent(courseId)}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json', ...(await authHeaders(accessToken)) },
    body: JSON.stringify({ name, code: code || null }),
  })
  if (response.status === 405) throw new Error('Course editing requires the updated backend.')
  if (!response.ok) throw new Error('Could not save course changes.')
  return response.json()
}

export async function removeCourse(courseId: string, accessToken?: string): Promise<void> {
  const response = await fetch(`${AI_API_URL}/courses/${encodeURIComponent(courseId)}`, {
    method: 'DELETE',
    headers: await authHeaders(accessToken),
  })
  if (!response.ok) throw new Error('Could not delete this course.')
}

export async function getCourse(courseId: string, signal?: AbortSignal, accessToken?: string): Promise<Course> {
  const response = await fetch(`${AI_API_URL}/courses/${encodeURIComponent(courseId)}`, {
    cache: 'no-store',
    signal,
    headers: await authHeaders(accessToken),
  })
  if (!response.ok) throw new Error('Failed to load course')
  return response.json()
}

export async function getDocuments(courseId: string, signal?: AbortSignal, accessToken?: string): Promise<DocumentItem[]> {
  const response = await fetch(`${AI_API_URL}/courses/${encodeURIComponent(courseId)}/documents`, {
    cache: 'no-store',
    signal,
    headers: await authHeaders(accessToken),
  })
  if (!response.ok) throw new Error('Failed to load documents')
  const data = await response.json()
  if (data.documents.some((doc: DocumentItem) => doc.course_id !== courseId)) throw new Error('Course ownership mismatch.')
  return data.documents
}

export async function uploadDocument(courseId: string, file: File, accessToken?: string, signal?: AbortSignal): Promise<{ document_id: string; course_id: string; status: string }> {
  const formData = new FormData()
  formData.append('file', file.type ? file : new File([file], file.name, { type: 'application/pdf' }))
  const response = await fetch(`${AI_API_URL}/courses/${encodeURIComponent(courseId)}/documents`, {
    method: 'POST',
    headers: await authHeaders(accessToken),
    signal,
    body: formData,
  })
  if (!response.ok) return studyError(response, 'Could not upload this PDF')
  return response.json()
}

export async function deleteDocument(documentId: string, accessToken?: string, signal?: AbortSignal): Promise<void> {
  const response = await fetch(`${AI_API_URL}/documents/${encodeURIComponent(documentId)}`, {
    method: 'DELETE',
    signal,
    headers: await authHeaders(accessToken),
  })
  if (!response.ok) return studyError(response, 'Could not delete this document')
}

export async function getMastery(courseId: string, signal?: AbortSignal, accessToken?: string): Promise<MasteryItem[]> {
  const response = await fetch(`${AI_API_URL}/courses/${encodeURIComponent(courseId)}/mastery`, {
    signal,
    headers: await authHeaders(accessToken),
  })
  if (!response.ok) return studyError(response, 'Failed to load mastery data')
  const data = await response.json()
  return data.mastery
}

export async function getCourseOverview(ownerId: string, signal?: AbortSignal, accessToken?: string): Promise<CourseOverview | null> {
  const response = await fetch(`${AI_API_URL}/courses/dashboard/overview`, {
    cache: 'no-store',
    signal,
    headers: await ownedHeaders(ownerId, accessToken),
  })
  if (await routeMissing(response)) return null
  if (!response.ok) return studyError(response, 'Could not load courses')
  const result: CourseOverview = await response.json()
  if (result.courses.some(course => course.user_id !== ownerId)) throw new Error('Course ownership mismatch.')
  return result
}

export async function getCourseWorkspace(
  courseId: string,
  ownerId: string,
  signal?: AbortSignal,
  accessToken?: string,
): Promise<{ course: Course; documents: DocumentItem[] }> {
  const response = await fetch(`${AI_API_URL}/courses/${encodeURIComponent(courseId)}/workspace`, {
    cache: 'no-store',
    signal,
    headers: await ownedHeaders(ownerId, accessToken),
  })
  if (await routeMissing(response)) {
    const token = accessToken || (await getSupabase().auth.getSession()).data.session?.access_token
    const [course, documents] = await Promise.all([
      getCourse(courseId, signal, token),
      getDocuments(courseId, signal, token),
    ])
    if (course.user_id !== ownerId || course.id !== courseId) throw new Error('Course ownership mismatch.')
    return { course, documents }
  }
  if (!response.ok) return studyError(response, 'Could not load course')
  const result: { course: Course; documents: DocumentItem[] } = await response.json()
  if (result.course.user_id !== ownerId || result.course.id !== courseId || result.documents.some(d => d.course_id !== courseId)) {
    throw new Error('Course ownership mismatch.')
  }
  return result
}

export async function streamConversation(
  courseId: string,
  question: string,
  turns: ConversationReply[],
  mode: 'auto' | 'standalone' | 'followup',
  ownerId: string,
  saved: SavedChat | undefined,
  signal: AbortSignal,
  onDelta: (text: string) => void,
  onStatus: (stage: string) => void,
  accessToken?: string,
): Promise<ConversationReply> {
  const headers = await ownedHeaders(ownerId, accessToken)
  const body = JSON.stringify(conversationBody(courseId, question, mode, turns, saved))
  const response = await fetch(`${AI_API_URL}/query/conversation/stream`, {
    method: 'POST',
    signal,
    cache: 'no-store',
    headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream', ...headers },
    body,
  })
  if (response.status === 404 || response.status === 405) {
    if (signal.aborted) throw new DOMException('Aborted', 'AbortError')
    if (response.status === 404) {
      const body = await response.clone().json().catch(() => null)
      if (body?.detail !== 'Not Found') return studyError(response, 'Course not found')
    }
    const fallbackRes = await fetch(`${AI_API_URL}/query/conversation`, {
      method: 'POST',
      signal,
      headers: { 'Content-Type': 'application/json', ...headers },
      body,
    })
    if (!fallbackRes.ok) return studyError(fallbackRes, 'Could not generate conversation answer')
    return validateReply(await fallbackRes.json(), saved)
  }
  if (!response.ok) return studyError(response, 'Could not start answer')
  if (!response.body || !response.headers.get('content-type')?.includes('text/event-stream')) {
    throw new Error('Streaming response unavailable.')
  }
  let result: ConversationReply | undefined
  await readSse(response.body, (kind, data) => {
    if (!data || typeof data !== 'object' || result) throw new Error('Invalid answer stream.')
    if (kind === 'status' && typeof data.stage === 'string') return onStatus(data.stage)
    if (kind === 'delta' && typeof data.text === 'string') return onDelta(data.text)
    if (kind === 'error') throw new Error(typeof data.message === 'string' ? data.message : 'Answer interrupted.')
    if (kind !== 'complete') throw new Error('Unexpected answer event.')
    result = validateReply(data as unknown as ConversationReply, saved)
  }, signal)
  if (!result) throw new Error('Answer interrupted before completion.')
  return result
}

export async function getSourceExcerpt(courseId: string, chunkId: string, ownerId: string, signal: AbortSignal, accessToken?: string): Promise<SourceExcerpt> {
  const response = await fetch(`${AI_API_URL}/query/courses/${encodeURIComponent(courseId)}/sources/${encodeURIComponent(chunkId)}`, {
    signal,
    cache: 'no-store',
    headers: await ownedHeaders(ownerId, accessToken),
  })
  if (!response.ok) return studyError(response, 'Source unavailable')
  return response.json()
}

export async function getFlashcards(courseId: string, accessToken?: string, signal?: AbortSignal): Promise<Flashcard[]> {
  const response = await fetch(`${AI_API_URL}/courses/${encodeURIComponent(courseId)}/flashcards`, { signal, cache: 'no-store', headers: await authHeaders(accessToken) })
  if (!response.ok) return studyError(response, 'Failed to load flashcards')
  return (await response.json()).flashcards
}

export async function generateFlashcards(courseId: string, count = 5, accessToken?: string, signal?: AbortSignal): Promise<Flashcard[]> {
  const response = await fetch(`${AI_API_URL}/courses/${encodeURIComponent(courseId)}/flashcards/generate`, {
    method: 'POST',
    signal,
    headers: { 'Content-Type': 'application/json', ...(await authHeaders(accessToken)) },
    body: JSON.stringify({ count }),
  })
  if (!response.ok) return studyError(response, 'Failed to generate flashcards')
  return (await response.json()).flashcards
}

export async function getDueFlashcards(courseId: string, accessToken?: string, signal?: AbortSignal): Promise<{ cards: DueFlashcard[]; due_count: number }> {
  const response = await fetch(`${AI_API_URL}/courses/${encodeURIComponent(courseId)}/flashcards/due`, {
    cache: 'no-store',
    signal,
    headers: await authHeaders(accessToken),
  })
  if (!response.ok) return studyError(response, 'Could not load due flashcards')
  return response.json()
}

export async function rateFlashcard(courseId: string, card: DueFlashcard, rating: ReviewRating, requestId: string, accessToken?: string, signal?: AbortSignal): Promise<ReviewState> {
  const response = await fetch(`${AI_API_URL}/courses/${encodeURIComponent(courseId)}/flashcards/${encodeURIComponent(card.id)}/review`, {
    method: 'POST',
    signal,
    headers: { 'Content-Type': 'application/json', ...(await authHeaders(accessToken)) },
    body: JSON.stringify({ rating, expected_version: card.version, request_id: requestId }),
  })
  if (!response.ok) return studyError(response, 'Could not save review')
  return response.json()
}

export async function getQuiz(courseId: string, accessToken?: string, signal?: AbortSignal): Promise<QuizQuestion[]> {
  const response = await fetch(`${AI_API_URL}/courses/${encodeURIComponent(courseId)}/quiz`, { signal, cache: 'no-store', headers: await authHeaders(accessToken) })
  if (!response.ok) return studyError(response, 'Failed to load quiz')
  return (await response.json()).questions
}

export async function generateQuiz(courseId: string, count = 5, accessToken?: string, signal?: AbortSignal): Promise<QuizQuestion[]> {
  const response = await fetch(`${AI_API_URL}/courses/${encodeURIComponent(courseId)}/quiz/generate`, {
    method: 'POST',
    signal,
    headers: { 'Content-Type': 'application/json', ...(await authHeaders(accessToken)) },
    body: JSON.stringify({ count }),
  })
  if (!response.ok) return studyError(response, 'Failed to generate quiz')
  return (await response.json()).questions
}

export async function generateAdaptiveQuiz(courseId: string, count = 5, accessToken?: string, signal?: AbortSignal): Promise<{ questions: QuizQuestion[]; plan: AdaptivePlan; personalized: boolean }> {
  const response = await fetch(`${AI_API_URL}/courses/${encodeURIComponent(courseId)}/quiz/adaptive`, {
    method: 'POST',
    signal,
    headers: { 'Content-Type': 'application/json', ...(await authHeaders(accessToken)) },
    body: JSON.stringify({ count }),
  })
  if (!response.ok) return studyError(response, 'Adaptive quiz generation failed')
  return response.json()
}

export async function submitQuizAnswer(questionId: string, selectedAnswer: string, accessToken?: string, signal?: AbortSignal): Promise<QuizAnswerResult> {
  const response = await fetch(`${AI_API_URL}/quiz/${encodeURIComponent(questionId)}/answer`, {
    method: 'POST',
    signal,
    headers: { 'Content-Type': 'application/json', ...(await authHeaders(accessToken)) },
    body: JSON.stringify({ selected_answer: selectedAnswer }),
  })
  if (!response.ok) {
    if (response.status >= 500) throw new Error('Grade unconfirmed.')
    return studyError(response, 'Failed to submit quiz answer')
  }
  const grade = await response.json()
  if (typeof grade?.is_correct !== 'boolean' || typeof grade.correct_answer !== 'string') {
    throw new Error('Grade unconfirmed.')
  }
  return grade
}

export async function getStudyPlan(courseId: string, accessToken?: string, signal?: AbortSignal): Promise<StudyPlan> {
  const response = await fetch(`${AI_API_URL}/courses/${encodeURIComponent(courseId)}/study-plan`, {
    cache: 'no-store',
    signal,
    headers: await authHeaders(accessToken),
  })
  if (!response.ok) return studyError(response, 'Could not load personalized study plan')
  return response.json()
}

async function savedChatRequest<T>(courseId: string, ownerId: string, method: string, id: string | undefined, accessToken?: string, signal?: AbortSignal): Promise<T> {
  const response = await fetch(
    `${AI_API_URL}/query/courses/${encodeURIComponent(courseId)}/conversations${id ? '/' + encodeURIComponent(id) : ''}`,
    { method, signal, cache: 'no-store', headers: await ownedHeaders(ownerId, accessToken) },
  )
  if (!response.ok) return studyError(response, 'Saved conversations unavailable')
  return response.json()
}

export const listSavedChats = (courseId: string, ownerId: string, accessToken?: string, signal?: AbortSignal) =>
  savedChatRequest<{ conversations: SavedChat[] }>(courseId, ownerId, 'GET', undefined, accessToken, signal)
export const createSavedChat = (courseId: string, ownerId: string, accessToken?: string, signal?: AbortSignal) =>
  savedChatRequest<SavedChat>(courseId, ownerId, 'POST', undefined, accessToken, signal)
export const loadSavedChat = (courseId: string, ownerId: string, id: string, accessToken?: string, signal?: AbortSignal) =>
  savedChatRequest<SavedChat & { turns: ConversationReply[] }>(courseId, ownerId, 'GET', id, accessToken, signal)
export const deleteSavedChat = (courseId: string, ownerId: string, id: string, accessToken?: string, signal?: AbortSignal) =>
  savedChatRequest<{ deleted: boolean }>(courseId, ownerId, 'DELETE', id, accessToken, signal)
