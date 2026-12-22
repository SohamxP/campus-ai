export function filterCourses(courses, query, sort = 'newest', recent = []) {
  const q = query.trim().toLowerCase()
  const selected = courses.filter(
    c => !q || [c.name, c.code ?? ''].some(v => v.toLowerCase().includes(q)),
  )
  if (sort === 'name') {
    return [...selected].sort((a, b) => a.name.localeCompare(b.name))
  }
  if (sort === 'recent') {
    const order = new Map(recent.map((id, i) => [id, i]))
    return [...selected].sort(
      (a, b) =>
        (order.get(a.id) ?? Infinity) - (order.get(b.id) ?? Infinity) ||
        Date.parse(b.created_at) - Date.parse(a.created_at),
    )
  }
  return [...selected].sort((a, b) => Date.parse(b.created_at) - Date.parse(a.created_at))
}

export function recordRecent(recent, id) {
  return [id, ...recent.filter(value => value !== id)].slice(0, 12)
}

export function validateCourse(name, code) {
  if (!name.trim()) return 'Enter a course name.'
  if (name.trim().length > 120) return 'Course names must be 120 characters or fewer.'
  if (code.trim().length > 40) return 'Course codes must be 40 characters or fewer.'
  return ''
}

export function summarizeMastery(items) {
  const attempts = items.reduce((total, item) => total + Math.max(0, item.attempts), 0)
  const correct = items.reduce((total, item) => total + Math.max(0, item.correct), 0)
  return { attempts, accuracy: attempts ? Math.round(Math.min(1, correct / attempts) * 100) : null }
}

const COURSE_TONES = ['blue', 'green', 'amber', 'violet']

/** Deterministic subtle Frappe UI tone per course ID (matches Badge & Avatar themes). */
export function courseTone(id) {
  const hash = Array.from(String(id)).reduce((sum, char) => sum + char.charCodeAt(0), 0)
  return COURSE_TONES[hash % COURSE_TONES.length]
}

export function formatDocCount(count) {
  if (count == null) return '— documents'
  return `${count} ${count === 1 ? 'document' : 'documents'}`
}

export function readRecentIds(ownerId, storage) {
  if (!ownerId || !storage) return []
  try {
    const raw = JSON.parse(storage.getItem(`campusai-recent:${ownerId}`) || '[]')
    return Array.isArray(raw) ? raw.filter(v => typeof v === 'string').slice(0, 12) : []
  } catch {
    return []
  }
}

export function writeRecentIds(ownerId, ids, storage) {
  if (!ownerId || !storage) return
  try {
    const clean = Array.isArray(ids) ? ids.filter(v => typeof v === 'string').slice(0, 12) : []
    storage.setItem(`campusai-recent:${ownerId}`, JSON.stringify(clean))
  } catch {
    // Ignore storage quota / privacy mode errors.
  }
}
