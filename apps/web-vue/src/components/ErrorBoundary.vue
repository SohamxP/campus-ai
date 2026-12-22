<script setup lang="ts">
import { ref, onErrorCaptured } from 'vue'
import { Alert, Button } from 'frappe-ui'

const errorMessage = ref('')

onErrorCaptured(err => {
  errorMessage.value = err instanceof Error ? err.message : 'An unexpected error occurred.'
  return false
})

function reset() {
  errorMessage.value = ''
  window.location.reload()
}
</script>

<template>
  <div v-if="errorMessage" class="mx-auto max-w-lg px-4 py-16">
    <Alert theme="red" title="Something went wrong" :description="errorMessage" />
    <div class="mt-4">
      <Button variant="solid" label="Reload page" @click="reset" />
    </div>
  </div>
  <slot v-else />
</template>
