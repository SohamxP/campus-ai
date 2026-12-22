import { summarizeMastery } from './dashboard.mjs'

/**
 * Coordinates user-scoped course overview loading with:
 * - Bounded-TTL in-memory snapshot reuse (no localStorage of course content)
 * - In-flight request deduplication per owner (prevents duplicate concurrent fetches)
 * - Ref-counted AbortController cancellation (cancels network only when last caller aborts,
 *   or immediately on forced refresh / clear / account switch)
 * - Primary-first emission on transitional legacy 1+2N fallback
 */
export function createCourseLoader({
  snapshot,
  getCourseOverview,
  listCourses,
  getDocuments,
  getMastery,
  batchSize = 3,
}) {
  let inflight = null // { owner, promise, controller, generation, subscribers }
  let generation = 0

  function abortInflight() {
    if (inflight) {
      inflight.controller.abort()
      inflight = null
    }
  }

  function clear() {
    generation += 1
    abortInflight()
    snapshot.clear()
  }

  function cancelOwner(owner) {
    if (inflight && inflight.owner === owner) {
      generation += 1
      abortInflight()
    }
  }

  async function runFetch(owner, accessToken, signal, isCurrent, onPrimary, onMetrics) {
    const overview = await getCourseOverview(owner, signal, accessToken)
    if (!isCurrent()) return null

    if (overview) {
      if (overview.courses.some(c => c.user_id !== owner)) {
        throw new Error('Course ownership mismatch.')
      }
      snapshot.write(owner, overview)
      onPrimary?.(overview.courses)
      onMetrics?.(overview.metrics)
      return overview
    }

    // Transitional legacy backend fallback: reuse one token & AbortSignal, emit primary first.
    const items = await listCourses(signal, accessToken)
    if (!isCurrent()) return null
    if (items.some(c => c.user_id !== owner)) {
      throw new Error('Course ownership mismatch.')
    }
    onPrimary?.(items)

    const allMetrics = {}
    for (let i = 0; i < items.length; i += batchSize) {
      const slice = items.slice(i, i + batchSize)
      const batch = await Promise.all(
        slice.map(async course => {
          const [docs, mastery] = await Promise.allSettled([
            getDocuments(course.id, signal, accessToken),
            getMastery(course.id, signal, accessToken),
          ])
          const stat = mastery.status === 'fulfilled' ? summarizeMastery(mastery.value) : null
          return [
            course.id,
            {
              documents: docs.status === 'fulfilled' ? docs.value.length : null,
              attempts: stat?.attempts ?? null,
              accuracy: stat?.accuracy ?? null,
            },
          ]
        }),
      )
      if (!isCurrent()) return null
      Object.assign(allMetrics, Object.fromEntries(batch))
      onMetrics?.({ ...allMetrics })
    }

    const result = { courses: items, metrics: allMetrics }
    snapshot.write(owner, result)
    return result
  }

  function subscribe(entry, signal) {
    entry.subscribers += 1
    let released = false

    const release = () => {
      if (released) return
      released = true
      entry.subscribers -= 1
      if (entry.subscribers <= 0 && inflight === entry) {
        generation += 1
        inflight = null
        entry.controller.abort()
      }
    }

    if (!signal) {
      return entry.promise.finally(() => {
        if (!released) {
          released = true
          entry.subscribers -= 1
        }
      })
    }

    if (signal.aborted) {
      release()
      return Promise.reject(new DOMException('Aborted', 'AbortError'))
    }

    return new Promise((resolve, reject) => {
      const onAbort = () => {
        release()
        reject(new DOMException('Aborted', 'AbortError'))
      }
      signal.addEventListener('abort', onAbort, { once: true })
      entry.promise.then(
        val => {
          signal.removeEventListener('abort', onAbort)
          if (!released) {
            released = true
            entry.subscribers -= 1
          }
          resolve(val)
        },
        err => {
          signal.removeEventListener('abort', onAbort)
          if (!released) {
            released = true
            entry.subscribers -= 1
          }
          reject(err)
        },
      )
    })
  }

  function loadOverview({
    owner,
    accessToken,
    force = false,
    signal,
    onPrimary,
    onMetrics,
  }) {
    if (!owner) {
      return Promise.resolve({ cached: null, data: null, deduplicated: false })
    }

    if (signal?.aborted) {
      return Promise.reject(new DOMException('Aborted', 'AbortError'))
    }

    const cached = snapshot.read(owner)

    // Deduplicate concurrent non-forced requests for the same owner.
    if (!force && inflight && inflight.owner === owner && !inflight.controller.signal.aborted) {
      return subscribe(inflight, signal).then(data => ({
        cached,
        data,
        deduplicated: true,
      }))
    }

    // Forced refresh or owner change aborts any superseded request immediately.
    if (inflight) {
      abortInflight()
    }

    const currentGen = ++generation
    const controller = new AbortController()
    const isCurrent = () => currentGen === generation && !controller.signal.aborted

    const entry = {
      owner,
      controller,
      generation: currentGen,
      subscribers: 0,
      promise: null,
    }

    entry.promise = runFetch(owner, accessToken, controller.signal, isCurrent, onPrimary, onMetrics)
      .finally(() => {
        if (inflight === entry) {
          inflight = null
        }
      })

    inflight = entry

    return subscribe(entry, signal).then(data => ({
      cached,
      data,
      deduplicated: false,
    }))
  }

  return {
    loadOverview,
    readCached: owner => snapshot.read(owner),
    readCourse: (owner, courseId) => snapshot.readCourse(owner, courseId),
    writeCached: (owner, overview) => snapshot.write(owner, overview),
    cancelOwner,
    clear,
    hasInflight: () => inflight !== null,
  }
}
