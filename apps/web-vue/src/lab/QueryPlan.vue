<script setup lang="ts">
import type { Config } from './vectors'
defineProps<{ label: string, plan: Config['explain'] | Config['cold'] }>()
</script>

<template>
  <div class="box">
    <strong>{{ label }}</strong>
    <template v-if="plan">
      <p>Planning {{ plan.planning_time_ms }} ms · Execution {{ plan.execution_time_ms }} ms</p>
      <code v-for="(scan,i) in plan.scans" :key="i" class="block">
        {{ scan.node_type }} {{ scan.index_name }} · {{ scan.actual_rows }} rows ·
        shared blocks {{ scan.shared_hit_blocks }} hit / {{ scan.shared_read_blocks }} read
      </code>
    </template>
    <p v-else>No plan recorded for this configuration.</p>
  </div>
</template>
