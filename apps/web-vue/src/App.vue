<script setup lang="ts">
import { RouterView, useRoute } from 'vue-router'
import { authState } from '@/stores/auth'
import ErrorBoundary from '@/components/ErrorBoundary.vue'
const route = useRoute()
</script>

<template>
  <ErrorBoundary>
    <RouterView :key="route.meta.requiresAuth ? authState.user?.id : route.name === 'reset-password' ? 'recovery' : undefined" />
  </ErrorBoundary>
</template>
