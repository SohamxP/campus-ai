import test from 'node:test'
import assert from 'node:assert/strict'
import { createCourseSnapshot } from '../src/lib/course-snapshot.mjs'
import { createCourseLoader } from '../src/lib/course-service.mjs'
import {
  courseTone,
  filterCourses,
  formatDocCount,
  readRecentIds,
  recordRecent,
  summarizeMastery,
  validateCourse,
  writeRecentIds,
} from '../src/lib/dashboard.mjs'

function makeDeferred() {
  let resolve
  let reject
  const promise = new Promise((res, rej) => {
    resolve = res
    reject = rej
  })
  return { promise, resolve, reject }
}

function makeMemoryStorage() {
  const map = new Map()
  return {
    getItem: key => (map.has(key) ? map.get(key) : null),
    setItem: (key, value) => map.set(key, String(value)),
    removeItem: key => map.delete(key),
  }
}

const sampleAlice = {
  courses: [
    { id: 'c1', user_id: 'alice', name: 'Data Structures', code: 'CSE 3318', created_at: '2026-01-02T00:00:00Z' },
    { id: 'c2', user_id: 'alice', name: 'Linear Algebra', code: 'MATH 3330', created_at: '2026-01-01T00:00:00Z' },
  ],
  metrics: {
    c1: { documents: 5, attempts: 12, accuracy: 83 },
    c2: { documents: 3, attempts: 0, accuracy: null },
  },
}

test('dashboard validation, filtering, sorting, and formatting cover CRUD edge cases', () => {
  assert.equal(validateCourse('   ', ''), 'Enter a course name.')
  assert.equal(validateCourse('a'.repeat(121), ''), 'Course names must be 120 characters or fewer.')
  assert.equal(validateCourse('Algorithms', 'C'.repeat(41)), 'Course codes must be 40 characters or fewer.')
  assert.equal(validateCourse('Algorithms', 'CSE 3318'), '')

  const byNewest = filterCourses(sampleAlice.courses, '', 'newest')
  assert.deepEqual(byNewest.map(c => c.id), ['c1', 'c2'])

  const byName = filterCourses(sampleAlice.courses, '', 'name')
  assert.deepEqual(byName.map(c => c.id), ['c1', 'c2'])

  const byRecent = filterCourses(sampleAlice.courses, '', 'recent', ['c2', 'c1'])
  assert.deepEqual(byRecent.map(c => c.id), ['c2', 'c1'])

  const byCode = filterCourses(sampleAlice.courses, 'math', 'newest')
  assert.deepEqual(byCode.map(c => c.id), ['c2'])

  assert.equal(formatDocCount(null), '— documents')
  assert.equal(formatDocCount(0), '0 documents')
  assert.equal(formatDocCount(1), '1 document')
  assert.equal(formatDocCount(4), '4 documents')

  assert.ok(['blue', 'green', 'amber', 'violet'].includes(courseTone('c1')))
  assert.equal(courseTone('c1'), courseTone('c1'))

  assert.deepEqual(summarizeMastery([{ attempts: 0, correct: 0 }]), { attempts: 0, accuracy: null })
  assert.deepEqual(summarizeMastery([{ attempts: 4, correct: 3 }, { attempts: 6, correct: 5 }]), {
    attempts: 10,
    accuracy: 80,
  })
})

test('recent course history is isolated per user, bounded, and resilient to bad storage', () => {
  const storage = makeMemoryStorage()
  writeRecentIds('alice', ['c2', 'c1', 42, null], storage)
  writeRecentIds('bob', ['b1'], storage)

  assert.deepEqual(readRecentIds('alice', storage), ['c2', 'c1'])
  assert.deepEqual(readRecentIds('bob', storage), ['b1'])

  const updated = recordRecent(['c2', 'c1'], 'c1')
  assert.deepEqual(updated, ['c1', 'c2'])

  const capped = recordRecent(Array.from({ length: 15 }, (_, i) => `c${i}`), 'new')
  assert.equal(capped.length, 12)
  assert.equal(capped[0], 'new')

  storage.setItem('campusai-recent:broken', '{not-json')
  assert.deepEqual(readRecentIds('broken', storage), [])
})

test('course loader deduplicates concurrent requests for the same owner', async () => {
  const deferred = makeDeferred()
  let calls = 0

  const loader = createCourseLoader({
    snapshot: createCourseSnapshot(60_000),
    async getCourseOverview() {
      calls += 1
      return deferred.promise
    },
    listCourses: async () => [],
    getDocuments: async () => [],
    getMastery: async () => [],
  })

  const p1 = loader.loadOverview({ owner: 'alice', accessToken: 'tok-a' })
  const p2 = loader.loadOverview({ owner: 'alice', accessToken: 'tok-a' })

  assert.equal(calls, 1)
  assert.equal(loader.hasInflight(), true)

  deferred.resolve(sampleAlice)
  const [r1, r2] = await Promise.all([p1, p2])

  assert.equal(r1.deduplicated, false)
  assert.equal(r2.deduplicated, true)
  assert.deepEqual(r1.data, sampleAlice)
  assert.deepEqual(r2.data, sampleAlice)
  assert.equal(loader.hasInflight(), false)
})

test('ref-counted cancellation keeps shared request alive until last subscriber aborts', async () => {
  const deferred = makeDeferred()
  let networkSignal = null

  const loader = createCourseLoader({
    snapshot: createCourseSnapshot(60_000),
    async getCourseOverview(_owner, signal) {
      networkSignal = signal
      return deferred.promise
    },
    listCourses: async () => [],
    getDocuments: async () => [],
    getMastery: async () => [],
  })

  const c1 = new AbortController()
  const c2 = new AbortController()

  const p1 = loader.loadOverview({ owner: 'alice', signal: c1.signal })
  const p2 = loader.loadOverview({ owner: 'alice', signal: c2.signal })

  // Aborting only the first subscriber must NOT abort the shared request.
  c1.abort()
  await assert.rejects(p1, { name: 'AbortError' })
  assert.equal(networkSignal.aborted, false)

  // Aborting the final subscriber MUST cancel the network request.
  c2.abort()
  await assert.rejects(p2, { name: 'AbortError' })
  assert.equal(networkSignal.aborted, true)
  assert.equal(loader.hasInflight(), false)

  deferred.resolve(sampleAlice)
})

test('forced refresh and clear cancel stale requests and prevent cross-account cache leaks', async () => {
  let now = 0
  const snapshot = createCourseSnapshot(1000, () => now)
  const deferreds = []
  const signals = []

  const loader = createCourseLoader({
    snapshot,
    async getCourseOverview(_owner, signal) {
      signals.push(signal)
      const d = makeDeferred()
      deferreds.push(d)
      return d.promise
    },
    listCourses: async () => [],
    getDocuments: async () => [],
    getMastery: async () => [],
  })

  // Forced refresh aborts the first request.
  const first = loader.loadOverview({ owner: 'alice', accessToken: 'tok-1' })
  const second = loader.loadOverview({ owner: 'alice', accessToken: 'tok-1', force: true })

  assert.equal(signals[0].aborted, true)
  assert.equal(signals[1].aborted, false)

  deferreds[0].resolve({ courses: [{ id: 'stale', user_id: 'alice', name: 'Stale', code: null, created_at: '2026-01-01T00:00:00Z' }], metrics: {} })
  deferreds[1].resolve(sampleAlice)

  const [r1, r2] = await Promise.all([first, second])
  assert.equal(r1.data, null)
  assert.deepEqual(r2.data, sampleAlice)

  // Cache isolation: Bob cannot read Alice's snapshot.
  assert.deepEqual(loader.readCached('alice'), sampleAlice)
  assert.equal(loader.readCached('bob'), null)
  assert.equal(loader.readCourse('bob', 'c1'), null)

  // Ownership mismatch throws on foreign course payload.
  assert.throws(
    () => loader.writeCached('bob', sampleAlice),
    /Course ownership mismatch/,
  )

  // TTL expiry drops snapshot.
  now = 1000
  assert.equal(loader.readCached('alice'), null)

  // clear() aborts in-flight request and clears snapshot.
  const third = loader.loadOverview({ owner: 'bob', accessToken: 'tok-b' })
  assert.equal(signals[2].aborted, false)
  loader.clear()
  assert.equal(signals[2].aborted, true)
  assert.equal(loader.hasInflight(), false)
  deferreds[2].resolve({ courses: [], metrics: {} })
  const r3 = await third
  assert.equal(r3.data, null)
  assert.equal(loader.readCached('bob'), null)
})

test('legacy fallback emits primary courses before secondary stats and reuses one token', async () => {
  const events = []
  const seenTokens = []
  const metricsDeferred = makeDeferred()

  const loader = createCourseLoader({
    snapshot: createCourseSnapshot(60_000),
    getCourseOverview: async (_owner, _signal, token) => {
      seenTokens.push(token)
      return null // simulates legacy backend without /dashboard/overview
    },
    listCourses: async (_signal, token) => {
      seenTokens.push(token)
      return [sampleAlice.courses[0]]
    },
    getDocuments: async (_courseId, _signal, token) => {
      seenTokens.push(token)
      await metricsDeferred.promise
      return [{ id: 'd1' }, { id: 'd2' }]
    },
    getMastery: async (_courseId, _signal, token) => {
      seenTokens.push(token)
      await metricsDeferred.promise
      return [{ topic: 'Trees', attempts: 5, correct: 4, mastery_score: 0.8 }]
    },
  })

  const loadPromise = loader.loadOverview({
    owner: 'alice',
    accessToken: 'single-token',
    onPrimary: items => events.push(['primary', items.map(c => c.id)]),
    onMetrics: metrics => events.push(['metrics', metrics.c1]),
  })

  // Wait one microtask tick so primary emits before metrics resolve.
  await new Promise(resolve => setTimeout(resolve, 0))
  assert.deepEqual(events, [['primary', ['c1']]])

  metricsDeferred.resolve()
  const result = await loadPromise

  assert.deepEqual(events, [
    ['primary', ['c1']],
    ['metrics', { documents: 2, attempts: 5, accuracy: 80 }],
  ])
  assert.ok(seenTokens.every(t => t === 'single-token'))
  assert.equal(result.data.metrics.c1.documents, 2)
  assert.equal(loader.readCached('alice').metrics.c1.accuracy, 80)
})
