<script setup lang="ts">
import { ref, computed } from 'vue'
import { Badge, Select } from 'frappe-ui'
import type { Reports } from './reports'
import DataTable from './DataTable.vue'

const { data } = defineProps<{ data: Reports['retrieval'] }>()
const methods = {
  bm25: "BM25 lexical", dense: "Dense MiniLM", rrf: "Equal-weight RRF",
  weighted: "Weighted RRF", rerank: "Cross-encoder",
};
type Method = keyof typeof methods;
const descriptions: Record<Method,string> = {
  bm25: "Scores shared terms, accounting for term rarity and passage length.",
  dense: "Ranks normalized passage embeddings by similarity to the query embedding.",
  rrf: "Combines lexical and dense rank positions with equal weights and a rank constant of 60.",
  weighted: "Combines tuned BM25 and dense ranks with weights of 0.7 and 0.3 and a rank constant of 10.",
  rerank: "Scores the query and each of the first ten equal-weight RRF passages together.",
};
const benchmarkNames: Record<string,string> = {
  bm25_default:"BM25", "bm25_tuned(1.2,0.75)":"Tuned BM25", dense_minilm:"Dense MiniLM",
  hybrid_rrf_default:"Equal-weight RRF", hybrid_rrf_tuned:"Weighted RRF",
  hybrid_rerank_c20:"Equal RRF + rerank 20",hybrid_rerank_tun_c10:"Weighted RRF + rerank 10",
};
const passages:Record<string,{title:string;text:string}> = data.passages;
const cases = Array.from(new Map(Object.values(data.cases).flat().map(c=>[c.query_id,c])).values());

const query = ref(data.examples[0].query.query_id)
const example = computed(() => data.examples.find(e => e.query.query_id === query.value)!)
const sides = ref<Method[]>(['bm25', 'dense'])
const options = Object.entries(methods).map(([value, label]) => ({ value, label }))
const order = ref('quality')
const rows = computed(() => [...data.leaderboard].sort((a,b) => order.value === 'quality'
  ? b.ndcg_at_k[10] - a.ndcg_at_k[10] : a.latency_ms.p95 - b.latency_ms.p95)
  .map(r => [benchmarkNames[r.name], r.ndcg_at_k[10].toFixed(4), r.latency_ms.p95.toFixed(2),
    r.hit_at_k[10].toFixed(4), r.recall_at_k[10].toFixed(4), r.mrr.toFixed(4)]))
const claim = ref(data.cases.rerank_regressed[0].query_id)
const selected = computed(() => cases.find(c => c.query_id === claim.value)!)
</script>

<template>
  <section class="panel">
    <div class="row"><h2>Passage comparison</h2><Badge label="Recorded replay · Synthetic" /></div>
    <p>Four queries search 36 course passages. Exact terms share vocabulary with a passage. Paraphrases test different wording. Expand a result to read it and compare the author’s relevance labels.</p>
    <div class="fields">
      <Select v-model="query" label="Sample query" :options="data.examples.map(({query: q}) => ({
        value: q.query_id, label: q.query_id + ' · ' + q.category.replaceAll('_',' ')
      }))" />
    </div>
    <blockquote aria-live="polite">{{ example.query.question }}</blockquote>
    <div class="split">
      <div v-for="(method,i) in sides" :key="i" class="box">
        <Select v-model="sides[i]" :label="i ? 'Second method' : 'First method'" :options="options" />
        <p>{{ descriptions[method] }}</p>
        <div :key="query + method">
          <details v-for="(id,rank) in example.ranks[method].slice(0,5)" :key="id">
            <summary>{{ rank+1 }}. {{ passages[id].title }}
              <Badge v-if="id in example.relevance" theme="green" label="Relevant" />
            </summary>
            <p>{{ passages[id].text }}</p>
          </details>
        </div>
      </div>
    </div>
    <details>
      <summary>All labeled relevant passages ({{ Object.keys(example.relevance).length }})</summary>
      <div v-for="id in Object.keys(example.relevance)" :key="id">
        <strong>{{ passages[id].title }}</strong><p>{{ passages[id].text }}</p>
      </div>
    </details>
  </section>
  <section class="panel">
    <h2>Quality and latency</h2>
    <p>The SciFact sweep used 200 development queries for tuning and 300 held-out queries for evaluation. In-memory timings on the M4 CPU include mean query encoding time for dense methods.</p>
    <div class="fields">
      <Select v-model="order" label="Order methods by" :options="[
        { value: 'quality', label: 'Highest nDCG@10' }, { value: 'latency', label: 'Lowest p95 latency' }
      ]" />
    </div>
    <DataTable label="Held-out results" :columns="['Method','nDCG@10','p95 (ms)','Hit@10','Recall@10','MRR@10']" :rows="rows" />
    <p>Weighted RRF achieved the highest nDCG@10. Dense retrieval was faster. Both cross-encoder runs increased p95 latency and lowered mean nDCG@10 relative to their respective fusion inputs.</p>
    <details>
      <summary>How to read the metrics</summary>
      <p>Hit@10 records whether any relevant document appeared in the first ten. Recall@10 measures the fraction of relevant documents found there. MRR@10 uses the reciprocal rank of the first relevant result, with zero for misses. nDCG@10 discounts graded relevance by position and normalizes against the ideal ranking. We average quality over queries. The 95th percentile of latency is p95.</p>
    </details>
  </section>
  <section class="panel">
    <h2>Where rankings changed</h2>
    <p>Recorded SciFact wins and regressions include scores and judged IDs only. Passage order is unavailable.</p>
    <div class="fields">
      <Select v-model="claim" label="SciFact claim" :options="cases.map(c => ({ value: c.query_id, label: 'Claim ' + c.query_id }))" />
    </div>
    <blockquote aria-live="polite">{{ selected.question }}</blockquote>
    <h3>nDCG@10 by method</h3>
    <dl class="stats">
      <div v-for="(score,name) in { BM25: selected.bm25_ndcg10, Dense: selected.dense_ndcg10, 'Weighted RRF': selected.hybrid_ndcg10, 'Rerank 10': selected.rerank_ndcg10 }" :key="name">
        <dt>{{ name }}</dt><dd>{{ score.toFixed(4) }}</dd>
      </div>
    </dl>
    <p>Judged relevant document IDs · {{ selected.relevant_doc_ids.join(', ') }}</p>
  </section>
</template>
