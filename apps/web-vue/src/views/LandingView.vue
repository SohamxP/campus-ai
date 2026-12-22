<script setup lang="ts">
import { useRouter } from 'vue-router'
import { Badge, Button } from 'frappe-ui'
import { FlaskConical, ArrowRight } from '@lucide/vue'
import AppShell from '@/components/AppShell.vue'

const router = useRouter()
</script>

<template>
  <AppShell breadcrumb="Welcome">
    <section class="mx-auto max-w-2xl py-10">
      <Badge theme="blue" variant="subtle" label="Vue 3 · Frappe UI Foundation" />
      <h1 class="mt-4 text-3xl font-semibold tracking-tight text-[var(--ink-gray-9)]">
        CampusAI
      </h1>
      <p class="mt-3 text-base leading-7 text-[var(--ink-gray-6)]">
        Organize course PDFs, ask grounded questions with source citations, generate flashcards
        and adaptive quizzes, and inspect the retrieval benchmarks behind it.
      </p>
      <div class="mt-6 flex flex-wrap items-center gap-3">
        <Button variant="solid" label="Sign in" @click="router.push('/auth')">
          <template #suffix>
            <ArrowRight :size="15" />
          </template>
        </Button>
        <Button variant="outline" label="Open Engineering Lab" @click="router.push('/engineering-lab')">
          <template #prefix>
            <FlaskConical :size="15" />
          </template>
        </Button>
      </div>
      <p class="mt-8 text-xs text-[var(--ink-gray-5)]">
        Milestone 2 foundation route. Full public landing experience arrives in Milestone 3.
      </p>
    </section>
  </AppShell>
</template>
