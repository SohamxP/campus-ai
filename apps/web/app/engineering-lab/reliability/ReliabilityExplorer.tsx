"use client";
import { useState } from "react";
import raw from "@/public/lab/reliability.json";

type RunId = "unpooled" | "pooled";

interface PhaseData {
  name: string;
  target_rps: number;
  duration_s: number;
  actual_wall_s: number;
  total_requests: number;
  ok_200: number;
  slo_good_le_100ms: number;
  throughput_rps: number;
  goodput_200_rps: number;
  slo_goodput_rps: number;
  shed_429: number;
  rejection_rate: number;
  errors_5xx_or_timeout: number;
  error_rate: number;
  enqueued_ingestion_jobs: number;
  latency_ms: {
    count: number;
    mean: number;
    p50: number;
    p95: number;
    p99: number;
    max: number;
  };
}

const phaseShortLabels: Record<string, string> = {
  steady_10rps: "Steady 10",
  ramp_40rps: "Ramp 40",
  overload_100rps: "Overload 100",
  recovery_10rps: "Recovery 10",
};

const runMeta: Record<
  RunId,
  {
    label: string;
    shortLabel: string;
    configNote: string;
    data: typeof raw.retrieval_unpooled;
  }
> = {
  unpooled: {
    label: "eval_m8b — Unpooled, global max_in_flight=4 (no per-user cap)",
    shortLabel: "eval_m8b (unpooled)",
    configNote: "No connection pool, global max_in_flight=4, no per-user concurrency limit.",
    data: raw.retrieval_unpooled,
  },
  pooled: {
    label: "eval_m8b_pooled — Pool max_size=4 + max_in_flight=4 + per_user=1",
    shortLabel: "eval_m8b_pooled",
    configNote: "psycopg_pool ConnectionPool (max_size=4), global max_in_flight=4, ai_max_concurrent_per_user=1.",
    data: raw.retrieval_pooled,
  },
};

const selectStyle = "workspace-select max-w-full";
const heading = "text-xl font-semibold tracking-tight";

function ThroughputChart({
  phases,
  selectedName,
  onSelect,
}: {
  phases: PhaseData[];
  selectedName: string;
  onSelect: (name: string) => void;
}) {
  const W = 540;
  const H = 250;
  const PAD_L = 44;
  const PAD_R = 14;
  const PAD_T = 18;
  const PAD_B = 46;
  const plotW = W - PAD_L - PAD_R;
  const plotH = H - PAD_T - PAD_B;
  const maxY = 110;
  const yTicks = [0, 25, 50, 75, 100];
  const groupW = plotW / phases.length;
  const barW = Math.min(24, groupW * 0.22);

  const yPos = (val: number) => PAD_T + (1 - Math.min(val, maxY) / maxY) * plotH;

  return (
    <div className="rounded-md border border-[var(--border)] bg-[var(--panel)] p-3">
      <div className="mb-2 flex items-center justify-between text-xs font-semibold">
        <span>Offered vs completed goodput (RPS)</span>
        <span className="font-normal text-[var(--muted)]">Higher is better</span>
      </div>
      <svg
        viewBox={`0 0 ${W} ${H}`}
        className="h-auto w-full"
        role="img"
        aria-label="Offered throughput versus 200 OK goodput and SLO goodput per phase"
      >
        {yTicks.map((t) => (
          <g key={`ty-${t}`}>
            <line x1={PAD_L} x2={W - PAD_R} y1={yPos(t)} y2={yPos(t)} stroke="var(--border)" strokeWidth="1" />
            <text x={PAD_L - 7} y={yPos(t) + 3.5} textAnchor="end" fontSize="10" fill="var(--muted)">
              {t}
            </text>
          </g>
        ))}

        {phases.map((phase, idx) => {
          const cx = PAD_L + groupW * idx + groupW / 2;
          const isSelected = phase.name === selectedName;
          const bars = [
            { key: "offered", val: phase.throughput_rps, fill: "var(--muted)", opacity: 0.45 },
            { key: "goodput", val: phase.goodput_200_rps, fill: "var(--accent)", opacity: 1 },
            { key: "slo", val: phase.slo_goodput_rps, fill: "var(--success)", opacity: 1 },
          ];
          return (
            <g
              key={phase.name}
              role="button"
              tabIndex={0}
              aria-label={`${phase.name}: offered ${phase.throughput_rps} RPS, 200 OK ${phase.goodput_200_rps} RPS, SLO ${phase.slo_goodput_rps} RPS, ${phase.shed_429} shed 429s`}
              onClick={() => onSelect(phase.name)}
              onKeyDown={(e) => {
                if (e.key === "Enter" || e.key === " ") {
                  e.preventDefault();
                  onSelect(phase.name);
                }
              }}
              className="cursor-pointer focus:outline-none"
            >
              <rect
                x={PAD_L + groupW * idx + 4}
                y={PAD_T}
                width={groupW - 8}
                height={plotH}
                rx={4}
                fill={isSelected ? "var(--accent-soft)" : "transparent"}
                fillOpacity={0.55}
              />
              {bars.map((b, bi) => {
                const bx = cx - (bars.length * barW + 4) / 2 + bi * (barW + 2);
                const by = yPos(b.val);
                return (
                  <rect
                    key={b.key}
                    x={bx}
                    y={by}
                    width={barW}
                    height={Math.max(1, PAD_T + plotH - by)}
                    rx={2}
                    fill={b.fill}
                    fillOpacity={b.opacity}
                  />
                );
              })}
              <text
                x={cx}
                y={H - PAD_B + 16}
                textAnchor="middle"
                fontSize="10.5"
                fontWeight={isSelected ? 600 : 400}
                fill={isSelected ? "var(--foreground)" : "var(--muted)"}
              >
                {phaseShortLabels[phase.name] ?? phase.name}
              </text>
              <text
                x={cx}
                y={H - PAD_B + 31}
                textAnchor="middle"
                fontSize="9.5"
                fill={phase.shed_429 > 0 ? "var(--warning)" : "var(--muted)"}
              >
                {phase.shed_429 > 0 ? `${phase.shed_429} × 429` : "0 × 429"}
              </text>
            </g>
          );
        })}
      </svg>
      <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 border-t border-[var(--border)] pt-2 text-[11px] text-[var(--muted)]">
        <span className="inline-flex items-center gap-1.5"><span className="inline-block h-2.5 w-2.5 rounded-sm bg-[var(--muted)] opacity-50" />Offered</span>
        <span className="inline-flex items-center gap-1.5"><span className="inline-block h-2.5 w-2.5 rounded-sm bg-[var(--accent)]" />200 OK goodput</span>
        <span className="inline-flex items-center gap-1.5"><span className="inline-block h-2.5 w-2.5 rounded-sm bg-[var(--success)]" />SLO goodput (≤ 100 ms)</span>
      </div>
    </div>
  );
}

function LatencyChart({
  phases,
  selectedName,
  logScale,
  sloMs,
  onSelect,
}: {
  phases: PhaseData[];
  selectedName: string;
  logScale: boolean;
  sloMs: number;
  onSelect: (name: string) => void;
}) {
  const W = 540;
  const H = 250;
  const PAD_L = 48;
  const PAD_R = 14;
  const PAD_T = 18;
  const PAD_B = 46;
  const plotW = W - PAD_L - PAD_R;
  const plotH = H - PAD_T - PAD_B;
  const maxVal = Math.max(sloMs * 1.4, ...phases.map((p) => p.latency_ms.p99)) * 1.15;
  const minVal = logScale ? 25 : 0;

  const yPos = (val: number) => {
    if (logScale) {
      const lMin = Math.log10(minVal);
      const lMax = Math.log10(maxVal);
      return PAD_T + (1 - (Math.log10(Math.max(val, minVal)) - lMin) / (lMax - lMin)) * plotH;
    }
    return PAD_T + (1 - Math.min(val, maxVal) / maxVal) * plotH;
  };

  const yTicks = logScale
    ? [25, 50, 100, 250, 500, 1000].filter((v) => v <= maxVal * 1.05)
    : [0, 0.25, 0.5, 0.75, 1].map((t) => Math.round(maxVal * t));

  const groupW = plotW / phases.length;
  const barW = Math.min(20, groupW * 0.19);

  return (
    <div className="rounded-md border border-[var(--border)] bg-[var(--panel)] p-3">
      <div className="mb-2 flex items-center justify-between text-xs font-semibold">
        <span>Latency percentiles — 200 OK (ms){logScale ? " · log" : ""}</span>
        <span className="font-normal text-[var(--muted)]">SLO p95 ≤ {sloMs} ms</span>
      </div>
      <svg
        viewBox={`0 0 ${W} ${H}`}
        className="h-auto w-full"
        role="img"
        aria-label="p50, p95 and p99 latency percentiles per phase against 100 ms SLO"
      >
        {yTicks.map((t) => (
          <g key={`ly-${t}`}>
            <line x1={PAD_L} x2={W - PAD_R} y1={yPos(t)} y2={yPos(t)} stroke="var(--border)" strokeWidth="1" />
            <text x={PAD_L - 7} y={yPos(t) + 3.5} textAnchor="end" fontSize="10" fill="var(--muted)">
              {t}
            </text>
          </g>
        ))}

        <line
          x1={PAD_L}
          x2={W - PAD_R}
          y1={yPos(sloMs)}
          y2={yPos(sloMs)}
          stroke="var(--danger)"
          strokeDasharray="4 4"
          strokeWidth="1.3"
        />
        <text x={W - PAD_R - 2} y={yPos(sloMs) - 4} textAnchor="end" fontSize="9.5" fill="var(--danger)">
          SLO {sloMs} ms
        </text>

        {phases.map((phase, idx) => {
          const cx = PAD_L + groupW * idx + groupW / 2;
          const isSelected = phase.name === selectedName;
          const bars = [
            { key: "p50", val: phase.latency_ms.p50, fill: "var(--accent)", opacity: 0.75 },
            { key: "p95", val: phase.latency_ms.p95, fill: "var(--warning)", opacity: 1 },
            { key: "p99", val: phase.latency_ms.p99, fill: "var(--danger)", opacity: 0.85 },
          ];
          return (
            <g
              key={phase.name}
              role="button"
              tabIndex={0}
              aria-label={`${phase.name}: p50 ${phase.latency_ms.p50} ms, p95 ${phase.latency_ms.p95} ms, p99 ${phase.latency_ms.p99} ms`}
              onClick={() => onSelect(phase.name)}
              onKeyDown={(e) => {
                if (e.key === "Enter" || e.key === " ") {
                  e.preventDefault();
                  onSelect(phase.name);
                }
              }}
              className="cursor-pointer focus:outline-none"
            >
              <rect
                x={PAD_L + groupW * idx + 4}
                y={PAD_T}
                width={groupW - 8}
                height={plotH}
                rx={4}
                fill={isSelected ? "var(--accent-soft)" : "transparent"}
                fillOpacity={0.55}
              />
              {bars.map((b, bi) => {
                const bx = cx - (bars.length * barW + 4) / 2 + bi * (barW + 2);
                const by = yPos(b.val);
                return (
                  <rect
                    key={b.key}
                    x={bx}
                    y={by}
                    width={barW}
                    height={Math.max(1, PAD_T + plotH - by)}
                    rx={2}
                    fill={b.fill}
                    fillOpacity={b.opacity}
                  />
                );
              })}
              <text
                x={cx}
                y={H - PAD_B + 16}
                textAnchor="middle"
                fontSize="10.5"
                fontWeight={isSelected ? 600 : 400}
                fill={isSelected ? "var(--foreground)" : "var(--muted)"}
              >
                {phaseShortLabels[phase.name] ?? phase.name}
              </text>
              <text
                x={cx}
                y={H - PAD_B + 31}
                textAnchor="middle"
                fontSize="9.5"
                fill={phase.latency_ms.p95 > sloMs ? "var(--danger)" : "var(--success)"}
              >
                p95 {phase.latency_ms.p95.toFixed(1)} ms
              </text>
            </g>
          );
        })}
      </svg>
      <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 border-t border-[var(--border)] pt-2 text-[11px] text-[var(--muted)]">
        <span className="inline-flex items-center gap-1.5"><span className="inline-block h-2.5 w-2.5 rounded-sm bg-[var(--accent)] opacity-75" />p50</span>
        <span className="inline-flex items-center gap-1.5"><span className="inline-block h-2.5 w-2.5 rounded-sm bg-[var(--warning)]" />p95</span>
        <span className="inline-flex items-center gap-1.5"><span className="inline-block h-2.5 w-2.5 rounded-sm bg-[var(--danger)] opacity-85" />p99</span>
      </div>
    </div>
  );
}

export default function ReliabilityExplorer() {
  const [runId, setRunId] = useState<RunId>("unpooled");
  const [selectedPhaseName, setSelectedPhaseName] = useState<string>("overload_100rps");
  const [logLatency, setLogLatency] = useState(true);

  const active = runMeta[runId];
  const report = active.data;
  const phases = report.phases;
  const selectedPhase = phases.find((p) => p.name === selectedPhaseName) ?? phases[0];

  const unpooledOverload = raw.retrieval_unpooled.phases.find((p) => p.name === "overload_100rps")!;
  const pooledOverload = raw.retrieval_pooled.phases.find((p) => p.name === "overload_100rps")!;
  const unpooledRamp = raw.retrieval_unpooled.phases.find((p) => p.name === "ramp_40rps")!;
  const pooledRamp = raw.retrieval_pooled.phases.find((p) => p.name === "ramp_40rps")!;

  const cache = report.cross_process_cache_invalidation;
  const rls = report.runtime_role_isolation;
  const health = raw.health_baseline;
  const histEntries = Object.entries(report.server_metrics_snapshot.retrieval_latency_histogram_ms);

  return (
    <div className="space-y-10">
      <section aria-label="Methodological distinctions" className="rounded-md border border-[var(--border)] border-l-4 border-l-[var(--accent)] bg-[var(--subtle)] p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-semibold">Methodological distinctions</h2>
          <span className="rounded border border-[var(--border)] bg-[var(--panel)] px-2 py-0.5 text-[11px] font-medium text-[var(--muted)]">
            Recorded · Single-machine loopback
          </span>
        </div>
        <ul className="mt-2 grid gap-1.5 text-xs leading-5 text-[var(--muted)] sm:grid-cols-2">
          <li><strong className="text-[var(--foreground)]">Different admission policies:</strong> <code className="font-mono text-[11px]">eval_m8b</code> (no per-user cap) and <code className="font-mono text-[11px]">eval_m8b_pooled</code> (<code className="font-mono text-[11px]">per_user=1</code>) are distinct configurations — not a controlled before/after speedup.</li>
          <li><strong className="text-[var(--foreground)]">Retrieval vs health:</strong> <code className="font-mono text-[11px]">eval_m8b*</code> exercises authenticated hybrid retrieval; <code className="font-mono text-[11px]">eval_m8</code> targeted <code className="font-mono text-[11px]">/health/ready</code> and <code className="font-mono text-[11px]">/</code> only.</li>
          <li><strong className="text-[var(--foreground)]">Synthetic workers:</strong> Background OS workers ran a zero-ML processor alongside real MiniLM retrieval to stay within 16 GB passive-cooling budgets.</li>
          <li><strong className="text-[var(--foreground)]">End-to-end latency only:</strong> Pool acquisition wait time was not instrumented separately from end-to-end HTTP retrieval latency.</li>
        </ul>
      </section>

      <section className="space-y-4">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div>
            <h2 className={heading}>Authenticated hybrid-retrieval saturation</h2>
            <p className="mt-1 text-xs text-[var(--muted)]">{active.configNote} {report.corpus}.</p>
          </div>
          <span className="rounded border border-[var(--border)] px-2 py-0.5 text-[11px] font-medium">
            0 errors · 17/17 jobs succeeded
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-x-4 gap-y-2 rounded-md border border-[var(--border)] bg-[var(--panel)] p-3 text-xs">
          <label className="flex flex-wrap items-center gap-2">
            <span className="text-[var(--muted)]">Recorded run</span>
            <select
              className={selectStyle}
              value={runId}
              onChange={(e) => setRunId(e.target.value as RunId)}
            >
              <option value="unpooled">{runMeta.unpooled.label}</option>
              <option value="pooled">{runMeta.pooled.label}</option>
            </select>
          </label>
          <label className="flex items-center gap-1.5 cursor-pointer select-none">
            <input type="checkbox" checked={logLatency} onChange={(e) => setLogLatency(e.target.checked)} />
            Log latency axis
          </label>
        </div>

        <div className="grid gap-4 lg:grid-cols-2">
          <ThroughputChart phases={phases} selectedName={selectedPhase.name} onSelect={setSelectedPhaseName} />
          <LatencyChart
            phases={phases}
            selectedName={selectedPhase.name}
            logScale={logLatency}
            sloMs={report.slo_p95_ms}
            onSelect={setSelectedPhaseName}
          />
        </div>

        <div className="rounded-md border border-[var(--border)] bg-[var(--subtle)] p-4 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <label className="flex items-center gap-2 text-xs font-semibold">
              Phase inspector
              <select
                className={selectStyle}
                value={selectedPhase.name}
                onChange={(e) => setSelectedPhaseName(e.target.value)}
              >
                {phases.map((p) => (
                  <option key={p.name} value={p.name}>{p.name}</option>
                ))}
              </select>
            </label>
            <span className="text-[11px] text-[var(--muted)] tabular-nums">
              wall {selectedPhase.actual_wall_s} s · {selectedPhase.enqueued_ingestion_jobs} ingestion jobs enqueued
            </span>
          </div>
          <dl className="grid grid-cols-2 gap-2.5 text-xs tabular-nums sm:grid-cols-4 lg:grid-cols-6">
            <div className="rounded border border-[var(--border)] bg-[var(--panel)] p-2">
              <dt className="text-[var(--muted)]">Total / 200 OK</dt>
              <dd className="mt-0.5 font-semibold">{selectedPhase.total_requests} / {selectedPhase.ok_200}</dd>
            </div>
            <div className="rounded border border-[var(--border)] bg-[var(--panel)] p-2">
              <dt className="text-[var(--muted)]">SLO good (≤ 100 ms)</dt>
              <dd className="mt-0.5 font-semibold text-[var(--success)]">{selectedPhase.slo_good_le_100ms}</dd>
            </div>
            <div className="rounded border border-[var(--border)] bg-[var(--panel)] p-2">
              <dt className="text-[var(--muted)]">Shed 429</dt>
              <dd className={`mt-0.5 font-semibold ${selectedPhase.shed_429 > 0 ? "text-[var(--warning)]" : ""}`}>
                {selectedPhase.shed_429} ({(selectedPhase.rejection_rate * 100).toFixed(1)}%)
              </dd>
            </div>
            <div className="rounded border border-[var(--border)] bg-[var(--panel)] p-2">
              <dt className="text-[var(--muted)]">5xx / timeouts</dt>
              <dd className="mt-0.5 font-semibold">{selectedPhase.errors_5xx_or_timeout} ({(selectedPhase.error_rate * 100).toFixed(1)}%)</dd>
            </div>
            <div className="rounded border border-[var(--border)] bg-[var(--panel)] p-2">
              <dt className="text-[var(--muted)]">p50 / p95 (ms)</dt>
              <dd className="mt-0.5 font-semibold">{selectedPhase.latency_ms.p50.toFixed(1)} / {selectedPhase.latency_ms.p95.toFixed(1)}</dd>
            </div>
            <div className="rounded border border-[var(--border)] bg-[var(--panel)] p-2">
              <dt className="text-[var(--muted)]">p99 / max (ms)</dt>
              <dd className="mt-0.5 font-semibold">{selectedPhase.latency_ms.p99.toFixed(1)} / {selectedPhase.latency_ms.max.toFixed(1)}</dd>
            </div>
          </dl>
        </div>

        <div className="overflow-x-auto rounded-md border border-[var(--border)]" tabIndex={0} role="region" aria-label="Retrieval saturation phases">
          <table className="w-full whitespace-nowrap text-right text-xs tabular-nums">
            <thead className="bg-[var(--subtle)] text-[var(--muted)]">
              <tr>
                <th scope="col" className="px-3 py-2 text-left">Phase</th>
                <th scope="col" className="px-2 py-2">Offered RPS</th>
                <th scope="col" className="px-2 py-2">200 OK RPS</th>
                <th scope="col" className="px-2 py-2">SLO RPS</th>
                <th scope="col" className="px-2 py-2">429 shed</th>
                <th scope="col" className="px-2 py-2">5xx</th>
                <th scope="col" className="px-2 py-2">p50 ms</th>
                <th scope="col" className="px-2 py-2">p95 ms</th>
                <th scope="col" className="px-3 py-2">p99 ms</th>
              </tr>
            </thead>
            <tbody>
              {phases.map((p) => (
                <tr
                  key={p.name}
                  className={`border-t border-[var(--border)] ${p.name === selectedPhase.name ? "bg-[var(--accent-soft)]" : "hover:bg-[var(--subtle)]"}`}
                >
                  <th scope="row" className="px-3 py-2 text-left font-medium">
                    <button type="button" className="hover:underline" onClick={() => setSelectedPhaseName(p.name)}>
                      {p.name}
                    </button>
                  </th>
                  <td className="px-2 py-2">{p.throughput_rps.toFixed(2)}</td>
                  <td className="px-2 py-2">{p.goodput_200_rps.toFixed(2)}</td>
                  <td className="px-2 py-2">{p.slo_goodput_rps.toFixed(2)}</td>
                  <td className={`px-2 py-2 ${p.shed_429 > 0 ? "text-[var(--warning)] font-medium" : ""}`}>{p.shed_429}</td>
                  <td className="px-2 py-2">{p.errors_5xx_or_timeout}</td>
                  <td className="px-2 py-2">{p.latency_ms.p50.toFixed(1)}</td>
                  <td className={`px-2 py-2 ${p.latency_ms.p95 > report.slo_p95_ms ? "text-[var(--danger)] font-medium" : ""}`}>
                    {p.latency_ms.p95.toFixed(1)}
                  </td>
                  <td className="px-3 py-2">{p.latency_ms.p99.toFixed(1)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>

        <details className="rounded-md border border-[var(--border)] bg-[var(--panel)] p-3 text-xs">
          <summary className="cursor-pointer font-medium">Server /metrics snapshot ({active.shortLabel})</summary>
          <p className="mt-2 text-[var(--muted)] tabular-nums">
            requests_total={report.server_metrics_snapshot.requests_total} · 2xx={report.server_metrics_snapshot.requests_by_status["2xx"]} · 4xx={report.server_metrics_snapshot.requests_by_status["4xx"]} · shed_429_total={report.server_metrics_snapshot.shed_429_total} · max_in_flight={report.server_metrics_snapshot.max_in_flight} · in_flight={report.server_metrics_snapshot.in_flight}
          </p>
          <p className="mt-1 font-mono text-[11px] text-[var(--muted)]">
            Cumulative histogram (ms ≤ bucket, includes 429 rejections):{" "}
            {histEntries.map(([bucket, count]) => `${bucket}:${count}`).join(" · ")}
          </p>
        </details>
      </section>

      <section className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className={heading}>Admission configurations compared (non-controlled)</h2>
          <span className="rounded border border-[var(--border-strong)] bg-[var(--subtle)] px-2 py-0.5 text-[11px] font-medium text-[var(--warning)]">
            Different policies · Not a before/after speedup
          </span>
        </div>
        <p className="text-xs leading-5 text-[var(--muted)]">
          Both runs preserved zero 5xx errors and recovered cleanly at 10 RPS after <code className="font-mono text-[11px]">SIGKILL worker-0</code>, but they enforced different admission limits. Compare them to understand the trade-off between overload goodput and tail latency, not as a controlled pooling benchmark.
        </p>
        <div className="overflow-x-auto rounded-md border border-[var(--border)]" tabIndex={0} role="region" aria-label="Admission configuration contrast">
          <table className="w-full whitespace-nowrap text-right text-xs tabular-nums">
            <thead className="bg-[var(--subtle)] text-[var(--muted)]">
              <tr>
                <th scope="col" className="px-3 py-2 text-left">Run / admission policy</th>
                <th scope="col" className="px-2 py-2">Ramp 40 goodput</th>
                <th scope="col" className="px-2 py-2">Ramp 40 429s</th>
                <th scope="col" className="px-2 py-2">Overload 100 goodput</th>
                <th scope="col" className="px-2 py-2">Overload 429s</th>
                <th scope="col" className="px-2 py-2">Overload p95</th>
                <th scope="col" className="px-3 py-2">Overload p99</th>
              </tr>
            </thead>
            <tbody>
              <tr className="border-t border-[var(--border)]">
                <th scope="row" className="px-3 py-2 text-left font-medium">eval_m8b (unpooled, no per-user cap)</th>
                <td className="px-2 py-2">{unpooledRamp.goodput_200_rps.toFixed(2)} RPS</td>
                <td className="px-2 py-2">{unpooledRamp.shed_429}</td>
                <td className="px-2 py-2">{unpooledOverload.goodput_200_rps.toFixed(2)} RPS</td>
                <td className="px-2 py-2">{unpooledOverload.shed_429}</td>
                <td className="px-2 py-2 text-[var(--danger)] font-medium">{unpooledOverload.latency_ms.p95.toFixed(1)} ms</td>
                <td className="px-3 py-2 text-[var(--danger)] font-medium">{unpooledOverload.latency_ms.p99.toFixed(1)} ms</td>
              </tr>
              <tr className="border-t border-[var(--border)]">
                <th scope="row" className="px-3 py-2 text-left font-medium">eval_m8b_pooled (pool=4, per_user=1)</th>
                <td className="px-2 py-2">{pooledRamp.goodput_200_rps.toFixed(2)} RPS</td>
                <td className="px-2 py-2">{pooledRamp.shed_429}</td>
                <td className="px-2 py-2">{pooledOverload.goodput_200_rps.toFixed(2)} RPS</td>
                <td className="px-2 py-2">{pooledOverload.shed_429}</td>
                <td className="px-2 py-2 text-[var(--success)] font-medium">{pooledOverload.latency_ms.p95.toFixed(1)} ms</td>
                <td className="px-3 py-2 text-[var(--success)] font-medium">{pooledOverload.latency_ms.p99.toFixed(1)} ms</td>
              </tr>
            </tbody>
          </table>
        </div>
      </section>

      <section className="space-y-4">
        <h2 className={heading}>Pooling, cache invalidation, fault recovery and tenant isolation</h2>
        <div className="grid gap-4 md:grid-cols-2">
          <div className="space-y-2 rounded-md border border-[var(--border)] bg-[var(--panel)] p-4 text-xs">
            <h3 className="text-sm font-semibold">Bounded PostgreSQL connection pool</h3>
            <p className="leading-5 text-[var(--muted)]">
              <code className="font-mono text-[11px]">ai-service/app/db/database.py</code> wraps <code className="font-mono text-[11px]">psycopg_pool.ConnectionPool</code> with <code className="font-mono text-[11px]">min_size=0</code>, <code className="font-mono text-[11px]">max_size=db_pool_max_size</code> (4 in pooled run), <code className="font-mono text-[11px]">max_waiting=16</code>, <code className="font-mono text-[11px]">timeout=10 s</code>, <code className="font-mono text-[11px]">prepare_threshold=None</code>, and <code className="font-mono text-[11px]">check_connection</code>.
            </p>
            <p className="text-[var(--muted)]">
              Pool checkout resets <code className="font-mono text-[11px]">app.current_user_id</code> transaction-locally and clears the session GUC on return. Separate connection-acquisition latency was not recorded.
            </p>
          </div>

          <div className="space-y-2 rounded-md border border-[var(--border)] bg-[var(--panel)] p-4 text-xs">
            <div className="flex items-center justify-between gap-2">
              <h3 className="text-sm font-semibold">Cross-process cache invalidation</h3>
              <span className="rounded bg-[var(--success-bg)] px-2 py-0.5 text-[10px] font-medium text-[var(--success)]">Verified</span>
            </div>
            <dl className="grid grid-cols-2 gap-2 tabular-nums">
              <div className="rounded border border-[var(--border)] bg-[var(--subtle)] p-2">
                <dt className="text-[var(--muted)]">Epoch transition</dt>
                <dd className="font-mono font-semibold">{cache.initial_epoch} → {cache.bumped_epoch_by_other_process}</dd>
              </div>
              <div className="rounded border border-[var(--border)] bg-[var(--subtle)] p-2">
                <dt className="text-[var(--muted)]">Stale entries purged</dt>
                <dd className="font-mono font-semibold">{cache.stale_entries_purged}</dd>
              </div>
              <div className="rounded border border-[var(--border)] bg-[var(--subtle)] p-2">
                <dt className="text-[var(--muted)]">Hit before bump</dt>
                <dd className="font-mono">{String(cache.cache_hit_before_bump)}</dd>
              </div>
              <div className="rounded border border-[var(--border)] bg-[var(--subtle)] p-2">
                <dt className="text-[var(--muted)]">Hit after bump</dt>
                <dd className="font-mono font-semibold text-[var(--success)]">{String(cache.cache_hit_after_bump)}</dd>
              </div>
            </dl>
            <p className="text-[var(--muted)]">Backed by RLS-protected <code className="font-mono text-[11px]">course_cache_epochs</code> (<code className="font-mono text-[11px]">006_cache_epochs.sql</code>).</p>
          </div>

          <div className="space-y-2 rounded-md border border-[var(--border)] bg-[var(--panel)] p-4 text-xs">
            <h3 className="text-sm font-semibold">DB connection failure &amp; cancellation recovery</h3>
            <div className="space-y-2 tabular-nums">
              {[
                { name: "eval_m8b (unpooled)", fault: raw.retrieval_unpooled.cancellation_and_db_fault },
                { name: "eval_m8b_pooled", fault: raw.retrieval_pooled.cancellation_and_db_fault },
              ].map(({ name, fault }) => (
                <div key={name} className="rounded border border-[var(--border)] bg-[var(--subtle)] p-2.5">
                  <div className="flex justify-between font-medium">
                    <span>{name}</span>
                    <span className="text-[var(--success)]">HTTP {fault.post_db_fault_status}</span>
                  </div>
                  <p className="mt-1 text-[var(--muted)]">
                    terminated_backends={fault.terminated_backends} · recovery={fault.post_db_fault_recovery_ms} ms · in_flight_after_cancel={fault.in_flight_after_cancellations} · leaks={String(fault.cancelled_leaks_detected)}
                  </p>
                </div>
              ))}
            </div>
            <p className="text-[var(--muted)]">
              In <code className="font-mono text-[11px]">eval_m8b</code>, idle connections had already closed (<code className="font-mono text-[11px]">terminated_backends=0</code>). The pooled run actively terminated 2 live backends and recovered cleanly.
            </p>
          </div>

          <div className="space-y-2 rounded-md border border-[var(--border)] bg-[var(--panel)] p-4 text-xs">
            <div className="flex items-center justify-between gap-2">
              <h3 className="text-sm font-semibold">Tenant isolation &amp; PostgreSQL RLS</h3>
              <span className="rounded bg-[var(--success-bg)] px-2 py-0.5 text-[10px] font-medium text-[var(--success)]">HTTP {rls.cross_tenant_http_status}</span>
            </div>
            <dl className="grid grid-cols-2 gap-2">
              <div className="rounded border border-[var(--border)] bg-[var(--subtle)] p-2">
                <dt className="text-[var(--muted)]">Runtime role</dt>
                <dd className="font-mono font-semibold">{rls.runtime_role}</dd>
              </div>
              <div className="rounded border border-[var(--border)] bg-[var(--subtle)] p-2">
                <dt className="text-[var(--muted)]">super / bypassrls</dt>
                <dd className="font-mono">{String(rls.rolsuper)} / {String(rls.rolbypassrls)}</dd>
              </div>
              <div className="rounded border border-[var(--border)] bg-[var(--subtle)] p-2">
                <dt className="text-[var(--muted)]">Tenant A only</dt>
                <dd className="font-mono text-[var(--success)]">{String(rls.tenant_a_only_results)}</dd>
              </div>
              <div className="rounded border border-[var(--border)] bg-[var(--subtle)] p-2">
                <dt className="text-[var(--muted)]">Tenant B only</dt>
                <dd className="font-mono text-[var(--success)]">{String(rls.tenant_b_only_results)}</dd>
              </div>
            </dl>
            <p className="text-[var(--muted)]">
              <code className="font-mono text-[11px]">FORCE ROW LEVEL SECURITY</code> enforced across <code className="font-mono text-[11px]">courses</code>, <code className="font-mono text-[11px]">documents</code>, <code className="font-mono text-[11px]">document_versions</code>, <code className="font-mono text-[11px]">document_chunks</code>, <code className="font-mono text-[11px]">ingestion_jobs</code> and <code className="font-mono text-[11px]">course_cache_epochs</code>.
            </p>
          </div>
        </div>
      </section>

      <section className="space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className={heading}>Separate baseline: /health/ready and / (eval_m8)</h2>
          <span className="rounded border border-[var(--border)] px-2 py-0.5 text-[11px] font-medium text-[var(--muted)]">
            Health endpoint · NOT retrieval
          </span>
        </div>
        <div className="overflow-x-auto rounded-md border border-[var(--border)]" tabIndex={0} role="region" aria-label="Health endpoint load baseline">
          <table className="w-full whitespace-nowrap text-right text-xs tabular-nums">
            <thead className="bg-[var(--subtle)] text-[var(--muted)]">
              <tr>
                <th scope="col" className="px-3 py-2 text-left">Phase</th>
                <th scope="col" className="px-2 py-2">Target RPS</th>
                <th scope="col" className="px-2 py-2">Goodput (2xx)</th>
                <th scope="col" className="px-2 py-2">429 shed</th>
                <th scope="col" className="px-2 py-2">5xx</th>
                <th scope="col" className="px-2 py-2">p50 (ms)</th>
                <th scope="col" className="px-3 py-2">p95 (ms)</th>
              </tr>
            </thead>
            <tbody>
              {health.phases.map((p) => (
                <tr key={p.name} className="border-t border-[var(--border)]">
                  <th scope="row" className="px-3 py-2 text-left font-medium">{p.name}</th>
                  <td className="px-2 py-2">{p.target_rps}</td>
                  <td className="px-2 py-2">{p.goodput_rps.toFixed(2)} RPS</td>
                  <td className="px-2 py-2">{p.shed_429}</td>
                  <td className="px-2 py-2">{p.errors_5xx_or_timeout}</td>
                  <td className="px-2 py-2">{p.latency_ms.p50.toFixed(2)}</td>
                  <td className="px-3 py-2">{p.latency_ms.p95.toFixed(2)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="text-xs text-[var(--muted)]">
          Fault injection: {health.fault_injection.event} → <code className="font-mono text-[11px]">{health.fault_injection.fault_job_status}</code> in {health.fault_injection.recovery_window_ms} ms ({health.fault_injection.final_job_counts.succeeded} succeeded). {health.limitations[1]}
        </p>
      </section>
    </div>
  );
}
