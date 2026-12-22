<script setup lang="ts">
import { computed, ref, onMounted, onUnmounted } from 'vue'
import { frontier, type Config, type Metric, type Workload } from './vectors'

const { active, overlay, metric, log, target } = defineProps<{
  active: Workload
  overlay: Workload[]
  metric: Metric
  log: boolean
  target: number
}>()
const selected = defineModel<string>({ required: true })
const area = ref<HTMLElement>()
const width = ref(600)
const observer = new ResizeObserver(([entry]) => { width.value = entry.contentRect.width })
onMounted(() => observer.observe(area.value!))
onUnmounted(() => observer.disconnect())

const scale = computed(() => {
  const values = [active,...overlay].flatMap(w => w.configs.map(c => c.latency_ms[metric]))
  const lo = log ? Math.log(Math.min(...values)*0.8) : 0
  const hi = log ? Math.log(Math.max(...values)*1.25) : Math.max(...values)*1.08
  const x = (v: number) => 42 + (v-lo)/(hi-lo)*(width.value-66)
  const intervals = width.value < 450 ? 4 : 6
  const ticks = Array.from({ length: intervals+1 }, (_,i) => {
    const v = lo + (hi-lo)*i/intervals
    return { x: x(v), label: Number((log ? Math.exp(v) : v).toPrecision(2)) }
  })
  return { ticks, x: (c: Config) => x(log ? Math.log(c.latency_ms[metric]) : c.latency_ms[metric]) }
})
const y = (recall: number) => 18 + (1-recall)*214
function line(w: Workload) {
  return frontier(w.configs, metric).map(c => scale.value.x(c) + ',' + y(c.recall10_vs_exact)).join(' ')
}
const patterns = ['7 4','2 3','10 3 2 3']
</script>

<template>
  <figure ref="area">
    <figcaption>ANN Recall@10 vs exact · Higher and further left is better</figcaption>
    <svg width="100%" height="290" role="group" aria-label="Recall and latency. Select an index to inspect its plan.">
      <g v-for="t in [0,0.25,0.5,0.75,1]" :key="t">
        <line x1="42" :x2="width-24" :y1="y(t)" :y2="y(t)" stroke="var(--line)" />
        <text x="32" :y="y(t)+4" text-anchor="end">{{ t.toFixed(2) }}</text>
      </g>
      <text v-for="t in scale.ticks" :key="t.x" :x="t.x" y="254" text-anchor="middle">{{ t.label }}</text>
      <text x="50%" y="280" text-anchor="middle">Latency · {{ metric }} (ms) · {{ log ? 'log' : 'linear' }}</text>
      <line v-if="target" x1="42" :x2="width-24" :y1="y(target)" :y2="y(target)" stroke="var(--ink-green-6)" stroke-dasharray="4 3" />
      <g v-for="(w,i) in overlay" :key="w.name" class="comparison">
        <polyline :points="line(w)" fill="none" stroke="currentColor" stroke-width="2" :stroke-dasharray="patterns[i]" />
        <circle v-for="c in w.configs" :key="c.label" :cx="scale.x(c)" :cy="y(c.recall10_vs_exact)" r="3" fill="currentColor" />
      </g>
      <polyline :points="line(active)" fill="none" stroke="var(--link)" stroke-width="2" />
      <g v-for="c in active.configs" :key="c.label" role="button" tabindex="0" class="point"
        :aria-label="c.label + ', recall ' + c.recall10_vs_exact + ', ' + c.latency_ms[metric] + ' ms'"
        :aria-pressed="c.label === selected" :transform="'translate('+scale.x(c)+','+y(c.recall10_vs_exact)+')'"
        @click="selected = c.label" @keydown.enter.prevent="selected = c.label" @keydown.space.prevent="selected = c.label">
        <title>{{ c.label }} · {{ c.recall10_vs_exact }} · {{ c.latency_ms[metric] }} ms</title>
        <circle r="10" fill="transparent" />
        <circle v-if="c.family === 'hnsw'" r="5" fill="var(--link)" />
        <path v-else-if="c.family === 'ivfflat'" d="M0 -7 L6 5 H-6 Z" fill="var(--ink-orange-6)" />
        <path v-else d="M0 -7 L7 0 L0 7 L-7 0 Z" fill="currentColor" />
      </g>
    </svg>
    <div class="row">
      <span>● HNSW</span><span>▲ IVFFlat</span><span>◆ Exact</span>
      <span>Solid · {{ active.name }}</span>
      <span v-for="(w,i) in overlay" :key="w.name">{{ ['Dashed','Dotted','Dash-dot'][i] }} · {{ w.name }}</span>
      <span v-if="target">Target · {{ target }}</span>
    </div>
  </figure>
</template>

<style scoped>
figure { font-size: 13px; color: var(--muted) }
text { font-size: 12px; fill: currentColor }
.comparison { color: var(--ink-gray-6); opacity: .65 }
.point { cursor: pointer }
.point:is([aria-pressed=true],:hover,:focus) circle:first-of-type { stroke: currentColor; stroke-width: 2 }
</style>
