<script setup lang="ts">
import { ref, computed, watch } from 'vue'
import { Select, Badge, Button } from 'frappe-ui'
import { queueScenarios, lifecycleScenarios } from './scenarios'
import DataTable from './DataTable.vue'

const { queue = false } = defineProps<{ queue?: boolean }>()
const scenarios = queue ? queueScenarios : lifecycleScenarios
const id = ref(queue ? 'sigkill' : 'index_backfill')
const scenario = computed(() => scenarios.find(s => s.id === id.value)!)
const index = ref(0)
watch(id, () => { index.value = 0 })
const step = computed(() => scenario.value.steps[index.value])
const title = queue ? 'Queue claims, fencing and retries' : 'Document versions and index lifecycle'
</script>

<template>
  <section class="panel" :aria-label="title">
    <div class="row"><h2>{{ title }}</h2><Badge theme="blue" label="Deterministic simulation" /></div>
    <div class="fields">
      <Select v-model="id" :label="queue ? 'Queue scenario' : 'Lifecycle scenario'"
        :options="scenarios.map(s => ({ value: s.id, label: s.label }))" />
    </div>
    <p>{{ scenario.summary }}</p>
    <div class="row">
      <Button label="Prev" variant="outline" :disabled="!index" @click="index--" />
      <span>Step {{ index+1 }} / {{ scenario.steps.length }}</span>
      <Button label="Next" variant="solid" :disabled="index === scenario.steps.length-1" @click="index++" />
      <Button label="Reset" variant="ghost" @click="index = 0" />
    </div>
    <div class="split">
      <div>
        <button v-for="(s,i) in scenario.steps" :key="s.title" type="button" :aria-current="index === i ? 'step' : undefined"
          :data-active="index === i" class="block w-full rounded-lg px-3 py-2 text-left" @click="index = i">
          {{ i+1 }}. {{ s.title }}
        </button>
      </div>
      <div class="box" aria-live="polite">
        <h3>{{ step.title }}</h3>
        <code>{{ step.sqlRef }}</code>
        <p>{{ step.note }}</p>
        <template v-if="'actor' in step">
          <strong>{{ step.actor }} · {{ step.invariant }}</strong>
          <dl class="stats">
            <div v-for="(value,key) in { status: step.status, attempt_count: step.attempt, lease_owner: step.leaseOwner, progress_stage: step.stage, chunks_written: step.chunks }" :key="key">
              <dt>{{ key }}</dt><dd>{{ value }}</dd>
            </div>
          </dl>
        </template>
        <template v-else>
          <strong>Visible to queries · {{ step.visibleToQueries }}</strong>
          <DataTable label="Document versions" :columns="['Version','Status','Active','Chunks']"
            :rows="step.docVersions.map(d => [d.version,d.status,d.active,d.chunks])" />
          <p v-if="step.deletedAt">documents.deleted_at = {{ step.deletedAt }}</p>
          <DataTable label="Index versions" :columns="['Index','Status','Active','Cursor','Backfilled']"
            :rows="step.indexVersions.map(v => [v.name,v.status,v.isActive,v.cursor,v.backfilled])" />
        </template>
      </div>
    </div>
  </section>
</template>
