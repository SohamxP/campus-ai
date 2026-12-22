<script setup lang="ts">
import { ref, onMounted, onUnmounted } from 'vue'
import { Alert } from 'frappe-ui'

const online = ref(typeof navigator === 'undefined' ? true : navigator.onLine)

function update() {
  online.value = navigator.onLine
}

onMounted(() => {
  window.addEventListener('online', update)
  window.addEventListener('offline', update)
})

onUnmounted(() => {
  window.removeEventListener('online', update)
  window.removeEventListener('offline', update)
})
</script>

<template>
  <div v-if="!online" role="status" class="mb-4">
    <Alert
      theme="amber"
      title="You're offline"
      description="Reconnect to sync course materials and use study tools."
    />
  </div>
</template>
