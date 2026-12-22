<script setup lang="ts">
import { highlights, type Reports } from './reports'
const { data } = defineProps<{ data: Reports }>()
const metrics = highlights(data)
</script>

<template>
  <nav aria-label="Recorded results" class="grid grid-cols-2 gap-3 lg:grid-cols-4">
    <RouterLink v-for="item in metrics" :key="item.id" :to="'/engineering-lab/' + item.id" class="tile">
      <span>{{ item.label }}</span>
      <strong class="block text-2xl tracking-tight">{{ item.value }}</strong>
      {{ item.unit }}
      <small class="block">{{ item.note }}</small>
    </RouterLink>
  </nav>
</template>
