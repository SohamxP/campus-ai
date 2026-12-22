import type { Reports } from './reports'

type Vectors = Reports['vectors']
export type Metric = 'p50' | 'p95'
export type Config = ReturnType<typeof workloads>[number]['configs'][number]
export type Workload = ReturnType<typeof workloads>[number]

export function workloads(data: Vectors) {
  return [
    ...data.semantic.workloads.map(w => ({
      name: w.scale === 17135 ? 'SciFact 17K' : 'Jittered 100K',
      description: w.description,
      scale: w.scale, load: w.load_seconds,
      configs: w.configs.map(c => ({ ...c, cold: null })),
    })),
    ...[...data.synthetic.scales].reverse().map(w => ({
      name: 'Stress ' + w.scale / 1000 + 'K',
      description: 'Isotropic noise dominates the cluster centers, producing near-uniform vectors on the 384-dimensional unit sphere.',
      scale: w.scale, load: w.load_seconds,
      configs: w.configs.map(c => ({
        ...c, latency_ms: c.unfiltered_latency_ms, explain: c.explain_unfiltered, cold: c.explain_cold_filter,
      })),
    })),
  ]
}

// At equal latency retain only the highest recall. Faster ties dominate slower ones.
export function frontier(configs: Config[], metric: Metric) {
  const points: Config[] = []
  for (const c of [...configs].sort((a,b) => a.latency_ms[metric] - b.latency_ms[metric] || b.recall10_vs_exact - a.recall10_vs_exact)) {
    if (c.recall10_vs_exact > (points.at(-1)?.recall10_vs_exact ?? -1)) points.push(c)
  }
  return points
}
