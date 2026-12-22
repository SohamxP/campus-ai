<script setup lang="ts">
import { computed, ref } from 'vue'
import { Badge, Button, Progress, TabList, TabPanel, TabTrigger, Tabs } from 'frappe-ui'
import { BookOpen, FileText, Layers, CheckCircle2, RotateCw } from '@lucide/vue'

type TabKey = 'qa' | 'documents' | 'flashcards' | 'quiz'

const activeTab = ref<TabKey>('qa')
const selectedCitation = ref<1 | 2>(1)
const flipped = ref(false)
const lastRating = ref('')
const selectedOption = ref<number | null>(null)

const citations = {
  1: {
    file: '04-virtual-memory.pdf',
    page: 12,
    excerpt:
      'When a referenced virtual page is not marked present in the page table, the MMU triggers a page fault so the operating system can load the frame from backing storage and resume the instruction.',
  },
  2: {
    file: '04-virtual-memory.pdf',
    page: 15,
    excerpt:
      'A translation lookaside buffer (TLB) caches recent virtual-to-physical mappings to avoid walking multi-level page tables on every memory access.',
  },
} as const

const activeCitation = computed(() => citations[selectedCitation.value])

const documents = [
  { name: '04-virtual-memory.pdf', pages: 24, status: 'Indexed', theme: 'green' as const },
  { name: '05-scheduling-notes.pdf', pages: 18, status: 'Indexed', theme: 'green' as const },
  { name: '06-file-systems-draft.pdf', pages: 14, status: 'Processing', theme: 'amber' as const },
  { name: 'lab3-handout.pdf', pages: 9, status: 'Queued', theme: 'gray' as const },
]

const reviewIntervals: Record<string, string> = {
  Again: 'Due again in 10 minutes',
  Hard: 'Scheduled in 1 day',
  Good: 'Scheduled in 3 days',
  Easy: 'Scheduled in 7 days',
}

function rateCard(label: string) {
  lastRating.value = `${label} — ${reviewIntervals[label]}`
}

const quizOptions = [
  'The CPU flushes the entire physical memory frame.',
  'The MMU raises a page fault so the OS loads the missing page.',
  'The TLB converts the virtual address without page-table lookup.',
  'The process is immediately terminated by the scheduler.',
]
const correctOption = 1

const masteryTopics = [
  { topic: 'Virtual memory & paging', score: 82 },
  { topic: 'CPU scheduling', score: 64 },
  { topic: 'Synchronization primitives', score: 45 },
]
</script>

<template>
  <section class="preview-frame" aria-label="Interactive product preview using synthetic sample data">
    <div class="preview-bar">
      <div class="preview-course">
        <span class="preview-dot" aria-hidden="true" />
        <span class="preview-course-title">CS 240 · Operating Systems</span>
      </div>
      <Badge theme="gray" variant="subtle" size="sm" label="Synthetic preview · Not live output" />
    </div>

    <Tabs v-model="activeTab">
      <div class="preview-tabs">
        <TabList variant="underline" size="sm">
          <TabTrigger value="qa" label="Q&A" :icon-left="BookOpen" />
          <TabTrigger value="documents" label="Documents" :icon-left="FileText" />
          <TabTrigger value="flashcards" label="Flashcards" :icon-left="Layers" />
          <TabTrigger value="quiz" label="Quiz" :icon-left="CheckCircle2" />
        </TabList>
      </div>

      <TabPanel value="qa" class="preview-body">
        <div class="qa-question">
          <span class="qa-label">You asked</span>
          <p>How does the OS handle a missing page while keeping address translation fast?</p>
        </div>

        <div class="qa-answer">
          <span class="qa-label">Grounded response</span>
          <p>
            If a virtual page is absent from the page table, the MMU raises a page fault so the
            kernel can fetch the page from backing storage and retry the instruction<button
              type="button"
              class="cite-chip"
              :data-active="selectedCitation === 1"
              :aria-pressed="selectedCitation === 1"
              @click="selectedCitation = 1"
            >[1]</button>.
            For repeated translations, a TLB caches recent virtual-to-physical entries so most
            lookups avoid multi-level table walks<button
              type="button"
              class="cite-chip"
              :data-active="selectedCitation === 2"
              :aria-pressed="selectedCitation === 2"
              @click="selectedCitation = 2"
            >[2]</button>.
          </p>
        </div>

        <div class="source-drawer" role="region" aria-label="Selected source excerpt">
          <div class="source-head">
            <span class="source-file">{{ activeCitation.file }} · p. {{ activeCitation.page }}</span>
            <Badge theme="gray" variant="outline" size="sm" :label="`Source [${selectedCitation}]`" />
          </div>
          <p class="source-excerpt">“{{ activeCitation.excerpt }}”</p>
          <p class="source-hint">Select [1] or [2] above to inspect the cited page excerpt.</p>
        </div>
      </TabPanel>

      <TabPanel value="documents" class="preview-body">
        <div class="doc-list" role="list">
          <div v-for="doc in documents" :key="doc.name" class="doc-row" role="listitem">
            <div class="doc-main">
              <FileText :size="15" class="doc-icon" />
              <div>
                <p class="doc-name">{{ doc.name }}</p>
                <p class="doc-meta">{{ doc.pages }} pages · Course-scoped PDF</p>
              </div>
            </div>
            <Badge :theme="doc.theme" variant="subtle" size="sm" :label="doc.status" />
          </div>
        </div>
        <p class="preview-footnote">
          Documents stay scoped to their owning account and course. Retrieval filters strictly by
          course ownership.
        </p>
      </TabPanel>

      <TabPanel value="flashcards" class="preview-body">
        <button
          type="button"
          class="flashcard"
          :aria-pressed="flipped"
          @click="flipped = !flipped"
        >
          <span class="flashcard-meta">
            <span>{{ flipped ? 'Back · Answer' : 'Front · Prompt' }}</span>
            <span class="flashcard-topic">Virtual memory · p. 15</span>
          </span>
          <span class="flashcard-text">
            {{
              flipped
                ? 'A small hardware cache (TLB) storing recent virtual-to-physical page translations to reduce page-table walks.'
                : 'What role does the TLB play during virtual address translation?'
            }}
          </span>
          <span class="flashcard-flip-hint">
            <RotateCw :size="13" />
            <span>{{ flipped ? 'Click to show prompt' : 'Click to reveal answer' }}</span>
          </span>
        </button>

        <div class="rating-row" role="group" aria-label="Preview review ratings">
          <Button
            v-for="label in ['Again', 'Hard', 'Good', 'Easy']"
            :key="label"
            variant="outline"
            size="sm"
            :label="label"
            @click="rateCard(label)"
          />
        </div>
        <p class="preview-footnote" role="status">
          {{ lastRating || 'Sample spaced-repetition rating — updates preview state only.' }}
        </p>
      </TabPanel>

      <TabPanel value="quiz" class="preview-body">
        <div class="quiz-block">
          <span class="qa-label">Adaptive check · Synthetic item</span>
          <p class="quiz-prompt">
            What happens when a process accesses a virtual page not marked present in the page table?
          </p>
          <div class="quiz-options">
            <button
              v-for="(option, index) in quizOptions"
              :key="option"
              type="button"
              class="quiz-option"
              :data-state="
                selectedOption === null
                  ? 'idle'
                  : index === correctOption
                    ? 'correct'
                    : index === selectedOption
                      ? 'wrong'
                      : 'dim'
              "
              @click="selectedOption = index"
            >
              {{ option }}
            </button>
          </div>
          <p v-if="selectedOption !== null" class="quiz-feedback" role="status">
            {{
              selectedOption === correctOption
                ? 'Correct — the MMU raises a page fault and the OS loads the missing frame from storage.'
                : 'Not quite — the MMU raises a page fault so the OS can load the missing page from storage.'
            }}
          </p>
        </div>

        <div class="mastery-block">
          <div class="mastery-head">
            <span class="qa-label">Sample mastery breakdown</span>
            <span class="mastery-note">Fictional progress</span>
          </div>
          <div v-for="item in masteryTopics" :key="item.topic" class="mastery-row">
            <div class="mastery-label-row">
              <span>{{ item.topic }}</span>
              <span>{{ item.score }}%</span>
            </div>
            <Progress :value="item.score" size="sm" />
          </div>
        </div>
      </TabPanel>
    </Tabs>
  </section>
</template>

<style scoped>
.preview-frame {
  border: 1px solid var(--outline-gray-2);
  border-radius: 12px;
  background: var(--surface-base);
  overflow: hidden;
}

.preview-bar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
  padding: 12px 16px;
  background: var(--surface-gray-1);
  border-bottom: 1px solid var(--outline-gray-1);
}

.preview-course {
  display: inline-flex;
  align-items: center;
  gap: 8px;
}

.preview-dot {
  width: 8px;
  height: 8px;
  border-radius: 999px;
  background: var(--ink-blue-6, #2563eb);
}

.preview-course-title {
  font-size: 13px;
  font-weight: 600;
  color: var(--ink-gray-9);
}

.preview-tabs {
  padding: 0 12px;
  overflow-x: auto;
}

.preview-tabs :deep([role='tab'][aria-selected='false']) {
  color: var(--ink-gray-6);
}

.preview-tabs :deep([role='tab'][aria-selected='false'] > span) {
  color: var(--ink-gray-6);
}

.preview-body {
  padding: 20px;
  min-height: 290px;
}

.qa-label {
  display: block;
  font-size: 11px;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.04em;
  color: var(--ink-gray-6);
  margin-bottom: 6px;
}

.qa-question {
  padding-bottom: 14px;
  border-bottom: 1px solid var(--outline-gray-1);
}

.qa-question p {
  margin: 0;
  font-size: 14px;
  font-weight: 500;
  color: var(--ink-gray-9);
  line-height: 1.5;
}

.qa-answer {
  padding-top: 14px;
}

.qa-answer p {
  margin: 0;
  font-size: 14px;
  line-height: 1.65;
  color: var(--ink-gray-8);
}

.cite-chip {
  display: inline-flex;
  align-items: center;
  justify-content: center;
  margin-left: 3px;
  margin-right: 1px;
  padding: 0 5px;
  min-width: 24px;
  height: 19px;
  border: 1px solid var(--outline-gray-2);
  border-radius: 4px;
  background: var(--surface-gray-1);
  color: var(--ink-gray-8);
  font-size: 11px;
  font-weight: 600;
  vertical-align: baseline;
  cursor: pointer;
}

.cite-chip[data-active='true'] {
  background: var(--ink-gray-9);
  color: var(--surface-base);
  border-color: var(--ink-gray-9);
}

.source-drawer {
  margin-top: 16px;
  padding: 12px 14px;
  border: 1px solid var(--outline-gray-1);
  border-radius: 8px;
  background: var(--surface-gray-1);
}

.source-head {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 8px;
}

.source-file {
  font-size: 12px;
  font-weight: 600;
  color: var(--ink-gray-9);
}

.source-excerpt {
  margin: 8px 0 0;
  font-size: 13px;
  line-height: 1.55;
  color: var(--ink-gray-7);
}

.source-hint {
  margin: 8px 0 0;
  font-size: 11.5px;
  color: var(--ink-gray-6);
}

.doc-list {
  display: flex;
  flex-direction: column;
}

.doc-row {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 12px 0;
  border-bottom: 1px solid var(--outline-gray-1);
}

.doc-row:first-child {
  padding-top: 2px;
}

.doc-main {
  display: flex;
  align-items: center;
  gap: 10px;
  min-width: 0;
}

.doc-icon {
  color: var(--ink-gray-5);
  flex: none;
}

.doc-name {
  margin: 0;
  font-size: 13.5px;
  font-weight: 500;
  color: var(--ink-gray-9);
  word-break: break-all;
}

.doc-meta {
  margin: 2px 0 0;
  font-size: 12px;
  color: var(--ink-gray-6);
}

.flashcard {
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  gap: 18px;
  width: 100%;
  min-height: 178px;
  padding: 18px;
  border: 1px solid var(--outline-gray-2);
  border-radius: 10px;
  background: var(--surface-gray-1);
  color: var(--ink-gray-9);
  text-align: left;
  cursor: pointer;
}

.flashcard:hover {
  border-color: var(--ink-gray-5);
}

.flashcard-meta {
  display: flex;
  flex-wrap: wrap;
  justify-content: space-between;
  gap: 6px;
  font-size: 11.5px;
  font-weight: 600;
  color: var(--ink-gray-6);
}

.flashcard-topic {
  font-weight: 500;
}

.flashcard-text {
  font-size: 15.5px;
  font-weight: 500;
  line-height: 1.5;
  color: var(--ink-gray-9);
}

.flashcard-flip-hint {
  display: inline-flex;
  align-items: center;
  gap: 6px;
  font-size: 12px;
  color: var(--ink-gray-6);
}

.rating-row {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  margin-top: 14px;
}

.preview-footnote {
  margin: 12px 0 0;
  font-size: 12px;
  line-height: 1.5;
  color: var(--ink-gray-6);
}

.quiz-prompt {
  margin: 0 0 12px;
  font-size: 14px;
  font-weight: 500;
  line-height: 1.5;
  color: var(--ink-gray-9);
}

.quiz-options {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.quiz-option {
  width: 100%;
  padding: 9px 12px;
  border: 1px solid var(--outline-gray-2);
  border-radius: 7px;
  background: var(--surface-base);
  color: var(--ink-gray-8);
  font-size: 13px;
  line-height: 1.4;
  text-align: left;
  cursor: pointer;
}

.quiz-option:hover {
  background: var(--surface-gray-1);
}

.quiz-option[data-state='correct'] {
  border-color: #16a34a;
  color: var(--ink-gray-9);
  font-weight: 500;
}

.quiz-option[data-state='wrong'] {
  border-color: #dc2626;
  color: var(--ink-gray-9);
}

.quiz-option[data-state='dim'] {
  opacity: 0.6;
}

.quiz-feedback {
  margin: 10px 0 0;
  font-size: 12.5px;
  line-height: 1.5;
  color: var(--ink-gray-7);
}

.mastery-block {
  margin-top: 18px;
  padding-top: 14px;
  border-top: 1px solid var(--outline-gray-1);
}

.mastery-head {
  display: flex;
  align-items: baseline;
  justify-content: space-between;
  gap: 8px;
  margin-bottom: 10px;
}

.mastery-note {
  font-size: 11.5px;
  color: var(--ink-gray-6);
}

.mastery-row {
  margin-top: 10px;
}

.mastery-label-row {
  display: flex;
  justify-content: space-between;
  font-size: 12.5px;
  color: var(--ink-gray-7);
  margin-bottom: 5px;
}
</style>
