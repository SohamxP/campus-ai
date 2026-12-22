<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { Badge, Select } from 'frappe-ui'
import { components, flows, featureFlags, componentMap } from './architecture'
import { source } from './evidence'
import Highlights from './Highlights.vue'
import type { Reports } from './reports'

const { data } = defineProps<{ data: Reports }>()
const flowId = ref('qa')
const flow = computed(() => flows.find(f => f.id === flowId.value)!)
const selectedId = ref<typeof components[number]['id']>('retrieval')
const selected = computed(() => componentMap.get(selectedId.value)!)
const layers = [...new Set(components.map(c => c.layer))]
watch(flow, f => { selectedId.value = f.components[0] })

const baseline = data.retrieval.leaderboard.find(r => r.name === 'hybrid_rrf_default')!
const rerank = data.retrieval.leaderboard.find(r => r.name === 'hybrid_rerank_c20')!
const stress = data.vectors.synthetic.scales.find(s => s.scale === 100000)!.configs.find(c => c.label === 'hnsw_ef100')!
</script>

<template>
  <section class="panel">
    <h2>Interactive system explorer</h2>
    <div class="fields">
      <Select v-model="flowId" label="End-to-end flow" :options="flows.map(f => ({ value: f.id, label: f.label }))" />
    </div>
    <p>{{ flow.summary }} Select any component or step to inspect its source.</p>
    <div class="layers">
      <div v-for="layer in layers" :key="layer">
        <h3>{{ layer }}</h3>
        <button v-for="c in components.filter(c => c.layer === layer)" :key="c.id" type="button"
          :class="{ involved: flow.components.includes(c.id) }" :aria-pressed="selectedId === c.id" :data-active="selectedId === c.id" @click="selectedId = c.id">
          <strong>{{ c.name }}</strong>
          <small>{{ c.status }} {{ flow.components.includes(c.id) ? '· In flow' : '' }}</small>
          <small>{{ c.summary }}</small>
        </button>
      </div>
    </div>
    <div class="split">
      <div class="trace">
        <h3>Flow trace</h3>
        <button v-for="(step,i) in flow.steps" :key="i" type="button"
          :data-active="selectedId === step.component" @click="selectedId = step.component">
          <strong>{{ i+1 }}. {{ step.action }}</strong> · {{ componentMap.get(step.component)?.name }}
          <small>{{ step.detail }}</small>
        </button>
      </div>
      <aside class="box" aria-live="polite">
        <div class="row"><h3>{{ selected.name }}</h3><Badge :label="selected.status" /></div>
        <p>{{ selected.summary }}</p>
        <h4>Responsibilities</h4>
        <ul><li v-for="line in selected.responsibilities" :key="line">{{ line }}</li></ul>
        <h4>Decisions and trade-offs</h4>
        <ul><li v-for="line in selected.decisions" :key="line">{{ line }}</li></ul>
        <h4>Source files</h4>
        <div v-for="file in selected.files" :key="file">
          <a class="action" :href="source + file">{{ file }} ↗</a>
        </div>
      </aside>
    </div>
  </section>
  <section class="panel">
    <h2>Recorded results and rejected approaches</h2>
    <Highlights :data="data" />
    <ul>
      <li>Rescoring 20 equal-weight RRF candidates reduced SciFact nDCG@10 from {{ baseline.ndcg_at_k[10].toFixed(4) }} to {{ rerank.ndcg_at_k[10].toFixed(4) }} at {{ rerank.latency_ms.p95.toFixed(2) }} ms p95. Weighted RRF led on 300 held-out queries.</li>
      <li>HNSW at ef100 reached just {{ stress.recall10_vs_exact.toFixed(4) }} Recall@10 on 100K near-uniform stress vectors. The 1M run stayed a projection due to memory and cooling limits.</li>
      <li>PostgreSQL SKIP LOCKED avoided the overhead of a separate Redis or Kafka broker. The synthetic queue recovered after SIGKILL. Retrieval recovered at 10 RPS after overload.</li>
    </ul>
  </section>
  <section class="panel">
    <h2>Rollout defaults</h2>
    <p>Queue workers, versioning and database RLS require explicit activation. Defaults follow
      <a class="action" :href="source + 'ai-service/app/core_config.py'">core_config.py</a>.
      The rollout guide predates pooled RLS and the five-second Retry-After header.</p>
    <div v-for="f in featureFlags" :key="f.flag" class="row">
      <strong>{{ f.flag }} = {{ f.defaultVal }}</strong><Badge :label="f.status" /><span>{{ f.note }}</span>
    </div>
    <h3>Limits of the evidence</h3>
    <p>Single-machine loopback results cannot establish production or multi-node performance. The answer and abstention evaluation used deterministic extractive simulations without paid models or human review. Background workers skipped PDF extraction and embedding. Pool acquisition time was included in end-to-end latency and was never measured separately.</p>
  </section>
</template>

<style scoped>
.layers { display: grid; gap: 14px; grid-template-columns: repeat(3, minmax(0,1fr)) }
.layers button, .trace button { width: 100%; text-align: left; border-radius: 8px; padding: 10px; border: 1px solid var(--line); margin-top: 8px }
.layers .involved:not([aria-pressed=true]) { background: var(--soft) }
.layers button:hover, .trace button:hover, button[aria-pressed=true] { border-color: var(--link) }
small { display: block; margin-top: 3px }
aside { align-self: start }
@media (max-width: 760px) {
  .layers { grid-template-columns: 1fr }
  .layers small:last-child { display: none }
  .layers button { padding: 7px }
}
</style>
