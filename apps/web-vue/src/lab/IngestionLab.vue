<script setup lang="ts">
import { Badge } from 'frappe-ui'
import type { Reports } from './reports'
import Simulation from './Simulation.vue'

const { data } = defineProps<{ data: Reports['ingestion'] }>()
const recovery = data.sigkill_recovery
const maxThroughput = Math.max(...data.runs.map(r => r.throughput_jobs_per_sec))
const maxLatency = Math.max(...data.runs.map(r => r.end_to_end_ms.p95))
</script>

<template>
  <section class="panel">
    <div class="row"><h2>Queue throughput</h2><Badge label="Recorded · PostgreSQL 17" /></div>
    <p>Workload · {{ data.workload }}</p>
    <div class="split">
      <div v-for="r in data.runs" :key="r.workers" class="box">
        <h3>{{ r.workers }} workers × {{ r.concurrency_per_worker }} concurrent jobs</h3>
        <p>{{ r.succeeded }} / {{ r.total_jobs }} jobs · {{ r.total_chunks_written }} chunks · {{ r.duplicate_chunks }} duplicates · {{ r.wall_seconds_incl_idle_drain }} s including idle drain</p>
        <div>
          <strong>{{ r.throughput_jobs_per_sec }} jobs/s</strong>
          <div class="meter"><span :style="{ width: 100*r.throughput_jobs_per_sec/maxThroughput + '%' }" /></div>
        </div>
        <div>
          <strong>{{ r.end_to_end_ms.p95 }} ms end-to-end p95</strong>
          <div class="meter secondary"><span :style="{ width: 100*r.end_to_end_ms.p95/maxLatency + '%' }" /></div>
        </div>
        <dl>
          <div v-for="(time,label) in { 'Queue lag': r.queue_lag_ms, Processing: r.processing_ms, 'End to end': r.end_to_end_ms }" :key="label" class="row justify-between">
            <dt>{{ label }} · p50 / p95</dt><dd>{{ time.p50 }} / {{ time.p95 }} ms</dd>
          </div>
        </dl>
      </div>
    </div>
    <h3>Recorded SIGKILL recovery · {{ recovery.status }}</h3>
    <dl class="stats">
      <div><dt>Lease timeout</dt><dd>{{ recovery.lease_seconds }} s</dd></div>
      <div><dt>Approx. recovery</dt><dd>{{ recovery.approx_recovery_ms_from_sigkill }} ms</dd></div>
      <div><dt>Attempts</dt><dd>{{ recovery.attempts }}</dd></div>
      <div><dt>Chunks written</dt><dd>{{ recovery.chunks_written }}</dd></div>
    </dl>
    <ul><li v-for="note in data.limitations" :key="note">{{ note }}</li></ul>
    <p>The simulations below model SQL transitions locally. They never connect to a database or change feature flags.</p>
  </section>
  <Simulation queue />
  <Simulation />
  <section class="panel">
    <h2>Database guarantees and rollout</h2>
    <ul>
      <li>002_ingestion_queue.sql enforces unique idempotency keys. The claimable index orders pending jobs by available_at and created_at. The expired-lease index helps sweep crashed workers.</li>
      <li>003_document_lifecycle.sql enforces one active index with idx_index_versions_single_active. The uq_document_chunks_versioned constraint prevents duplicate writes across document versions and backfills.</li>
    </ul>
    <p>POST /documents/{id}/replace requires ingestion_mode=queue and lifecycle_enabled=true. Otherwise the API returns HTTP 409. Live job progress and version history lack public GET endpoints.</p>
  </section>
</template>
