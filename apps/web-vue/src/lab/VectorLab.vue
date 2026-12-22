<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { Select, Badge, Checkbox, Button } from 'frappe-ui'
import type { Reports } from './reports'
import { workloads, frontier, type Metric, type Config } from './vectors'
import ParetoChart from './ParetoChart.vue'
import QueryPlan from './QueryPlan.vue'
import DataTable from './DataTable.vue'

const { data } = defineProps<{ data: Reports['vectors'] }>()
const all = workloads(data)
const name = ref(all[0].name)
const active = computed(() => all.find(w => w.name === name.value)!)
const label = ref('hnsw_ef10')
watch(name, value => { label.value = value === 'SciFact 17K' ? 'hnsw_ef10' : value === 'Jittered 100K' ? 'hnsw_ef64' : 'hnsw_ef40' })
const config = computed<Config>(() => active.value.configs.find(c => c.label === label.value)!)
const metric = ref<Metric>('p95')
const target = ref(0.9)
const log = ref(true)
const overlay = ref(false)
const matched = all.slice(0,3)
const frontierPoints = computed(() => frontier(active.value.configs, metric.value))
const fastest = computed(() => target.value && frontierPoints.value.find(c => c.recall10_vs_exact >= target.value))
const ordering = ref('Highest recall')
const rows = computed(() => [...active.value.configs].sort((a,b) => {
  const latency = a.latency_ms[metric.value] - b.latency_ms[metric.value]
  const recall = b.recall10_vs_exact - a.recall10_vs_exact
  switch (ordering.value) {
    case 'Fastest build': return a.build_seconds - b.build_seconds || recall
    case 'Smallest total size': return a.sizes_mb.total_mb - b.sizes_mb.total_mb || recall
    case 'Lowest latency': return latency
    default: return recall || latency
  }
}).map(c => [c.label, c.recall10_vs_exact.toFixed(4), c.latency_ms.p50, c.latency_ms.p95, c.latency_ms.p99,
  c.qps_1client, c.build_seconds, c.sizes_mb.index_mb, c.sizes_mb.total_mb,
  c.recall10_vs_exact < target.value ? 'Below' : fastest.value && fastest.value.label === c.label ? 'Best' : '—']))
const scale = ref(100000)
const stress = computed(() => data.synthetic.scales.find(w => w.scale === scale.value)!)
const filters = computed(() => {
  const iterative = stress.value.hnsw_iterative_scan_cold_course9
  return [...stress.value.configs.map(c => [
    c.label, c.recall10_vs_exact, c.unfiltered_latency_ms.p95, c.hot_course0_70pct.recall10, c.hot_course0_70pct.latency_ms.p95,
    c.cold_course9_0_5pct.recall10, c.cold_course9_0_5pct.latency_ms.p95, c.cold_course9_0_5pct.avg_returned,
  ]), ['HNSW iterative', '—','—','—','—', iterative.recall10, iterative.latency_ms.p95, iterative.avg_returned]]
})
const builds = computed(() => active.value.configs.filter((c,i,configs) => configs.findIndex(x => x.family === c.family) === i))
const maxBuild = computed(() => Math.max(...builds.value.map(c => c.build_seconds)))
const maxSize = computed(() => Math.max(...builds.value.map(c => c.sizes_mb.total_mb)))
const writes = data.synthetic.scales.flatMap(w => w.configs.flatMap(c => c.writes ? [
  [w.scale/1000 + 'K · ' + c.label, c.writes.insert_total_ms, c.writes.insert_ms_per_row,
    c.writes.update_total_ms, c.writes.update_ms_per_row, c.writes.delete_total_ms],
] : []))
const concurrency = data.synthetic.scales.find(w => w.scale === 100000)!.concurrency
const comparison = ['exact_seq','ivfflat_p10','ivfflat_p20','hnsw_ef10','hnsw_ef40','hnsw_ef100'].map(id =>
  [id, ...matched.flatMap(w => {
    const c = w.configs.find(c => c.label === id)!
    return [c.recall10_vs_exact.toFixed(4), c.latency_ms.p95]
  })])
const projection = data.semantic.projection_1m
</script>

<template>
  <section class="panel">
    <div class="row"><h2>Recall–latency Pareto frontier</h2><Badge label="Recorded · Unfiltered" /></div>
    <p>ANN Recall@10 measures agreement with exact nearest neighbors. It says nothing about answer relevance. SciFact contains 17,135 MiniLM passage embeddings. The 100K expansion repeats them with jitter (σ = 0.004). The stress runs use synthetic vectors.</p>
    <div class="fields">
      <Select v-model="name" label="Workload" :options="all.map(w => w.name)" />
      <Select v-model="metric" label="Latency" :options="['p95','p50']" />
      <Select v-model="target" label="Recall target" :options="[0,0.9,0.95,0.99].map(value => ({ value, label: value ? '≥ ' + value.toFixed(2) : 'Any' }))" />
    </div>
    <div class="row">
      <Checkbox v-model="log" label="Log latency axis" />
      <Checkbox v-model="overlay" label="Overlay 17K / 100K / stress" />
    </div>
    <p>{{ active.configs[0].latency_ms.count }} queries · {{ active.description }}</p>
    <ParetoChart v-model="label" :active="active" :overlay="overlay ? matched.filter(w => w !== active) : []" :log="log" :metric="metric" :target="target" />
    <div v-if="fastest" class="row">
      Fastest meeting the target
      <Button :label="fastest.label" variant="outline" @click="label = fastest.label" />
      {{ fastest.latency_ms[metric] }} ms · {{ metric }}
    </div>
    <div class="fields">
      <Select v-model="label" label="Configuration" :options="active.configs.map(c => c.label)" />
    </div>
    <div class="row" aria-live="polite">
      <code v-if="config.family === 'ivfflat'">lists={{ config.lists }}, probes={{ config.probes }}</code>
      <code v-else-if="config.family === 'hnsw'">m={{ config.m }}, ef_construction={{ config.ef_construction }}, ef_search={{ config.ef_search }}</code>
      <span v-else>Sequential scan without an ANN index</span>
      <Badge v-if="frontierPoints.includes(config)" theme="green" :label="'On ' + metric + ' frontier'" />
    </div>
    <dl class="stats">
      <div><dt>ANN Recall@10</dt><dd>{{ config.recall10_vs_exact.toFixed(4) }}</dd></div>
      <div><dt>1-client QPS</dt><dd>{{ config.qps_1client }}</dd></div>
      <div><dt>p50 / p95 (ms)</dt><dd>{{ config.latency_ms.p50 }} / {{ config.latency_ms.p95 }}</dd></div>
      <div><dt>p99 / max (ms)</dt><dd>{{ config.latency_ms.p99 }} / {{ config.latency_ms.max }}</dd></div>
      <div><dt>Build (s)</dt><dd>{{ config.build_seconds }}</dd></div>
      <div><dt>Index / total (MB)</dt><dd>{{ config.sizes_mb.index_mb }} / {{ config.sizes_mb.total_mb }}</dd></div>
    </dl>
    <QueryPlan label="EXPLAIN ANALYZE · Unfiltered" :plan="config.explain" />
    <QueryPlan v-if="config.cold" label="Cold course" :plan="config.cold" />
    <div class="fields">
      <Select v-model="ordering" label="Sort by" :options="['Highest recall','Lowest latency','Fastest build','Smallest total size']" />
    </div>
    <DataTable label="Index configurations" :selected="label" :rows="rows"
      :columns="['Config','Recall@10','p50 ms','p95 ms','p99 ms','QPS','Build s','Index MB','Total MB','Target']">
      <template #key="{ id }"><button class="action" type="button" :aria-pressed="label === id" @click="label = id">{{ id }}</button></template>
    </DataTable>
  </section>
  <section class="panel">
    <h2>Course-scoped filtering</h2>
    <p>Hot course 0 holds 70% of vectors and cold course 9 holds 0.5%. Low IVFFlat probe counts can return fewer than ten rows. The recorded cold query plans below use PostgreSQL’s B-tree course index.</p>
    <div class="fields">
      <Select v-model="scale" label="Synthetic stress scale" :options="[100000,10000].map(value => ({value, label: value/1000 + 'K'}))" />
    </div>
    <DataTable label="Filtered search" :rows="filters" :columns="['Config','Recall@10','p95 ms','Hot recall','Hot p95 ms','Cold recall','Cold p95 ms','Cold avg rows']" />
    <div class="split">
      <QueryPlan v-for="c in stress.configs.filter(c => c.explain_cold_filter)" :key="c.label" :label="c.label + ' · Cold'" :plan="c.explain_cold_filter" />
    </div>
  </section>
  <section class="panel">
    <h2>Construction, storage and writes</h2>
    <p>{{ name }} · Loaded {{ active.scale.toLocaleString() }} vectors in {{ active.load }} seconds.</p>
    <div class="split">
      <div class="box">
        <h3>Build time</h3>
        <div v-for="c in builds" :key="c.family">
          {{ c.family }} · {{ c.build_seconds }} s
          <div class="meter"><span :style="{width: 100*c.build_seconds/maxBuild + '%'}" /></div>
        </div>
      </div>
      <div class="box">
        <h3>Heap and index sizes (MB)</h3>
        <div v-for="c in builds" :key="c.family">
          {{ c.family }} · {{ c.sizes_mb.heap_mb }} heap · {{ c.sizes_mb.index_mb }} index · {{ c.sizes_mb.total_mb }} total
          <div class="meter"><span :style="{width: 100*c.sizes_mb.heap_mb/maxSize + '%'}" /><span :style="{width: 100*c.sizes_mb.index_mb/maxSize + '%'}" /></div>
        </div>
      </div>
    </div>
    <h3>300-row writes · Synthetic only</h3>
    <p>HNSW inserts took substantially longer. The semantic runs recorded build time and storage only.</p>
    <DataTable label="Write overhead" :rows="writes" :columns="['Scale · config','Insert ms','Insert ms/row','Update ms','Update ms/row','Delete ms']" />
    <h3>Concurrent clients · 100K synthetic vectors, 100 queries</h3>
    <DataTable label="Concurrency" :columns="['Run','Workers','QPS','p50 ms','p95 ms','p99 ms']"
      :rows="Object.entries(concurrency).map(([key,r]) => [key,r.workers,r.qps,r.latency_ms.p50,r.latency_ms.p95,r.latency_ms.p99])" />
  </section>
  <section class="panel">
    <h2>Semantic and synthetic workloads</h2>
    <p>Near-uniform stress vectors defeat clustering and graph navigation. Compare Recall@10 and p95 latency in milliseconds for matched configurations.</p>
    <DataTable label="Matched configurations" :rows="comparison" :columns="['Config','SciFact recall','17K p95','Jittered recall','100K p95','Stress recall','Stress p95']" />
    <div class="row"><h3>One million vectors</h3><Badge theme="amber" label="Projection · Never executed" /></div>
    <p>{{ projection.reason }}</p>
    <dl class="stats">
      <div><dt>Heap</dt><dd>{{ projection.projected_heap_mb }} MB</dd></div>
      <div><dt>HNSW</dt><dd>{{ projection.projected_hnsw_index_mb }} MB</dd></div>
      <div><dt>IVFFlat</dt><dd>{{ projection.projected_ivfflat_index_mb }} MB</dd></div>
      <div><dt>HNSW build</dt><dd>~{{ projection.projected_hnsw_build_seconds_approx }} s</dd></div>
    </dl>
  </section>
</template>
