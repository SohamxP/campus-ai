import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";

const repoRoot = path.resolve(import.meta.dirname, "../../..");

test("reliability.json matches committed eval_m8b, eval_m8b_pooled and eval_m8 artifacts verbatim", () => {
  const snapshot = JSON.parse(
    fs.readFileSync(path.join(repoRoot, "apps/web/public/lab/reliability.json"), "utf8")
  );
  const unpooled = JSON.parse(
    fs.readFileSync(path.join(repoRoot, "benchmarks/eval_m8b/retrieval_saturation_report.json"), "utf8")
  );
  const pooled = JSON.parse(
    fs.readFileSync(path.join(repoRoot, "benchmarks/eval_m8b_pooled/retrieval_saturation_report.json"), "utf8")
  );
  const health = JSON.parse(
    fs.readFileSync(path.join(repoRoot, "benchmarks/eval_m8/load_and_reliability_report.json"), "utf8")
  );

  assert.equal(snapshot.schema_version, 1);
  assert.deepStrictEqual(snapshot.retrieval_unpooled, unpooled);
  assert.deepStrictEqual(snapshot.retrieval_pooled, pooled);
  assert.deepStrictEqual(snapshot.health_baseline, health);
  assert.equal(snapshot.retrieval_unpooled.runtime_role_isolation.rolbypassrls, false);
  assert.equal(snapshot.retrieval_pooled.cancellation_and_db_fault.terminated_backends, 2);
});
