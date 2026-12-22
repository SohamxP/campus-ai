<script setup lang="ts">
import { watch } from 'vue'
import { useRouter } from 'vue-router'
import { authState } from '@/stores/auth'
import StudyWorkspace from '@/components/study/StudyWorkspace.vue'

defineProps<{ courseId: string }>()
const router = useRouter()
watch(() => authState.user, user => {
  if (!user) router.replace('/auth')
}, { immediate: true })
</script>

<template>
  <!-- Remount all private state together on course and identity changes. -->
  <StudyWorkspace
    v-if="authState.user"
    :key="authState.user.id + ':' + courseId"
    :owner="authState.user.id"
    :course-id="courseId"
  />
</template>
