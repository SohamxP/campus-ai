import { test } from 'node:test'
import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'
import { stripTypeScriptTypes } from 'node:module'

const root = path.resolve(import.meta.dirname, '../../..')
const read = file => fs.readFileSync(path.join(root, file), 'utf8')
const json = file => JSON.parse(read(file))
const snapshot = name => json('apps/web-vue/public/lab/' + name + '.json')
const report = file => json('benchmarks/' + file + '.json')

test('all public snapshots are byte-identical to the original exports', () => {
  for (const name of ['retrieval','ingestion','vectors','reliability']) {
    const file = 'public/lab/' + name + '.json'
    assert.equal(read('apps/web-vue/' + file), read('apps/web/' + file))
  }
})

test('retrieval preserves held-out results, judgments and the authored replay passages', () => {
  const data = snapshot('retrieval')
  const original = report('eval_m3/retrieval_optimization_report')
  assert.deepEqual(data.leaderboard, original.scifact_test_leaderboard)
  assert.deepEqual(data.cases, original.scifact_test_examples)
  const dataset = 'benchmarks/datasets/campus_synthetic/'
  const lines = file => read(dataset + file + '.jsonl').trim().split('\n').map(line => JSON.parse(line))
  const queries = lines('queries_test')
  const labels = json(dataset + 'qrels_test.json')
  assert.deepEqual(data.passages, Object.fromEntries(lines('corpus').map(({doc_id,title,text}) => [doc_id,{title,text}])))
  assert.equal(data.examples.length, 4)
  for (const {query,relevance,ranks} of data.examples) {
    assert.deepEqual(query, queries.find(q => q.query_id === query.query_id))
    assert.deepEqual(relevance, labels[query.query_id])
    for (const method of ['bm25','dense','rrf','weighted','rerank']) {
      for (const id of ranks[method]) assert.ok(data.passages[id])
    }
  }
})

test('semantic and synthetic pgvector results preserve both safety caps', () => {
  const data = snapshot('vectors')
  assert.equal(data.schema_version, 1)
  assert.deepEqual(data.semantic, report('eval_m4_semantic/pgvector_semantic_report'))
  assert.deepEqual(data.synthetic, report('eval_m4/pgvector_scaling_report'))
  for (const suite of [data.semantic, data.synthetic]) assert.equal(suite.projection_1m.status,'not_executed_safety_cap')
  assert.deepEqual(data.semantic.workloads.map(w => w.scale), [17135,100000])
})

test('queue report includes both runs and two-attempt SIGKILL recovery', () => {
  const data = snapshot('ingestion')
  assert.equal(data.schema_version, 1)
  assert.deepEqual(data, report('eval_m5/durable_queue_report'))
  assert.equal(data.runs.length, 2)
  assert.equal(data.sigkill_recovery.status, 'succeeded')
  assert.equal(data.sigkill_recovery.attempts, 2)
})

test('saturation, database faults, tenant isolation and health runs match their own reports', () => {
  const data = snapshot('reliability')
  assert.equal(data.schema_version, 1)
  assert.deepEqual(data.retrieval_unpooled, report('eval_m8b/retrieval_saturation_report'))
  assert.deepEqual(data.retrieval_pooled, report('eval_m8b_pooled/retrieval_saturation_report'))
  assert.deepEqual(data.health_baseline, report('eval_m8/load_and_reliability_report'))
  assert.equal(data.retrieval_unpooled.runtime_role_isolation.rolbypassrls, false)
  assert.equal(data.retrieval_pooled.cancellation_and_db_fault.terminated_backends, 2)
})

// Load the framework-independent lab modules with the same Node runtime as the other tests.
async function labModule(name) {
  const code = stripTypeScriptTypes(read('apps/web-vue/src/lab/' + name + '.ts'))
  return import('data:text/javascript;base64,' + Buffer.from(code).toString('base64'))
}

test('frontiers include exactly the non-dominated points for each workload and percentile', async () => {
  const { workloads, frontier } = await labModule('vectors')
  for (const { configs } of workloads(snapshot('vectors'))) {
    for (const metric of ['p50','p95']) {
      const result = frontier(configs, metric)
      for (const c of configs) {
        const dominated = configs.some(d => d.latency_ms[metric] <= c.latency_ms[metric] && d.recall10_vs_exact >= c.recall10_vs_exact &&
          (d.latency_ms[metric] < c.latency_ms[metric] || d.recall10_vs_exact > c.recall10_vs_exact))
        assert.equal(result.includes(c), !dominated)
      }
    }
  }
})

test('all architecture components, flow targets and evidence files exist', async () => {
  const { components, flows, componentMap } = await labModule('architecture')
  const { evidence } = await labModule('evidence')
  assert.equal(components.length, 10)
  assert.equal(flows.length, 4)
  const files = components.flatMap(c => c.files)
  assert.ok(files.length >= 20)
  for (const rel of [...files, ...Object.values(evidence).flat().map(([,file]) => file)]) {
    assert.ok(fs.statSync(path.join(root, rel)).isFile(), rel)
  }
  for (const f of flows) for (const step of f.steps) assert.ok(componentMap.has(step.component))
})

test('displayed feature defaults match core_config.py', async () => {
  const { featureFlags } = await labModule('architecture')
  const config = read('ai-service/app/core_config.py')
  for (const { flag, defaultVal } of featureFlags) {
    const keys = flag === 'AI_MAX_CONCURRENT / PER_USER' ? ['ai_max_concurrent','ai_max_concurrent_per_user'] : [flag.toLowerCase()]
    const actual = keys.map(key => config.split('\n').find(line => line.trimStart().startsWith(key + ':'))
      ?.match(/=\s*(?:Field\(default=)?"?(\w+)/)?.[1].toLowerCase())
    assert.equal(actual.join(' / '), defaultVal, flag)
  }
})
