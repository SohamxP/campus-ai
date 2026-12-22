<script setup lang="ts">
defineProps<{
  label: string
  columns: string[]
  rows: (string | number | boolean)[][]
  selected?: string
}>()
</script>

<template>
  <div class="table-wrap" tabindex="0" role="region" :aria-label="label">
    <table :aria-label="label">
      <thead><tr><th v-for="column in columns" :key="column" scope="col">{{ column }}</th></tr></thead>
      <tbody>
        <tr v-for="row in rows" :key="String(row[0])" :data-active="selected === row[0]">
          <th scope="row"><slot name="key" :id="String(row[0])">{{ row[0] }}</slot></th>
          <td v-for="(cell, i) in row.slice(1)" :key="i">{{ cell }}</td>
        </tr>
      </tbody>
    </table>
  </div>
</template>
