import { shallowRef, ref, watch, type Ref } from 'vue'

export interface Reports {
  retrieval: typeof import('../../public/lab/retrieval.json')
  vectors: typeof import('../../public/lab/vectors.json')
  ingestion: typeof import('../../public/lab/ingestion.json')
  reliability: typeof import('../../public/lab/reliability.json')
}
export type Section = keyof Reports | 'overview' | 'architecture'

export function useReports(section: Ref<Section>) {
  const reports = shallowRef<Partial<Reports>>({})
  const retry = ref(0)
  const state = ref<'loading' | 'failed' | 'ready'>('loading')
  watch([section, retry], async ([id], _, cleanup) => {
    const controller = new AbortController()
    cleanup(() => controller.abort())
    state.value = 'loading'
    const needed: (keyof Reports)[] = id === 'overview' || id === 'architecture'
      ? ['retrieval', 'vectors', 'ingestion', 'reliability'] : [id]
    try {
      await Promise.all(needed.map(async key => {
        if (reports.value[key]) return
        const response = await fetch('/lab/' + key + '.json', { signal: controller.signal, credentials: 'omit' })
        if (!response.ok) throw new Error('Missing snapshot')
        const data = await response.json()
        if (!controller.signal.aborted) reports.value = { ...reports.value, [key]: data }
      }))
      if (!controller.signal.aborted) state.value = 'ready'
    } catch {
      if (!controller.signal.aborted) state.value = 'failed'
    }
  }, { immediate: true })
  return { reports, state, retry }
}

export function highlights({ retrieval, vectors, ingestion, reliability }: Reports) {
  const rrf = retrieval.leaderboard.find(r => r.name === 'hybrid_rrf_tuned')!
  const hnsw = vectors.semantic.workloads[0].configs.find(c => c.label === 'hnsw_ef20')!
  const queue = ingestion.runs.find(r => r.workers === 4)!
  const overload = reliability.retrieval_unpooled.phases.find(p => p.name === 'overload_100rps')!
  return [
    { id: 'retrieval', label: 'Weighted RRF', value: rrf.ndcg_at_k[10].toFixed(4), unit: 'nDCG@10',
      note: 'SciFact test · ' + rrf.latency_ms.p95.toFixed(2) + ' ms p95' },
    { id: 'vectors', label: 'HNSW · ef20', value: hnsw.recall10_vs_exact.toFixed(4), unit: 'Recall@10',
      note: '17,135 vectors · ' + hnsw.latency_ms.p95.toFixed(3) + ' ms p95' },
    { id: 'ingestion', label: 'Synthetic queue', value: queue.throughput_jobs_per_sec, unit: 'jobs/s',
      note: '4 × 2 workers · ' + queue.duplicate_chunks + ' duplicates' },
    { id: 'reliability', label: 'Overload · 100 RPS', value: overload.errors_5xx_or_timeout, unit: '5xx or timeouts',
      note: overload.shed_429 + ' shed · recovered at 10 RPS' },
  ]
}
