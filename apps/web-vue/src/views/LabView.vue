<script setup lang="ts">
import { computed, watch, defineAsyncComponent } from 'vue'
import { useRoute } from 'vue-router'
import { Badge, Button } from 'frappe-ui'
import { ArrowUpRight, BookOpen, Code, FlaskConical, Search, Database, Layers, Activity, Network } from '@lucide/vue'
import PublicLayout from '@/components/PublicLayout.vue'
import { evidence, repository, source } from '@/lab/evidence'
import { useReports, type Section, type Reports } from '@/lab/reports'
import Highlights from '@/lab/Highlights.vue'
import '@/lab/lab.css'

const RankingLab = defineAsyncComponent(() => import('@/lab/RankingLab.vue'))
const VectorLab = defineAsyncComponent(() => import('@/lab/VectorLab.vue'))
const IngestionLab = defineAsyncComponent(() => import('@/lab/IngestionLab.vue'))
const ReliabilityLab = defineAsyncComponent(() => import('@/lab/ReliabilityLab.vue'))
const ArchitectureLab = defineAsyncComponent(() => import('@/lab/ArchitectureLab.vue'))

const labs = [
  { id: 'retrieval', name: 'Retrieval', title: 'Retrieval and ranking', icon: Search,
    intro: 'Compare five rankings passage by passage, then see where reranking lost ground on SciFact.' },
  { id: 'vectors', name: 'Vector search', title: 'Database and vector search', icon: Database,
    intro: 'Find the fastest index for a recall target. Inspect query plans, filtering and write costs in PostgreSQL 17.10 with pgvector 1.0.0.' },
  { id: 'ingestion', name: 'Ingestion', title: 'Durable ingestion and document lifecycle', icon: Layers,
    intro: 'Inspect a recorded worker crash, then simulate retries, fencing, document replacement and index rollback.' },
  { id: 'reliability', name: 'Reliability', title: 'Reliability and security', icon: Activity,
    intro: 'Follow a traffic surge through admission control, overload and recovery. Inspect cache invalidation and tenant isolation.' },
  { id: 'architecture', name: 'Architecture', title: 'Architecture and engineering case study', icon: Network,
    intro: 'Trace a request through the reference React stack, inspect the source and check which features require an explicit rollout.' },
] as const
const route = useRoute()
const current = computed(() => route.meta.labSection as Section)
const lab = computed(() => labs.find(l => l.id === current.value))
const { reports, state, retry } = useReports(current)
watch(current, () => {
  document.getElementById('main-content')?.focus({ preventScroll: true })
  window.scrollTo(0, 0)
}, { flush: 'post' })
</script>

<template>
  <PublicLayout>
    <div class="lab">
      <nav class="sections" aria-label="Engineering Lab">
        <RouterLink to="/engineering-lab">Overview</RouterLink>
        <RouterLink v-for="l in labs" :key="l.id" :to="'/engineering-lab/' + l.id">{{ l.name }}</RouterLink>
      </nav>
      <header>
        <div class="row">
          <Badge theme="green" label="Local experiments" />
          <small>Apple M4 · 16 GB · Offline models · $0 API spend</small>
        </div>
        <h1>{{ lab?.title ?? 'Engineering Lab' }}</h1>
        <p>{{ lab?.intro ?? 'Explore how CampusAI finds evidence, processes PDFs and handles overload. Each measurement comes from a recorded single-machine experiment. These results describe local workloads only.' }}</p>
        <nav class="row links" aria-label="Engineering documentation">
          <a :href="repository"><Code :size="15" />Source code</a>
          <a :href="source + 'docs/REPRODUCIBILITY.md'"><FlaskConical :size="15" />Reproduce</a>
          <a :href="source + 'docs/ENGINEERING_CASE_STUDY.md'"><BookOpen :size="15" />Case study</a>
          <a v-if="!lab" :href="source + 'docs/MIGRATION_AND_ROLLOUT.md'">Rollout guide</a>
          <a v-else-if="current !== 'architecture'" :href="'/lab/' + current + '.json'">Raw data ↗</a>
        </nav>
      </header>
      <p v-if="state === 'loading'" role="status">Loading recorded data…</p>
      <div v-else-if="state === 'failed'" class="panel row" role="alert">
        Unable to load the benchmark data. <Button label="Try again" @click="retry++" />
      </div>
      <template v-else>
        <template v-if="!lab">
          <Highlights :data="reports as Reports" />
          <section class="panel directory">
            <h2>Interactive laboratories</h2>
            <RouterLink v-for="l in labs" :key="l.id" :to="'/engineering-lab/' + l.id">
              <component :is="l.icon" :size="20" />
              <div><strong>{{ l.title }}</strong><p>{{ l.intro }}</p></div>
              <ArrowUpRight :size="17" />
            </RouterLink>
          </section>
        </template>
        <RankingLab v-else-if="current === 'retrieval'" :data="reports.retrieval!" />
        <VectorLab v-else-if="current === 'vectors'" :data="reports.vectors!" />
        <IngestionLab v-else-if="current === 'ingestion'" :data="reports.ingestion!" />
        <ReliabilityLab v-else-if="current === 'reliability'" :data="reports.reliability!" />
        <ArchitectureLab v-else :data="reports as Reports" />
      </template>
      <nav v-if="lab" class="panel" aria-label="Experiment evidence">
        <h2>Sources and evidence</h2>
        <div class="row links">
          <a v-for="[label, path] in evidence[lab.id]" :key="path" :href="source + path">{{ label }} ↗</a>
        </div>
      </nav>
    </div>
  </PublicLayout>
</template>
