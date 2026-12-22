<script setup lang="ts">
import { computed, onBeforeUnmount, ref, watch } from 'vue'
import { Alert, Button, Dialog, Skeleton } from 'frappe-ui'
import { ArrowUpRight } from '@lucide/vue'
import { getSourceExcerpt, type ConversationReply, type SourceExcerpt } from '@/lib/api'
import { answerBlocks, inlineParts } from '@/lib/study'
import { authState } from '@/stores/auth'

const props = defineProps<{ turn: ConversationReply; owner: string; courseId: string }>()
const blocks = computed(() => answerBlocks(props.turn).map(block => ({
  ...block,
  parts: block.kind === 'code' ? [] : inlineParts(block.text, props.turn.sources.length),
})))
const open = ref(false)
const selected = ref(1)
const source = computed(() => props.turn.sources[selected.value - 1])
const excerpt = ref<SourceExcerpt>()
const error = ref('')
let request: AbortController | undefined

watch(open, visible => {
  if (!visible) request?.abort()
})
onBeforeUnmount(() => request?.abort())

async function inspect(index: number) {
  if (authState.user?.id !== props.owner) return
  request?.abort()
  const current = new AbortController()
  request = current
  selected.value = index
  excerpt.value = undefined
  error.value = ''
  open.value = true
  try {
    const result = await getSourceExcerpt(props.courseId, source.value.chunk_id, props.owner, current.signal, authState.accessToken)
    if (current.signal.aborted || authState.user?.id !== props.owner) return
    if (result.chunk_id !== source.value.chunk_id || result.document_id !== source.value.document_id) {
      throw new Error('This source has changed.')
    }
    excerpt.value = result
  } catch (err) {
    if (!current.signal.aborted) error.value = err instanceof Error ? err.message : 'Source unavailable.'
  }
}
</script>

<template>
  <div class="answer space-y-2">
    <template v-for="(block, i) in blocks" :key="i">
      <pre v-if="block.kind === 'code'"><code>{{ block.text }}</code></pre>
      <component :is="block.kind === 'heading' ? 'h3' : 'p'" v-else :class="block.kind">
        <strong v-if="block.kind === 'background'" class="block text-xs">General academic background · unverified against course materials</strong>
        <template v-for="(part, j) in block.parts" :key="j">
          <button v-if="part.citation" type="button" class="citation" aria-haspopup="dialog"
            :aria-label="'Inspect source ' + part.citation" @click="inspect(part.citation)">[{{ part.citation }}]</button>
          <strong v-else-if="part.bold">{{ part.text }}</strong>
          <code v-else-if="part.code">{{ part.text }}</code>
          <template v-else>{{ part.text }}</template>
        </template>
      </component>
    </template>
    <p v-if="turn.citation_status === 'invalid_markers'" class="text-[var(--ink-red-6)]">Some citation numbers were invalid.</p>
    <details v-if="turn.sources.length">
      <summary class="cursor-pointer text-[var(--muted)]">Course passages · {{ turn.sources.length }}</summary>
      <p class="text-xs text-[var(--muted)]">{{ turn.citation_status === 'no_citations'
        ? 'The answer did not cite any retrieved passages.'
        : 'Citation numbers identify passages. Check each passage to verify the claim.' }}</p>
      <button v-for="(item, i) in turn.sources" :key="item.chunk_id" type="button"
        class="source" aria-haspopup="dialog" @click="inspect(i + 1)">
        <span>[{{ i + 1 }}] {{ item.filename }} · p. {{ item.page_number }}
          <small>{{ turn.cited_source_numbers?.includes(i + 1) ? 'Cited' : 'Retrieved' }}</small>
        </span>
        <ArrowUpRight class="shrink-0" :size="14" />
      </button>
    </details>
    <Dialog v-if="source" v-model:open="open" :title="'Source ' + selected" size="lg">
      <p class="mb-3 break-words text-sm font-medium">{{ excerpt?.filename || source.filename }} · Page {{ excerpt?.page_number ?? source.page_number }}</p>
      <Alert v-if="error" theme="amber" title="Passage unavailable" :description="error" />
      <blockquote v-else-if="excerpt" class="whitespace-pre-wrap break-words border-l-2 border-[var(--outline-gray-3)] pl-3 text-sm leading-6">{{ excerpt.excerpt }}</blockquote>
      <Skeleton v-else class="h-20 w-full rounded" role="status" aria-label="Loading passage" />
      <p class="mt-3 text-xs text-[var(--ink-gray-6)]">Compare the current passage with the answer. A citation alone does not verify a claim.</p>
      <template #actions>
        <Button v-if="error" label="Retry" @click="inspect(selected)" />
        <Button label="Close" @click="open = false" />
      </template>
    </Dialog>
  </div>
</template>

<style scoped>
.answer { line-height: 1.65; overflow-wrap: anywhere; }
.answer p { white-space: pre-wrap; }
.heading { font-weight: 650; }
.bullet { display: list-item; list-style-type: disc; margin-left: 20px; }
.background, pre, code { background: var(--surface-gray-2); border-radius: 6px; padding: 2px 4px; }
.background, pre { padding: 12px; }
pre { white-space: pre-wrap; font-size: 13px; }
.citation { background: var(--surface-gray-2); color: var(--ink-blue-7); padding: 0 5px; border-radius: 5px; font-size: 12px; font-weight: 600; }
.citation:hover, .source:hover { background: var(--surface-gray-3); }
details { font-size: 13px; }
.source { display: flex; align-items: center; justify-content: space-between; gap: 8px; width: 100%; padding: 7px; margin-top: 6px; border: 1px solid var(--line); border-radius: 6px; text-align: left; }
.source small { color: var(--muted); }
</style>
