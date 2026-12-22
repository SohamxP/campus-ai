<script setup lang="ts">
import { computed } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Badge, Button } from 'frappe-ui'
import AppShell from '@/components/AppShell.vue'

const route = useRoute()
const router = useRouter()

const sections = [
  { id: 'overview', label: 'Overview', to: '/engineering-lab' },
  { id: 'retrieval', label: 'Retrieval', to: '/engineering-lab/retrieval' },
  { id: 'vectors', label: 'Vector search', to: '/engineering-lab/vectors' },
  { id: 'ingestion', label: 'Ingestion', to: '/engineering-lab/ingestion' },
  { id: 'reliability', label: 'Reliability', to: '/engineering-lab/reliability' },
  { id: 'architecture', label: 'Architecture', to: '/engineering-lab/architecture' },
]

const current = computed(() => String(route.meta.labSection || 'overview'))
</script>

<template>
  <AppShell :breadcrumb="`Engineering Lab / ${current}`">
    <div class="flex flex-wrap items-center gap-2">
      <Badge theme="green" variant="subtle" label="Public · anonymous access" />
      <Badge theme="gray" variant="subtle" label="Milestone 7 target" />
    </div>

    <h1 class="mt-3 text-2xl font-semibold tracking-tight text-[var(--ink-gray-9)]">
      Engineering Lab — {{ current }}
    </h1>
    <p class="mt-2 max-w-2xl text-sm leading-6 text-[var(--ink-gray-6)]">
      Route shell verified with Frappe UI and zero credentials required. Full benchmark snapshots,
      interactive charts, and deterministic simulations migrate in Milestone 7.
    </p>

    <div class="mt-5 flex flex-wrap gap-2">
      <Button
        v-for="s in sections"
        :key="s.id"
        :variant="current === s.id ? 'solid' : 'outline'"
        :label="s.label"
        @click="router.push(s.to)"
      />
    </div>
  </AppShell>
</template>
