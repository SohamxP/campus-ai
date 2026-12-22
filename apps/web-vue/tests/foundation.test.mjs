import test from 'node:test'
import assert from 'node:assert/strict'
import { createCourseSnapshot } from '../src/lib/course-snapshot.mjs'
import { filterCourses, validateCourse, summarizeMastery } from '../src/lib/dashboard.mjs'
import { normalizeEmail, recoveryTokens, shouldDetectSessionInUrl, validateNewPassword } from '../src/lib/auth-flow.mjs'

test('course snapshot isolates accounts, enforces TTL, and supports readCourse', () => {
  let now = 0
  const cache = createCourseSnapshot(60, () => now)
  const overview = { courses: [{ id: 'c1', user_id: 'alice', name: 'Algorithms' }], metrics: {} }
  cache.write('alice', overview)
  assert.deepEqual(cache.readCourse('alice', 'c1'), overview.courses[0])
  assert.equal(cache.readCourse('bob', 'c1'), null)
  now = 60
  assert.equal(cache.read('alice'), null)
})

test('dashboard helpers filter, validate, and summarize mastery', () => {
  const courses = [
    { id: '1', name: 'Linear Algebra', code: 'MATH 3330', created_at: '2026-01-01T00:00:00Z' },
    { id: '2', name: 'Databases', code: 'CSE 3330', created_at: '2026-01-02T00:00:00Z' },
  ]
  assert.equal(filterCourses(courses, 'math').length, 1)
  assert.equal(validateCourse('', ''), 'Enter a course name.')
  assert.deepEqual(summarizeMastery([{ attempts: 4, correct: 3 }]), { attempts: 4, accuracy: 75 })
})

test('auth helpers normalize email, validate passwords, and parse recovery hash', () => {
  assert.equal(normalizeEmail('  User@Example.EDU '), 'user@example.edu')
  assert.equal(validateNewPassword('short', 'short'), 'Use at least 12 characters.')
  assert.deepEqual(recoveryTokens('#type=recovery&access_token=a&refresh_token=b'), {
    access_token: 'a',
    refresh_token: 'b',
  })
  assert.equal(recoveryTokens('#type=signup&access_token=a&refresh_token=b'), null)
  assert.equal(shouldDetectSessionInUrl('/auth', '#type=signup&access_token=a&refresh_token=b'), true)
  assert.equal(shouldDetectSessionInUrl('/auth/', '#type=signup&access_token=a'), true)
  assert.equal(shouldDetectSessionInUrl('/auth', '#type=recovery&access_token=a&refresh_token=b'), false)
  assert.equal(shouldDetectSessionInUrl('/auth/reset-password', '#type=recovery&access_token=a&refresh_token=b'), false)
  assert.equal(shouldDetectSessionInUrl('/auth/reset-password', '#type=signup&access_token=a'), false)
  assert.equal(shouldDetectSessionInUrl('/', '#type=signup&access_token=a'), false)
})
