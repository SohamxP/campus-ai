import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";

const repoRoot = path.resolve(import.meta.dirname, "../../..");

test("architecture explorer references existing repository source files", () => {
  const explorer = fs.readFileSync(
    path.join(repoRoot, "apps/web/app/engineering-lab/architecture/ArchitectureExplorer.tsx"),
    "utf8"
  );
  const matches = [...explorer.matchAll(/"((?:apps|backend|ai-service)\/[^"]+)"/g)].map((m) => m[1]);
  assert.ok(matches.length >= 20, `Expected >=20 source file references, found ${matches.length}`);
  for (const rel of matches) {
    assert.ok(
      fs.existsSync(path.join(repoRoot, rel)),
      `Referenced source file does not exist: ${rel}`
    );
  }
});

test("architecture feature-flag defaults match ai-service/app/core_config.py", () => {
  const config = fs.readFileSync(
    path.join(repoRoot, "ai-service/app/core_config.py"),
    "utf8"
  );
  assert.match(config, /db_pool_enabled:\s*bool\s*=\s*True/);
  assert.match(config, /enable_reranker:\s*bool\s*=\s*True/);
  assert.match(config, /ingestion_mode:\s*str\s*=\s*"in_process"/);
  assert.match(config, /lifecycle_enabled:\s*bool\s*=\s*False/);
  assert.match(config, /enforce_db_rls:\s*bool\s*=\s*False/);
  assert.match(config, /max_in_flight_requests:\s*int\s*=\s*Field\(default=32/);
});
