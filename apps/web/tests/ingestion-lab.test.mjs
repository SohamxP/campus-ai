import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";

const repoRoot = path.resolve(import.meta.dirname, "../../..");

test("ingestion.json matches committed eval_m5 durable_queue_report.json verbatim", () => {
  const snapshot = JSON.parse(
    fs.readFileSync(path.join(repoRoot, "apps/web/public/lab/ingestion.json"), "utf8")
  );
  const report = JSON.parse(
    fs.readFileSync(path.join(repoRoot, "benchmarks/eval_m5/durable_queue_report.json"), "utf8")
  );

  assert.equal(snapshot.schema_version, 1);
  assert.deepStrictEqual(snapshot, report);
  assert.equal(snapshot.runs.length, 2);
  assert.equal(snapshot.sigkill_recovery.status, "succeeded");
  assert.equal(snapshot.sigkill_recovery.attempts, 2);
});
