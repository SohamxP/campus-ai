<script setup lang="ts">
import { ref, computed } from 'vue'
import { Checkbox, Select, Badge } from 'frappe-ui'
import type { Reports } from './reports'
import DataTable from './DataTable.vue'
import PhaseChart from './PhaseChart.vue'

const { data } = defineProps<{ data: Reports['reliability'] }>()
const runs = [
  { label: 'Unpooled · No per-user cap', report: data.retrieval_unpooled },
  { label: 'Pool of 4 · One per user', report: data.retrieval_pooled },
]
const run = ref(runs[0].label)
const log = ref(true)
const name = ref('overload_100rps')
const report = computed(() => runs.find(r => r.label === run.value)!.report)
const phase = computed(() => report.value.phases.find(p => p.name === name.value)!)
const cache = computed(() => report.value.cross_process_cache_invalidation)
const rls = computed(() => report.value.runtime_role_isolation)
const health = data.health_baseline
const policies = runs.map(({ label, report }) => {
  const ramp = report.phases.find(p => p.name === 'ramp_40rps')!
  const peak = report.phases.find(p => p.name === 'overload_100rps')!
  return [label, ramp.goodput_200_rps,ramp.shed_429,peak.goodput_200_rps,peak.shed_429,peak.latency_ms.p95,peak.latency_ms.p99]
})
</script>

<template>
  <section class="panel">
    <div class="row"><h2>Authenticated hybrid retrieval</h2><Badge label="Recorded · Local loopback" /></div>
    <p>{{ report.corpus }}. Both runs cap in-flight requests at {{ report.max_in_flight_requests }}.
      Pooling and per-user limits changed together, so the runs cannot isolate a pooling speedup.</p>
    <details>
      <summary>Workload and limitations</summary>
      <p>{{ report.topology }}</p>
      <ul><li v-for="limit in report.limitations" :key="limit">{{ limit }}</li></ul>
      <p>{{ report.ingestion_job_counts.succeeded }} synthetic ingestion jobs succeeded.</p>
    </details>
    <div class="fields">
      <Select v-model="run" label="Recorded run" :options="runs.map(r => r.label)" />
      <Checkbox v-model="log" label="Log latency axis" />
    </div>
    <div class="split">
      <PhaseChart v-model="name" :phases="report.phases" />
      <PhaseChart v-model="name" :phases="report.phases" :log="log" :slo="report.slo_p95_ms" />
    </div>
    <div class="fields">
      <Select v-model="name" label="Phase inspector" :options="report.phases.map(p => p.name)" />
    </div>
    <p aria-live="polite">{{ phase.name }} · {{ phase.actual_wall_s }} s · {{ phase.enqueued_ingestion_jobs }} jobs enqueued · p95 {{ phase.latency_ms.p95 > report.slo_p95_ms ? 'above' : 'within' }} target</p>
    <dl class="stats">
      <div><dt>Total / 200 OK</dt><dd>{{ phase.total_requests }} / {{ phase.ok_200 }}</dd></div>
      <div><dt>200s ≤ 100 ms</dt><dd>{{ phase.slo_good_le_100ms }}</dd></div>
      <div><dt>429 shed</dt><dd>{{ phase.shed_429 }} ({{ (100*phase.rejection_rate).toFixed(1) }}%)</dd></div>
      <div><dt>5xx / timeouts</dt><dd>{{ phase.errors_5xx_or_timeout }} ({{ (100*phase.error_rate).toFixed(1) }}%)</dd></div>
      <div><dt>p50 / p95 (ms)</dt><dd>{{ phase.latency_ms.p50 }} / {{ phase.latency_ms.p95 }}</dd></div>
      <div><dt>p99 / max (ms)</dt><dd>{{ phase.latency_ms.p99 }} / {{ phase.latency_ms.max }}</dd></div>
    </dl>
    <DataTable label="Retrieval phases" :selected="name" :columns="['Phase','Offered RPS','200 RPS','SLO RPS','429','5xx / timeout','p50 ms','p95 ms','p99 ms']"
      :rows="report.phases.map(p => [p.name,p.throughput_rps,p.goodput_200_rps,p.slo_goodput_rps,p.shed_429,p.errors_5xx_or_timeout,p.latency_ms.p50,p.latency_ms.p95,p.latency_ms.p99])">
      <template #key="{ id }"><button type="button" class="action" :aria-pressed="name === id" @click="name = id">{{ id }}</button></template>
    </DataTable>
    <details>
      <summary>Server /metrics snapshot</summary>
      <p>The cumulative latency histogram includes HTTP 429 rejections.</p>
      <pre class="whitespace-pre-wrap text-xs">{{ JSON.stringify(report.server_metrics_snapshot,null,2) }}</pre>
    </details>
  </section>
  <section class="panel">
    <h2>Admission policies · Uncontrolled comparison</h2>
    <p>At 40 and 100 RPS, the per-user cap traded successful throughput for lower tail latency. Both runs avoided 5xx errors and recovered at 10 RPS after worker 0 received SIGKILL.</p>
    <DataTable label="Admission policies" :rows="policies" :columns="['Policy','Ramp 200 RPS','Ramp 429','Peak 200 RPS','Peak 429','Peak p95 ms','Peak p99 ms']" />
  </section>
  <section class="panel">
    <h2>Recovery and tenant isolation</h2>
    <div class="split">
      <div class="box">
        <h3>Bounded PostgreSQL pool</h3>
        <p>ConnectionPool allows 0–4 connections, 16 waiters and a 10-second timeout. It checks each connection with check_connection and disables automatic preparation. Checkout scopes app.current_user_id to the transaction. Return clears session state.</p>
        <p>HTTP latency includes pool acquisition. Separate wait times are unavailable.</p>
      </div>
      <div class="box">
        <h3>Cross-process invalidation</h3>
        <p>The RLS-protected course_cache_epochs row advanced from {{ cache.initial_epoch }} to {{ cache.bumped_epoch_by_other_process }} in a second process.</p>
        <p>Cache hit before / after · {{ cache.cache_hit_before_bump }} / {{ cache.cache_hit_after_bump }}</p>
        <p>Stale entries purged · {{ cache.stale_entries_purged }}</p>
      </div>
      <div class="box">
        <h3>Connection failure and cancellation</h3>
        <p v-for="{label, report: r} in runs" :key="label">
          <strong>{{ label }}</strong><br>
          {{ r.cancellation_and_db_fault.terminated_backends }} terminated · HTTP {{ r.cancellation_and_db_fault.post_db_fault_status }}
          after {{ r.cancellation_and_db_fault.post_db_fault_recovery_ms }} ms ·
          {{ r.cancellation_and_db_fault.in_flight_after_cancellations }} still in flight · leaks {{ r.cancellation_and_db_fault.cancelled_leaks_detected }}
        </p>
        <p>Unpooled idle connections had already closed. Only the pooled run killed live backends.</p>
      </div>
      <div class="box">
        <h3>PostgreSQL row-level security</h3>
        <p>{{ rls.runtime_role }} · superuser {{ rls.rolsuper }} · bypass RLS {{ rls.rolbypassrls }}</p>
        <p>Tenant A only · {{ rls.tenant_a_only_results }}<br>Tenant B only · {{ rls.tenant_b_only_results }}<br>Cross-tenant request · HTTP {{ rls.cross_tenant_http_status }}</p>
        <p>FORCE ROW LEVEL SECURITY covered courses, documents, document_versions, document_chunks, ingestion_jobs and course_cache_epochs.</p>
      </div>
    </div>
  </section>
  <section class="panel">
    <h2>Separate health baseline · eval_m8</h2>
    <p>This run targeted /health/ready and / only. It excludes authenticated retrieval.</p>
    <DataTable label="Health baseline" :columns="['Phase','Target RPS','2xx RPS','429','5xx / timeout','p50 ms','p95 ms']"
      :rows="health.phases.map(p => [p.name,p.target_rps,p.goodput_rps,p.shed_429,p.errors_5xx_or_timeout,p.latency_ms.p50,p.latency_ms.p95])" />
    <p>{{ health.fault_injection.event }} · {{ health.fault_injection.fault_job_status }} in {{ health.fault_injection.recovery_window_ms }} ms · {{ health.fault_injection.final_job_counts.succeeded }} jobs succeeded.</p>
  </section>
</template>
