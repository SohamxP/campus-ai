<script setup lang="ts">
import { computed } from 'vue'
import type { Reports } from './reports'

const { phases, log, slo } = defineProps<{
  phases: Reports['reliability']['retrieval_unpooled']['phases']
  log?: boolean
  slo?: number
}>()
const selected = defineModel<string>()
const series = computed(() => slo ? ['p50','p95','p99'] : ['Offered','200 OK','SLO'])
const groups = computed(() => phases.map(p => ({
  id: p.name,
  label: p.name.split('_')[0] + ' ' + p.target_rps,
  values: slo ? [p.latency_ms.p50,p.latency_ms.p95,p.latency_ms.p99] : [p.throughput_rps,p.goodput_200_rps,p.slo_goodput_rps],
})))
const max = computed(() => Math.max(slo ?? 0, ...groups.value.flatMap(g => g.values))*1.05)
function position(value: number) {
  const fraction = log ? Math.log(value/10)/Math.log(max.value/10) : value/max.value
  return fraction*100 + '%'
}
</script>

<template>
  <figure class="box">
    <h3>{{ slo ? 'Latency (ms)' : 'Throughput (requests/s)' }}</h3>
    <small>{{ slo ? 'p95 target ≤ ' + slo + ' ms · ' + (log ? 'Log from 10 ms' : 'Linear from zero') : 'SLO goodput counts 200s within 100 ms.' }}</small>
    <button v-for="group in groups" :key="group.id" type="button"
      :aria-pressed="group.id === selected" :data-active="group.id === selected" @click="selected = group.id">
      <strong>{{ group.label }}</strong>
      <span v-for="(value,i) in group.values" :key="i" class="series">
        {{ series[i] }}
        <span class="track"><span :style="{ width: position(value) }" />
          <i v-if="slo" :style="{ left: position(slo) }" />
        </span>
        <b>{{ value.toFixed(2) }}</b>
      </span>
    </button>
  </figure>
</template>

<style scoped>
figure button { display: block; width: 100%; padding: 7px 10px; text-align: left; border-radius: 8px; margin-top: 5px; text-transform: capitalize }
button:hover { box-shadow: inset 0 0 0 1px var(--link) }
.series { display: grid; grid-template-columns: 50px 1fr 56px; align-items: center; gap: 6px; font-size: 12px; text-transform: none }
.track { background: var(--surface-gray-2); position: relative }
.track span { display: block; height: 7px; background: var(--ink-gray-6) }
.series:nth-of-type(2) .track span { background: var(--link) }
.series:nth-of-type(3) .track span { background: var(--ink-green-6) }
i { position: absolute; top: -3px; height: 13px; border-left: 2px solid var(--ink-orange-6) }
b { text-align: right; font-weight: 500 }
</style>
