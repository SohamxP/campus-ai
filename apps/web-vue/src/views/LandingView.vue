<script setup lang="ts">
import { RouterLink, useRouter } from 'vue-router'
import { Badge, Button } from 'frappe-ui'
import { ArrowRight, FlaskConical } from '@lucide/vue'
import PublicLayout from '@/components/PublicLayout.vue'
import ProductPreview from '@/components/ProductPreview.vue'

const router = useRouter()

const pillars = [
  {
    index: '01',
    title: 'Grounded answers with inline citations',
    body: 'Ask questions against your uploaded lecture PDFs and click any citation to inspect the exact source filename and page excerpt.',
  },
  {
    index: '02',
    title: 'Course-scoped document organization',
    body: 'Keep syllabi, readings, and slide decks grouped by course with per-account isolation and clear processing states.',
  },
  {
    index: '03',
    title: 'Flashcards & adaptive quizzes',
    body: 'Turn indexed course notes into spaced-repetition flashcards and focused practice questions tied back to the topic and source page.',
  },
  {
    index: '04',
    title: 'Honest learning progress',
    body: 'Track per-topic accuracy and review queues from actual attempts, with no fabricated readiness scores.',
  },
]

const labLinks = [
  { label: 'Retrieval & ranking', to: '/engineering-lab/retrieval' },
  { label: 'Vector search scaling', to: '/engineering-lab/vectors' },
  { label: 'Durable ingestion', to: '/engineering-lab/ingestion' },
  { label: 'Reliability & isolation', to: '/engineering-lab/reliability' },
  { label: 'System architecture', to: '/engineering-lab/architecture' },
]
</script>

<template>
  <PublicLayout>
    <section class="hero">
      <div class="container hero-grid">
        <div class="hero-copy">
          <Badge theme="gray" variant="subtle" label="Course-grounded study workspace" />
          <h1 class="hero-title">
            Study from your own course materials, with every answer cited.
          </h1>
          <p class="hero-lead">
            CampusAI organizes lecture PDFs by course, answers questions directly from your
            passages, and builds flashcards, adaptive quizzes, and review queues from what you
            actually need to learn.
          </p>
          <div class="hero-actions">
            <Button variant="solid" size="md" label="Start studying" @click="router.push('/auth?mode=signup')">
              <template #suffix>
                <ArrowRight :size="15" />
              </template>
            </Button>
            <Button variant="outline" size="md" label="Explore Engineering Lab" @click="router.push('/engineering-lab')">
              <template #prefix>
                <FlaskConical :size="15" />
              </template>
            </Button>
          </div>
          <p class="hero-note">
            Already registered?
            <RouterLink to="/auth" class="inline-link">Sign in</RouterLink>.
            The Engineering Lab is public and requires no account.
          </p>
        </div>

        <div id="preview" class="hero-preview">
          <ProductPreview />
        </div>
      </div>
    </section>

    <section id="workflow" class="section-band section-band--surface">
      <div class="container">
        <div class="section-head">
          <p class="eyebrow">How CampusAI fits a semester</p>
          <h2 class="section-title">One quiet workspace from upload to exam review.</h2>
        </div>

        <div class="pillars-grid">
          <article v-for="item in pillars" :key="item.index" class="pillar">
            <span class="pillar-index">{{ item.index }}</span>
            <h3 class="pillar-title">{{ item.title }}</h3>
            <p class="pillar-body">{{ item.body }}</p>
          </article>
        </div>
      </div>
    </section>

    <section class="section-band">
      <div class="container lab-grid">
        <div>
          <p class="eyebrow">Engineering transparency</p>
          <h2 class="section-title">Inspect the retrieval and reliability system behind the UI.</h2>
          <p class="lab-copy">
            No marketing metrics on the landing page. The public Engineering Lab publishes the
            committed benchmark snapshots, ranking comparisons, pgvector scaling runs, durable
            ingestion scenarios, and isolation checks directly from this repository.
          </p>
          <div class="mt-6">
            <Button variant="outline" label="Open Engineering Lab" @click="router.push('/engineering-lab')">
              <template #suffix>
                <ArrowRight :size="15" />
              </template>
            </Button>
          </div>
        </div>

        <ul class="lab-list" aria-label="Engineering Lab sections">
          <li v-for="item in labLinks" :key="item.to">
            <RouterLink :to="item.to" class="lab-list-link">
              <span>{{ item.label }}</span>
              <ArrowRight :size="15" class="lab-list-arrow" />
            </RouterLink>
          </li>
        </ul>
      </div>
    </section>

    <section class="section-band closing-band">
      <div class="container closing-inner">
        <div>
          <h2 class="closing-title">Ready to organize this term’s courses?</h2>
          <p class="closing-copy">
            Create an account to upload materials, or explore the Engineering Lab first.
          </p>
        </div>
        <div class="closing-actions">
          <Button variant="solid" label="Create account" @click="router.push('/auth?mode=signup')" />
          <Button variant="outline" label="Sign in" @click="router.push('/auth')" />
        </div>
      </div>
    </section>
  </PublicLayout>
</template>

<style scoped>
.container {
  width: 100%;
  max-width: 1120px;
  margin: 0 auto;
  padding: 0 24px;
}

.hero {
  padding: 64px 0 72px;
}

.hero-grid {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(0, 1.08fr);
  gap: 52px;
  align-items: start;
}

.hero-copy {
  padding-top: 12px;
}

.hero-title {
  margin: 18px 0 0;
  font-size: clamp(2rem, 3.6vw, 2.9rem);
  font-weight: 680;
  line-height: 1.08;
  letter-spacing: -0.035em;
  color: var(--ink-gray-9);
}

.hero-lead {
  margin: 18px 0 0;
  max-width: 520px;
  font-size: 16px;
  line-height: 1.65;
  color: var(--ink-gray-6);
}

.hero-actions {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 10px;
  margin-top: 28px;
}

.hero-note {
  margin: 18px 0 0;
  font-size: 13px;
  line-height: 1.5;
  color: var(--ink-gray-5);
}

.inline-link {
  color: var(--ink-gray-9);
  font-weight: 500;
  text-decoration: underline;
  text-underline-offset: 3px;
}

.section-band {
  padding: 68px 0;
  border-top: 1px solid var(--outline-gray-1);
}

.section-band--surface {
  background: var(--surface-base);
}

.section-head {
  max-width: 620px;
  margin-bottom: 36px;
}

.eyebrow {
  margin: 0;
  font-size: 12px;
  font-weight: 600;
  letter-spacing: 0.04em;
  text-transform: uppercase;
  color: var(--ink-gray-5);
}

.section-title {
  margin: 10px 0 0;
  font-size: clamp(1.5rem, 2.5vw, 2rem);
  font-weight: 650;
  line-height: 1.18;
  letter-spacing: -0.025em;
  color: var(--ink-gray-9);
}

.pillars-grid {
  display: grid;
  grid-template-columns: repeat(2, minmax(0, 1fr));
  border-top: 1px solid var(--outline-gray-1);
}

.pillar {
  padding: 26px 28px 26px 0;
  border-bottom: 1px solid var(--outline-gray-1);
}

.pillar:nth-child(even) {
  padding-left: 28px;
  padding-right: 0;
  border-left: 1px solid var(--outline-gray-1);
}

.pillar-index {
  font-size: 12px;
  font-weight: 600;
  color: var(--ink-gray-4);
  font-variant-numeric: tabular-nums;
}

.pillar-title {
  margin: 10px 0 0;
  font-size: 17px;
  font-weight: 620;
  letter-spacing: -0.015em;
  color: var(--ink-gray-9);
}

.pillar-body {
  margin: 8px 0 0;
  font-size: 14.5px;
  line-height: 1.62;
  color: var(--ink-gray-6);
  max-width: 46ch;
}

.lab-grid {
  display: grid;
  grid-template-columns: minmax(0, 1.1fr) minmax(0, 0.9fr);
  gap: 52px;
  align-items: start;
}

.lab-copy {
  margin: 14px 0 0;
  font-size: 15px;
  line-height: 1.65;
  color: var(--ink-gray-6);
  max-width: 54ch;
}

.lab-list {
  list-style: none;
  margin: 0;
  padding: 0;
  border-top: 1px solid var(--outline-gray-1);
}

.lab-list-link {
  display: flex;
  align-items: center;
  justify-content: space-between;
  gap: 12px;
  padding: 15px 4px;
  border-bottom: 1px solid var(--outline-gray-1);
  text-decoration: none;
  font-size: 14.5px;
  font-weight: 500;
  color: var(--ink-gray-8);
  transition: color 0.12s ease;
}

.lab-list-link:hover {
  color: var(--ink-gray-9);
}

.lab-list-arrow {
  color: var(--ink-gray-5);
}

.closing-band {
  background: var(--surface-base);
}

.closing-inner {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  justify-content: space-between;
  gap: 20px;
}

.closing-title {
  margin: 0;
  font-size: 22px;
  font-weight: 650;
  letter-spacing: -0.02em;
  color: var(--ink-gray-9);
}

.closing-copy {
  margin: 6px 0 0;
  font-size: 14.5px;
  color: var(--ink-gray-6);
}

.closing-actions {
  display: flex;
  flex-wrap: wrap;
  gap: 10px;
}

@media (max-width: 960px) {
  .hero {
    padding: 44px 0 56px;
  }

  .hero-grid,
  .lab-grid {
    grid-template-columns: minmax(0, 1fr);
    gap: 36px;
  }
}

@media (max-width: 760px) {
  .container {
    padding: 0 16px;
  }

  .section-band {
    padding: 48px 0;
  }

  .pillars-grid {
    grid-template-columns: minmax(0, 1fr);
  }

  .pillar,
  .pillar:nth-child(even) {
    padding: 22px 0;
    border-left: 0;
  }
}
</style>
