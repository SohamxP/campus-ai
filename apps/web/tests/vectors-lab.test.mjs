import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";

const repoRoot = path.resolve(import.meta.dirname, "../../..");

test("vectors.json matches committed eval_m4 and eval_m4_semantic artifacts verbatim", () => {
  const snapshot = JSON.parse(
    fs.readFileSync(path.join(repoRoot, "apps/web/public/lab/vectors.json"), "utf8")
  );
  const semantic = JSON.parse(
    fs.readFileSync(path.join(repoRoot, "benchmarks/eval_m4_semantic/pgvector_semantic_report.json"), "utf8")
  );
  const synthetic = JSON.parse(
    fs.readFileSync(path.join(repoRoot, "benchmarks/eval_m4/pgvector_scaling_report.json"), "utf8")
  );

  assert.equal(snapshot.schema_version, 1);
  assert.deepStrictEqual(snapshot.semantic, semantic);
  assert.deepStrictEqual(snapshot.synthetic, synthetic);
  assert.equal(snapshot.semantic.projection_1m.status, "not_executed_safety_cap");
  assert.equal(snapshot.synthetic.projection_1m.status, "not_executed_safety_cap");
  assert.equal(snapshot.semantic.workloads[0].scale, 17135);
  assert.equal(snapshot.semantic.workloads[1].scale, 100000);
});
