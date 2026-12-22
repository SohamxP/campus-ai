<script setup lang="ts">
import { computed, ref, watch } from 'vue'
import { Alert, Button, Dialog, TextInput } from 'frappe-ui'
import { Trash2 } from '@lucide/vue'
import type { Course } from '@/lib/api'
import { validateCourse } from '@/lib/dashboard.mjs'

export type CourseDialogMode =
  | { kind: 'create' }
  | { kind: 'edit'; course: Course }
  | { kind: 'delete'; course: Course }
  | null

const props = defineProps<{
  mode: CourseDialogMode
  busy: boolean
  error: string
}>()

const emit = defineEmits<{
  close: []
  submit: [payload: { name: string; code: string }]
}>()

const name = ref('')
const code = ref('')
const localError = ref('')

const isOpen = computed({
  get: () => props.mode !== null,
  set: (value: boolean) => {
    if (!value && !props.busy) emit('close')
  },
})

const isDelete = computed(() => props.mode?.kind === 'delete')
const isEdit = computed(() => props.mode?.kind === 'edit')

const dialogTitle = computed(() => {
  if (isDelete.value) return 'Delete course?'
  if (isEdit.value) return 'Edit course'
  return 'New course'
})

const dialogMessage = computed(() => {
  if (props.mode?.kind === 'delete') {
    return `This permanently removes "${props.mode.course.name}" and its study materials. This action cannot be undone.`
  }
  if (props.mode?.kind === 'edit') {
    return 'Update the course name or code. Your documents and study history stay in place.'
  }
  return 'Give your course a name. You can upload lecture PDFs and start studying right away.'
})

const displayedError = computed(() => localError.value || props.error)

watch(
  () => props.mode,
  next => {
    localError.value = ''
    if (next?.kind === 'edit') {
      name.value = next.course.name
      code.value = next.course.code ?? ''
    } else if (next?.kind === 'create') {
      name.value = ''
      code.value = ''
    }
  },
  { immediate: true },
)

function handleSubmit() {
  if (!props.mode || props.busy) return
  if (!isDelete.value) {
    const problem = validateCourse(name.value, code.value)
    if (problem) {
      localError.value = problem
      return
    }
  }
  localError.value = ''
  emit('submit', { name: name.value.trim(), code: code.value.trim() })
}
</script>

<template>
  <Dialog
    v-model:open="isOpen"
    :title="dialogTitle"
    :theme="isDelete ? 'red' : undefined"
    :icon="isDelete ? Trash2 : undefined"
    size="md"
    :dismissible="!busy"
    :show-close-button="!busy"
  >
    <template #default>
      <p class="mb-4 text-sm leading-relaxed text-[var(--ink-gray-6)]">
        {{ dialogMessage }}
      </p>

      <form id="course-dialog-form" class="space-y-4" @submit.prevent="handleSubmit">
        <template v-if="!isDelete">
          <TextInput
            v-model="name"
            label="Course name"
            required
            :disabled="busy"
            placeholder="e.g. Data Structures & Algorithms"
            maxlength="120"
            autofocus
          />
          <TextInput
            v-model="code"
            label="Course code"
            description="Optional short identifier shown in badges and the sidebar."
            :disabled="busy"
            placeholder="e.g. CSE 3318"
            maxlength="40"
          />
        </template>

        <Alert
          v-if="displayedError"
          theme="red"
          :title="isDelete ? 'Could not delete course' : 'Check course details'"
          :description="displayedError"
        />
      </form>
    </template>

    <template #actions="{ close }">
      <div class="flex w-full items-center justify-end gap-2">
        <Button
          type="button"
          variant="outline"
          label="Cancel"
          :disabled="busy"
          @click="close"
        />
        <Button
          type="submit"
          form="course-dialog-form"
          variant="solid"
          :theme="isDelete ? 'red' : 'gray'"
          :loading="busy"
          :label="isDelete ? 'Delete course' : isEdit ? 'Save changes' : 'Create course'"
        />
      </div>
    </template>
  </Dialog>
</template>
