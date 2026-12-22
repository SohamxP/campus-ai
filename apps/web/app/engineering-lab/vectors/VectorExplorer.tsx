"use client";
import { useMemo, useState } from "react";
import raw from "@/public/lab/vectors.json";

type Family = "exact" | "ivfflat" | "hnsw";
type LatencyMetric = "p95" | "p50";
type WorkloadId = "scifact_17k" | "scifact_100k" | "synthetic_100k" | "synthetic_10k";
type SortKey = "recall" | "latency" | "build" | "storage";

interface LatencyStats {
  count: number;
  mean: number;
  p50: number;
  p95: number;
  p99: number;
  max: number;
}

interface ScanInfo {
  node_type: string;
  index_name: string | null;
  actual_rows: number;
  rows_removed_by_filter?: number | null;
  shared_hit_blocks: number;
  shared_read_blocks: number;
}

interface ExplainInfo {
  execution_time_ms: number;
  planning_time_ms: number;
  scans: ScanInfo[];
}

interface WriteStats {
  op_row_count: number;
  insert_total_ms: number;
  insert_ms_per_row: number;
  update_total_ms: number;
  update_ms_per_row: number;
  delete_total_ms: number;
}

interface SizeStats {
  heap_mb: number;
  index_mb: number;
  total_mb: number;
}

interface FilterStats {
  recall10: number;
  avg_returned: number;
  latency_ms: LatencyStats;
}

interface UnifiedConfig {
  family: Family;
  label: string;
  lists?: number;
  probes?: number;
  m?: number;
  ef_construction?: number;
  ef_search?: number;
  build_seconds: number;
  sizes_mb: SizeStats;
  recall10: number;
  latency_ms: LatencyStats;
  qps_1client: number;
  explain: ExplainInfo | null;
  explain_cold_filter: ExplainInfo | null;
  hot_course0_70pct: FilterStats | null;
  cold_course9_0_5pct: FilterStats | null;
  writes: WriteStats | null;
}

interface UnifiedWorkload {
  id: WorkloadId;
  name: string;
  shortLabel: string;
  badge: string;
  description: string;
  scale: number;
  queryCount: number;
  loadSeconds: number;
  configs: UnifiedConfig[];
}

const familyLabels: Record<Family, string> = {
  exact: "Exact scan",
  ivfflat: "IVFFlat",
  hnsw: "HNSW",
};

const familyColor: Record<Family, string> = {
  exact: "var(--foreground)",
  ivfflat: "var(--warning)",
  hnsw: "var(--accent)",
};

const workloads: UnifiedWorkload[] = [
  ...raw.semantic.workloads.map((w): UnifiedWorkload => ({
    id: w.name === "scifact_c600_real_17k" ? "scifact_17k" : "scifact_100k",
    name: w.name === "scifact_c600_real_17k"
      ? "SciFact real semantic (17,135 chunks)"
      : "SciFact jittered manifold copies (100K)",
    shortLabel: w.name === "scifact_c600_real_17k" ? "SciFact 17K" : "Jittered 100K",
    badge: w.name === "scifact_c600_real_17k" ? "Real semantic" : "Jittered copies",
    description: w.description,
    scale: w.scale,
    queryCount: w.query_count,
    loadSeconds: w.load_seconds,
    configs: w.configs.map((c): UnifiedConfig => {
      const cfg = c as Record<string, unknown>;
      return {
        family: c.family as Family,
        label: c.label,
        lists: typeof cfg.lists === "number" ? cfg.lists : undefined,
        probes: typeof cfg.probes === "number" ? cfg.probes : undefined,
        m: typeof cfg.m === "number" ? cfg.m : undefined,
        ef_construction: typeof cfg.ef_construction === "number" ? cfg.ef_construction : undefined,
        ef_search: typeof cfg.ef_search === "number" ? cfg.ef_search : undefined,
        build_seconds: c.build_seconds,
        sizes_mb: c.sizes_mb,
        recall10: c.recall10_vs_exact,
        latency_ms: c.latency_ms,
        qps_1client: c.qps_1client,
        explain: (c.explain as ExplainInfo | null) ?? null,
        explain_cold_filter: null,
        hot_course0_70pct: null,
        cold_course9_0_5pct: null,
        writes: null,
      };
    }),
  })),
  ...raw.synthetic.scales
    .slice()
    .sort((a, b) => b.scale - a.scale)
    .map((s): UnifiedWorkload => ({
      id: s.scale === 100000 ? "synthetic_100k" : "synthetic_10k",
      name: s.scale === 100000
        ? "Synthetic stress — uniform-on-S³⁸³ (100K)"
        : "Synthetic stress — uniform-on-S³⁸³ (10K)",
      shortLabel: s.scale === 100000 ? "Stress 100K" : "Stress 10K",
      badge: "Synthetic stress",
      description: "Isotropic 384d noise dominated unit cluster centers, yielding worst-case near-uniform vectors on S³⁸³.",
      scale: s.scale,
      queryCount: 100,
      loadSeconds: s.load_seconds,
      configs: s.configs.map((c): UnifiedConfig => {
        const cfg = c as Record<string, unknown>;
        return {
          family: c.family as Family,
          label: c.label,
          lists: typeof cfg.lists === "number" ? cfg.lists : undefined,
          probes: typeof cfg.probes === "number" ? cfg.probes : undefined,
          m: typeof cfg.m === "number" ? cfg.m : undefined,
          ef_construction: typeof cfg.ef_construction === "number" ? cfg.ef_construction : undefined,
          ef_search: typeof cfg.ef_search === "number" ? cfg.ef_search : undefined,
          build_seconds: c.build_seconds,
          sizes_mb: c.sizes_mb,
          recall10: c.recall10_vs_exact,
          latency_ms: c.unfiltered_latency_ms,
          qps_1client: c.qps_1client,
          explain: (c.explain_unfiltered as ExplainInfo | null) ?? null,
          explain_cold_filter: (c.explain_cold_filter as ExplainInfo | null) ?? null,
          hot_course0_70pct: c.hot_course0_70pct,
          cold_course9_0_5pct: c.cold_course9_0_5pct,
          writes: (cfg.writes as WriteStats | undefined) ?? null,
        };
      }),
    })),
];

const workloadMap = new Map<WorkloadId, UnifiedWorkload>(workloads.map((w) => [w.id, w]));

function computePareto(configs: UnifiedConfig[], metric: LatencyMetric): UnifiedConfig[] {
  const sorted = [...configs].sort((a, b) =>
    a.latency_ms[metric] !== b.latency_ms[metric]
      ? a.latency_ms[metric] - b.latency_ms[metric]
      : b.recall10 - a.recall10
  );
  const frontier: UnifiedConfig[] = [];
  let bestRecall = -1;
  for (const cfg of sorted) {
    if (cfg.recall10 > bestRecall) {
      frontier.push(cfg);
      bestRecall = cfg.recall10;
    }
  }
  return frontier;
}

function formatParams(cfg: UnifiedConfig): string {
  if (cfg.family === "exact") return "Sequential scan (no ANN index)";
  if (cfg.family === "ivfflat") return `lists=${cfg.lists}, probes=${cfg.probes}`;
  return `m=${cfg.m}, ef_construction=${cfg.ef_construction}, ef_search=${cfg.ef_search}`;
}

function shortConfigName(cfg: UnifiedConfig): string {
  if (cfg.family === "exact") return "Exact";
  if (cfg.family === "ivfflat") return `IVF p${cfg.probes}`;
  return `HNSW ef${cfg.ef_search}`;
}

const matchedLabels = ["exact_seq", "ivfflat_p10", "ivfflat_p20", "hnsw_ef10", "hnsw_ef40", "hnsw_ef100"] as const;
const selectStyle = "workspace-select max-w-full";
const heading = "text-xl font-semibold tracking-tight";

function ConfigMarker({
  family,
  cx,
  cy,
  selected,
  faded,
}: {
  family: Family;
  cx: number;
  cy: number;
  selected: boolean;
  faded?: boolean;
}) {
  const color = familyColor[family];
  const opacity = faded ? 0.28 : 1;
  const r = selected ? 6.5 : 4.6;
  const stroke = selected ? "var(--background)" : "none";
  const strokeWidth = selected ? 2 : 0;
  if (family === "exact") {
    return (
      <polygon
        points={`${cx},${cy - r - 1} ${cx + r + 1},${cy} ${cx},${cy + r + 1} ${cx - r - 1},${cy}`}
        fill={color}
        fillOpacity={opacity}
        stroke={stroke}
        strokeWidth={strokeWidth}
      />
    );
  }
  if (family === "ivfflat") {
    return (
      <polygon
        points={`${cx},${cy - r - 1} ${cx + r + 1},${cy + r} ${cx - r - 1},${cy + r}`}
        fill={color}
        fillOpacity={opacity}
        stroke={stroke}
        strokeWidth={strokeWidth}
      />
    );
  }
  return (
    <circle
      cx={cx}
      cy={cy}
      r={r}
      fill={color}
      fillOpacity={opacity}
      stroke={stroke}
      strokeWidth={strokeWidth}
    />
  );
}

function ExplainBlock({ title, explain }: { title: string; explain: ExplainInfo | null }) {
  if (!explain) {
    return (
      <p className="text-xs text-[var(--muted)]">
        {title}: not recorded for this configuration.
      </p>
    );
  }
  const scan = explain.scans[0];
  return (
    <div className="rounded border border-[var(--border)] bg-[var(--background)] p-3 text-xs">
      <div className="flex flex-wrap items-center justify-between gap-2 font-medium">
        <span>{title}</span>
        <span className="tabular-nums text-[var(--muted)]">
          plan {explain.planning_time_ms.toFixed(3)} ms · exec {explain.execution_time_ms.toFixed(3)} ms
        </span>
      </div>
      {scan && (
        <p className="mt-1.5 font-mono text-[11px] leading-5 text-[var(--muted)]">
          {scan.node_type}
          {scan.index_name ? ` on ${scan.index_name}` : ""}
          {" · "}rows {scan.actual_rows.toLocaleString()}
          {" · "}shared hit {scan.shared_hit_blocks.toLocaleString()} / read {scan.shared_read_blocks.toLocaleString()}
        </p>
      )}
    </div>
  );
}

export default function VectorExplorer() {
  const [workloadId, setWorkloadId] = useState<WorkloadId>("scifact_17k");
  const [metric, setMetric] = useState<LatencyMetric>("p95");
  const [logScale, setLogScale] = useState(true);
  const [overlay, setOverlay] = useState(false);
  const [recallTarget, setRecallTarget] = useState<number>(0.9);
  const [selectedLabel, setSelectedLabel] = useState<string>("hnsw_ef10");
  const [sortKey, setSortKey] = useState<SortKey>("recall");
  const [filterScale, setFilterScale] = useState<100000 | 10000>(100000);

  const activeWorkload = workloadMap.get(workloadId)!;
  const effectiveSelected = activeWorkload.configs.some((c) => c.label === selectedLabel)
    ? selectedLabel
    : activeWorkload.configs[0].label;
  const selectedConfig = activeWorkload.configs.find((c) => c.label === effectiveSelected)!;

  const pareto = useMemo(
    () => computePareto(activeWorkload.configs, metric),
    [activeWorkload, metric]
  );
  const paretoSet = useMemo(() => new Set(pareto.map((c) => c.label)), [pareto]);

  const bestMeetingTarget = useMemo(() => {
    if (recallTarget <= 0) return null;
    const qualifying = activeWorkload.configs.filter((c) => c.recall10 >= recallTarget);
    if (!qualifying.length) return null;
    return qualifying.reduce((best, curr) =>
      curr.latency_ms[metric] < best.latency_ms[metric] ? curr : best
    );
  }, [activeWorkload, recallTarget, metric]);

  const sortedConfigs = useMemo(() => {
    const list = [...activeWorkload.configs];
    if (sortKey === "recall") return list.sort((a, b) => b.recall10 - a.recall10 || a.latency_ms[metric] - b.latency_ms[metric]);
    if (sortKey === "latency") return list.sort((a, b) => a.latency_ms[metric] - b.latency_ms[metric]);
    if (sortKey === "build") return list.sort((a, b) => a.build_seconds - b.build_seconds || b.recall10 - a.recall10);
    return list.sort((a, b) => a.sizes_mb.total_mb - b.sizes_mb.total_mb || b.recall10 - a.recall10);
  }, [activeWorkload, sortKey, metric]);

  // Chart geometry
  const W = 680;
  const H = 300;
  const PAD_L = 52;
  const PAD_R = 20;
  const PAD_T = 18;
  const PAD_B = 42;
  const plotW = W - PAD_L - PAD_R;
  const plotH = H - PAD_T - PAD_B;

  const overlayWorkloads = useMemo(() => {
    if (!overlay) return [activeWorkload];
    return [
      workloadMap.get("scifact_17k")!,
      workloadMap.get("scifact_100k")!,
      workloadMap.get("synthetic_100k")!,
    ];
  }, [overlay, activeWorkload]);

  const allShownLatencies = overlayWorkloads.flatMap((w) => w.configs.map((c) => c.latency_ms[metric]));
  const rawMinX = Math.min(...allShownLatencies);
  const rawMaxX = Math.max(...allShownLatencies);
  const minX = logScale ? Math.max(0.05, rawMinX * 0.8) : 0;
  const maxX = logScale ? rawMaxX * 1.25 : rawMaxX * 1.08;

  const xPos = (val: number) => {
    if (logScale) {
      const lMin = Math.log10(minX);
      const lMax = Math.log10(maxX);
      return PAD_L + ((Math.log10(Math.max(val, minX)) - lMin) / (lMax - lMin)) * plotW;
    }
    return PAD_L + ((val - minX) / (maxX - minX || 1)) * plotW;
  };
  const yPos = (recall: number) => PAD_T + (1 - Math.max(0, Math.min(1, recall))) * plotH;

  const xTicks = useMemo(() => {
    if (logScale) {
      const candidates = [0.05, 0.1, 0.2, 0.5, 1, 2, 5, 10, 20];
      return candidates.filter((v) => v >= minX * 0.99 && v <= maxX * 1.01);
    }
    return [0, 0.25, 0.5, 0.75, 1].map((t) => maxX * t);
  }, [logScale, minX, maxX]);
  const yTicks = [0, 0.25, 0.5, 0.75, 1.0];

  const handleWorkloadChange = (id: WorkloadId) => {
    setWorkloadId(id);
    const next = workloadMap.get(id)!;
    const preferred = id === "scifact_17k"
      ? "hnsw_ef10"
      : id === "scifact_100k"
      ? "hnsw_ef64"
      : "hnsw_ef40";
    setSelectedLabel(next.configs.some((c) => c.label === preferred) ? preferred : next.configs[0].label);
  };

  // Course-scoped filtering section data (eval_m4)
  const filterScaleData = raw.synthetic.scales.find((s) => s.scale === filterScale)!;
  const maxBuildInWorkload = Math.max(...activeWorkload.configs.map((c) => c.build_seconds), 0.001);
  const maxTotalMbInWorkload = Math.max(...activeWorkload.configs.map((c) => c.sizes_mb.total_mb), 1);

  const uniqueBuildEntries = useMemo(() => {
    const seen = new Map<string, { label: string; family: Family; build_seconds: number; heap_mb: number; index_mb: number; total_mb: number }>();
    for (const c of activeWorkload.configs) {
      if (!seen.has(c.family)) {
        seen.set(c.family, {
          label: familyLabels[c.family],
          family: c.family,
          build_seconds: c.build_seconds,
          heap_mb: c.sizes_mb.heap_mb,
          index_mb: c.sizes_mb.index_mb,
          total_mb: c.sizes_mb.total_mb,
        });
      }
    }
    return Array.from(seen.values());
  }, [activeWorkload]);

  const writeRows = useMemo(() => {
    const out: { scale: number; label: string; family: Family; writes: WriteStats }[] = [];
    for (const s of [...raw.synthetic.scales].sort((a, b) => b.scale - a.scale)) {
      for (const c of s.configs) {
        const w = (c as { writes?: WriteStats }).writes;
        if (w) {
          out.push({ scale: s.scale, label: c.label, family: c.family as Family, writes: w });
        }
      }
    }
    return out;
  }, []);

  const concurrency100k = raw.synthetic.scales.find((s) => s.scale === 100000)?.concurrency ?? {};

  const sem17k = workloadMap.get("scifact_17k")!;
  const sem100k = workloadMap.get("scifact_100k")!;
  const syn100k = workloadMap.get("synthetic_100k")!;

  const semProj = raw.semantic.projection_1m;
  const synProj = raw.synthetic.projection_1m;

  return (
    <div className="space-y-10">
      <section aria-label="Benchmark scope and distinctions" className="rounded-md border border-[var(--border)] border-l-4 border-l-[var(--accent)] bg-[var(--subtle)] p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-sm font-semibold">How to read these benchmarks</h2>
          <span className="rounded bg-[var(--panel)] px-2 py-0.5 text-[11px] font-medium text-[var(--muted)] border border-[var(--border)]">
            Recorded · Local pgvector 1.0.0
          </span>
        </div>
        <ul className="mt-2 grid gap-1.5 text-xs leading-5 text-[var(--muted)] sm:grid-cols-2">
          <li><strong className="text-[var(--foreground)]">17,135 real passages:</strong> SciFact semantic embeddings from cached <code className="font-mono text-[11px]">all-MiniLM-L6-v2</code> (384d).</li>
          <li><strong className="text-[var(--foreground)]">100K jittered copies:</strong> tiled real chunks plus <code className="font-mono text-[11px]">σ=0.004</code> jitter (cos ≈ 0.997 to parent), not 100K independent passages.</li>
          <li><strong className="text-[var(--foreground)]">Synthetic stress workload:</strong> separate uniform-on-S³⁸³ random-vector experiments showing worst-case ANN recall collapse.</li>
          <li><strong className="text-[var(--foreground)]">ANN Recall@10:</strong> agreement with exact nearest-neighbor vectors — not semantic answer relevance. 1M scale was not executed.</li>
        </ul>
      </section>

      <section className="space-y-4">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div>
            <h2 className={heading}>Recall–latency Pareto frontier</h2>
            <p className="mt-1 text-xs text-[var(--muted)]">{activeWorkload.description}</p>
          </div>
          <span className="rounded border border-[var(--border)] px-2 py-0.5 text-[11px] font-medium">
            {activeWorkload.badge} · {activeWorkload.queryCount} queries
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-x-4 gap-y-2 rounded-md border border-[var(--border)] bg-[var(--panel)] p-3 text-xs">
          <label className="flex items-center gap-2">
            <span className="text-[var(--muted)]">Workload</span>
            <select
              className={selectStyle}
              value={workloadId}
              onChange={(e) => handleWorkloadChange(e.target.value as WorkloadId)}
            >
              {workloads.map((w) => (
                <option key={w.id} value={w.id}>{w.shortLabel}</option>
              ))}
            </select>
          </label>
          <label className="flex items-center gap-2">
            <span className="text-[var(--muted)]">Latency</span>
            <select
              className={selectStyle}
              value={metric}
              onChange={(e) => setMetric(e.target.value as LatencyMetric)}
            >
              <option value="p95">p95 (ms)</option>
              <option value="p50">p50 (ms)</option>
            </select>
          </label>
          <label className="flex items-center gap-2">
            <span className="text-[var(--muted)]">Recall target</span>
            <select
              className={selectStyle}
              value={recallTarget}
              onChange={(e) => setRecallTarget(Number(e.target.value))}
            >
              <option value={0}>Any</option>
              <option value={0.9}>≥ 0.90</option>
              <option value={0.95}>≥ 0.95</option>
              <option value={0.99}>≥ 0.99</option>
            </select>
          </label>
          <label className="flex items-center gap-1.5 cursor-pointer select-none">
            <input type="checkbox" checked={logScale} onChange={(e) => setLogScale(e.target.checked)} />
            Log latency axis
          </label>
          <label className="flex items-center gap-1.5 cursor-pointer select-none">
            <input type="checkbox" checked={overlay} onChange={(e) => setOverlay(e.target.checked)} />
            Overlay 17K / 100K / stress
          </label>
        </div>

        <div className="grid gap-4 lg:grid-cols-[minmax(0,1.65fr)_minmax(260px,1fr)]">
          <div className="rounded-md border border-[var(--border)] bg-[var(--panel)] p-3">
            <svg
              viewBox={`0 0 ${W} ${H}`}
              className="h-auto w-full overflow-visible"
              role="img"
              aria-label={`ANN Recall@10 versus ${metric} latency for ${activeWorkload.name}`}
            >
              {yTicks.map((t) => (
                <g key={`y-${t}`}>
                  <line
                    x1={PAD_L}
                    x2={W - PAD_R}
                    y1={yPos(t)}
                    y2={yPos(t)}
                    stroke="var(--border)"
                    strokeWidth="1"
                  />
                  <text
                    x={PAD_L - 8}
                    y={yPos(t) + 4}
                    textAnchor="end"
                    fontSize="10"
                    fill="var(--muted)"
                  >
                    {t.toFixed(2)}
                  </text>
                </g>
              ))}
              {xTicks.map((t) => (
                <g key={`x-${t}`}>
                  <line
                    x1={xPos(t)}
                    x2={xPos(t)}
                    y1={PAD_T}
                    y2={H - PAD_B}
                    stroke="var(--border)"
                    strokeDasharray="2 3"
                    strokeWidth="1"
                  />
                  <text
                    x={xPos(t)}
                    y={H - PAD_B + 16}
                    textAnchor="middle"
                    fontSize="10"
                    fill="var(--muted)"
                  >
                    {t < 1 ? t.toFixed(2) : t.toFixed(1).replace(/\.0$/, "")}
                  </text>
                </g>
              ))}

              {recallTarget > 0 && (
                <g>
                  <line
                    x1={PAD_L}
                    x2={W - PAD_R}
                    y1={yPos(recallTarget)}
                    y2={yPos(recallTarget)}
                    stroke="var(--success)"
                    strokeDasharray="4 4"
                    strokeWidth="1.2"
                  />
                  <text
                    x={W - PAD_R - 4}
                    y={yPos(recallTarget) - 5}
                    textAnchor="end"
                    fontSize="10"
                    fill="var(--success)"
                  >
                    target {recallTarget.toFixed(2)}
                  </text>
                </g>
              )}

              <text
                x={PAD_L + plotW / 2}
                y={H - 6}
                textAnchor="middle"
                fontSize="11"
                fill="var(--muted)"
              >
                Unfiltered query latency — {metric} (ms){logScale ? " · log scale" : ""}
              </text>
              <text
                transform={`translate(14, ${PAD_T + plotH / 2}) rotate(-90)`}
                textAnchor="middle"
                fontSize="11"
                fill="var(--muted)"
              >
                ANN Recall@10 vs exact
              </text>

              {overlay &&
                overlayWorkloads
                  .filter((w) => w.id !== activeWorkload.id)
                  .map((w) => {
                    const f = computePareto(w.configs, metric);
                    const dash = w.id === "synthetic_100k" ? "3 3" : "6 3";
                    const stroke = w.id === "synthetic_100k" ? "var(--danger)" : "var(--muted)";
                    return (
                      <g key={w.id}>
                        <polyline
                          fill="none"
                          stroke={stroke}
                          strokeOpacity={0.55}
                          strokeWidth="1.4"
                          strokeDasharray={dash}
                          points={f.map((c) => `${xPos(c.latency_ms[metric])},${yPos(c.recall10)}`).join(" ")}
                        />
                        {w.configs.map((c) => (
                          <ConfigMarker
                            key={`${w.id}-${c.label}`}
                            family={c.family}
                            cx={xPos(c.latency_ms[metric])}
                            cy={yPos(c.recall10)}
                            selected={false}
                            faded
                          />
                        ))}
                      </g>
                    );
                  })}

              <polyline
                fill="none"
                stroke="var(--accent)"
                strokeOpacity={0.7}
                strokeWidth="1.8"
                points={pareto.map((c) => `${xPos(c.latency_ms[metric])},${yPos(c.recall10)}`).join(" ")}
              />

              {activeWorkload.configs.map((c) => {
                const cx = xPos(c.latency_ms[metric]);
                const cy = yPos(c.recall10);
                const isSelected = c.label === selectedConfig.label;
                return (
                  <g
                    key={c.label}
                    role="button"
                    tabIndex={0}
                    aria-label={`${c.label}: Recall@10 ${c.recall10.toFixed(3)}, ${metric} ${c.latency_ms[metric].toFixed(3)} ms`}
                    onClick={() => setSelectedLabel(c.label)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter" || e.key === " ") {
                        e.preventDefault();
                        setSelectedLabel(c.label);
                      }
                    }}
                    className="cursor-pointer focus:outline-none"
                  >
                    <circle cx={cx} cy={cy} r={10} fill="transparent" />
                    {isSelected && (
                      <circle cx={cx} cy={cy} r={9} fill="none" stroke="var(--focus)" strokeWidth="1.5" />
                    )}
                    <ConfigMarker family={c.family} cx={cx} cy={cy} selected={isSelected} />
                  </g>
                );
              })}
            </svg>
            <div className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1 border-t border-[var(--border)] pt-2 text-[11px] text-[var(--muted)]">
              <span className="inline-flex items-center gap-1.5"><span className="inline-block h-2.5 w-2.5 rounded-full bg-[var(--accent)]" />HNSW (circle)</span>
              <span className="inline-flex items-center gap-1.5"><span className="inline-block h-0 w-0 border-x-[5px] border-b-[9px] border-x-transparent border-b-[var(--warning)]" />IVFFlat (triangle)</span>
              <span className="inline-flex items-center gap-1.5"><span className="inline-block h-2.5 w-2.5 rotate-45 bg-[var(--foreground)]" />Exact (diamond)</span>
              {overlay && (
                <>
                  <span className="text-[var(--foreground)]">Solid: {activeWorkload.shortLabel}</span>
                  <span>Dashed: other semantic</span>
                  <span className="text-[var(--danger)]">Dotted: stress 100K</span>
                </>
              )}
            </div>
            {recallTarget > 0 && (
              <p className="mt-2 text-xs text-[var(--muted)]">
                {bestMeetingTarget ? (
                  <>
                    Fastest meeting Recall@10 ≥ {recallTarget.toFixed(2)} ({metric}):{" "}
                    <button
                      type="button"
                      onClick={() => setSelectedLabel(bestMeetingTarget.label)}
                      className="lab-link font-medium"
                    >
                      {bestMeetingTarget.label}
                    </button>{" "}
                    ({bestMeetingTarget.recall10.toFixed(3)} recall · {bestMeetingTarget.latency_ms[metric].toFixed(3)} ms · {Math.round(bestMeetingTarget.qps_1client).toLocaleString()} QPS{bestMeetingTarget.family === "exact" ? " · only exact scan meets target" : ""}).
                  </>
                ) : (
                  <>No approximate or non-exact index meets Recall@10 ≥ {recallTarget.toFixed(2)} without exact scan on this workload.</>
                )}
              </p>
            )}
          </div>

          <aside aria-label="Selected index configuration" className="space-y-3 rounded-md border border-[var(--border)] bg-[var(--subtle)] p-4">
            <label className="flex flex-wrap items-center justify-between gap-2 text-xs font-medium">
              Configuration
              <select
                className={selectStyle}
                value={selectedConfig.label}
                onChange={(e) => setSelectedLabel(e.target.value)}
              >
                {activeWorkload.configs.map((c) => (
                  <option key={c.label} value={c.label}>
                    {c.label} ({familyLabels[c.family]})
                  </option>
                ))}
              </select>
            </label>
            <div>
              <p className="font-mono text-xs text-[var(--muted)]">{formatParams(selectedConfig)}</p>
              {paretoSet.has(selectedConfig.label) && (
                <p className="mt-1 text-[11px] font-medium text-[var(--success)]">On {metric} Pareto frontier</p>
              )}
            </div>
            <dl className="grid grid-cols-2 gap-2.5 text-xs tabular-nums">
              <div className="rounded border border-[var(--border)] bg-[var(--panel)] p-2">
                <dt className="text-[var(--muted)]">ANN Recall@10</dt>
                <dd className="mt-0.5 text-base font-semibold">{selectedConfig.recall10.toFixed(4)}</dd>
              </div>
              <div className="rounded border border-[var(--border)] bg-[var(--panel)] p-2">
                <dt className="text-[var(--muted)]">1-client QPS</dt>
                <dd className="mt-0.5 text-base font-semibold">{Math.round(selectedConfig.qps_1client).toLocaleString()}</dd>
              </div>
              <div className="rounded border border-[var(--border)] bg-[var(--panel)] p-2">
                <dt className="text-[var(--muted)]">p50 / p95 (ms)</dt>
                <dd className="mt-0.5 font-semibold">{selectedConfig.latency_ms.p50.toFixed(3)} / {selectedConfig.latency_ms.p95.toFixed(3)}</dd>
              </div>
              <div className="rounded border border-[var(--border)] bg-[var(--panel)] p-2">
                <dt className="text-[var(--muted)]">p99 / max (ms)</dt>
                <dd className="mt-0.5 font-semibold">{selectedConfig.latency_ms.p99.toFixed(3)} / {selectedConfig.latency_ms.max.toFixed(3)}</dd>
              </div>
              <div className="rounded border border-[var(--border)] bg-[var(--panel)] p-2">
                <dt className="text-[var(--muted)]">Build time</dt>
                <dd className="mt-0.5 font-semibold">{selectedConfig.build_seconds.toFixed(3)} s</dd>
              </div>
              <div className="rounded border border-[var(--border)] bg-[var(--panel)] p-2">
                <dt className="text-[var(--muted)]">Index / total</dt>
                <dd className="mt-0.5 font-semibold">{selectedConfig.sizes_mb.index_mb.toFixed(1)} / {selectedConfig.sizes_mb.total_mb.toFixed(1)} MB</dd>
              </div>
            </dl>
            <ExplainBlock title="EXPLAIN ANALYZE (unfiltered)" explain={selectedConfig.explain} />
          </aside>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
          <span className="text-[var(--muted)]">Click any row to inspect parameters and query plan.</span>
          <label className="flex items-center gap-2">
            <span className="text-[var(--muted)]">Sort by</span>
            <select className={selectStyle} value={sortKey} onChange={(e) => setSortKey(e.target.value as SortKey)}>
              <option value="recall">Highest Recall@10</option>
              <option value="latency">Lowest {metric} latency</option>
              <option value="build">Fastest build</option>
              <option value="storage">Smallest total size</option>
            </select>
          </label>
        </div>
        <div className="overflow-x-auto rounded-md border border-[var(--border)]" tabIndex={0} role="region" aria-label="All index configurations">
          <table className="w-full whitespace-nowrap text-right text-xs tabular-nums">
            <thead className="bg-[var(--subtle)] text-[var(--muted)]">
              <tr>
                <th scope="col" className="px-3 py-2 text-left">Config</th>
                <th scope="col" className="px-2 py-2 text-left">Family</th>
                <th scope="col" className="px-2 py-2">Recall@10</th>
                <th scope="col" className="px-2 py-2">p50 (ms)</th>
                <th scope="col" className="px-2 py-2">p95 (ms)</th>
                <th scope="col" className="px-2 py-2">p99 (ms)</th>
                <th scope="col" className="px-2 py-2">QPS</th>
                <th scope="col" className="px-2 py-2">Build (s)</th>
                <th scope="col" className="px-3 py-2">Index MB</th>
              </tr>
            </thead>
            <tbody>
              {sortedConfigs.map((c) => {
                const isSelected = c.label === selectedConfig.label;
                const meets = recallTarget > 0 && c.recall10 >= recallTarget;
                return (
                  <tr
                    key={c.label}
                    className={`border-t border-[var(--border)] ${isSelected ? "bg-[var(--accent-soft)]" : "hover:bg-[var(--subtle)]"}`}
                  >
                    <th scope="row" className="px-3 py-2 text-left font-medium">
                      <button
                        type="button"
                        onClick={() => setSelectedLabel(c.label)}
                        className="text-left hover:underline"
                      >
                        {c.label}
                      </button>
                      {bestMeetingTarget?.label === c.label && (
                        <span className="ml-2 rounded bg-[var(--success-bg)] px-1.5 py-0.5 text-[10px] text-[var(--success)]">Best</span>
                      )}
                      {!isSelected && !meets && recallTarget > 0 && (
                        <span className="ml-2 text-[10px] text-[var(--muted)]">below</span>
                      )}
                    </th>
                    <td className="px-2 py-2 text-left">{shortConfigName(c).split(" ")[0]}</td>
                    <td className="px-2 py-2">{c.recall10.toFixed(4)}</td>
                    <td className="px-2 py-2">{c.latency_ms.p50.toFixed(3)}</td>
                    <td className="px-2 py-2">{c.latency_ms.p95.toFixed(3)}</td>
                    <td className="px-2 py-2">{c.latency_ms.p99.toFixed(3)}</td>
                    <td className="px-2 py-2">{Math.round(c.qps_1client).toLocaleString()}</td>
                    <td className="px-2 py-2">{c.build_seconds.toFixed(3)}</td>
                    <td className="px-3 py-2">{c.sizes_mb.index_mb.toFixed(1)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </section>

      <section className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className={heading}>Course-scoped filtering (synthetic stress)</h2>
            <p className="mt-1 text-xs text-[var(--muted)]">
              Pre-filtered ANN queries behave very differently for skewed courses. Hot course 0 holds 70% of vectors; cold course 9 holds 0.5%.
            </p>
          </div>
          <label className="flex items-center gap-2 text-xs">
            <span className="text-[var(--muted)]">Scale</span>
            <select
              className={selectStyle}
              value={filterScale}
              onChange={(e) => setFilterScale(Number(e.target.value) as 100000 | 10000)}
            >
              <option value={100000}>100K synthetic stress</option>
              <option value={10000}>10K synthetic stress</option>
            </select>
          </label>
        </div>

        <div className="overflow-x-auto rounded-md border border-[var(--border)]" tabIndex={0} role="region" aria-label="Course-scoped filtering results">
          <table className="w-full whitespace-nowrap text-right text-xs tabular-nums">
            <thead className="bg-[var(--subtle)] text-[var(--muted)]">
              <tr>
                <th scope="col" className="px-3 py-2 text-left">Config</th>
                <th scope="col" className="px-2 py-2">Unfilt. Recall</th>
                <th scope="col" className="px-2 py-2">Unfilt. p95</th>
                <th scope="col" className="px-2 py-2">Hot (70%) Recall</th>
                <th scope="col" className="px-2 py-2">Hot p95</th>
                <th scope="col" className="px-2 py-2">Cold (0.5%) Recall</th>
                <th scope="col" className="px-2 py-2">Cold p95</th>
                <th scope="col" className="px-3 py-2">Cold avg rows</th>
              </tr>
            </thead>
            <tbody>
              {filterScaleData.configs.map((c) => {
                const underfilled = c.cold_course9_0_5pct.avg_returned < 10;
                return (
                  <tr key={c.label} className="border-t border-[var(--border)]">
                    <th scope="row" className="px-3 py-2 text-left font-medium">{c.label}</th>
                    <td className="px-2 py-2">{c.recall10_vs_exact.toFixed(3)}</td>
                    <td className="px-2 py-2">{c.unfiltered_latency_ms.p95.toFixed(3)} ms</td>
                    <td className="px-2 py-2">{c.hot_course0_70pct.recall10.toFixed(3)}</td>
                    <td className="px-2 py-2">{c.hot_course0_70pct.latency_ms.p95.toFixed(3)} ms</td>
                    <td className={`px-2 py-2 ${c.cold_course9_0_5pct.recall10 < 0.4 ? "text-[var(--danger)] font-medium" : ""}`}>
                      {c.cold_course9_0_5pct.recall10.toFixed(3)}
                    </td>
                    <td className="px-2 py-2">{c.cold_course9_0_5pct.latency_ms.p95.toFixed(3)} ms</td>
                    <td className={`px-3 py-2 ${underfilled ? "text-[var(--danger)] font-medium" : ""}`}>
                      {c.cold_course9_0_5pct.avg_returned.toFixed(2)}
                    </td>
                  </tr>
                );
              })}
              <tr className="border-t border-[var(--border)] bg-[var(--success-bg)]">
                <th scope="row" className="px-3 py-2 text-left font-medium">hnsw_iterative_scan (cold)</th>
                <td className="px-2 py-2 text-[var(--muted)]">—</td>
                <td className="px-2 py-2 text-[var(--muted)]">—</td>
                <td className="px-2 py-2 text-[var(--muted)]">—</td>
                <td className="px-2 py-2 text-[var(--muted)]">—</td>
                <td className="px-2 py-2 font-semibold text-[var(--success)]">
                  {filterScaleData.hnsw_iterative_scan_cold_course9.recall10.toFixed(3)}
                </td>
                <td className="px-2 py-2">{filterScaleData.hnsw_iterative_scan_cold_course9.latency_ms.p95.toFixed(3)} ms</td>
                <td className="px-3 py-2 font-semibold text-[var(--success)]">
                  {filterScaleData.hnsw_iterative_scan_cold_course9.avg_returned.toFixed(2)}
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <p className="text-xs leading-5 text-[var(--muted)]">
          Under-filling is a real IVFFlat failure mode in the recorded filtered loop: at low probes, cold-course 9 (0.5%) scans return fewer than 10 rows on average. Where captured below, cold-course <code className="font-mono text-[11px]">EXPLAIN ANALYZE</code> snapshots show PostgreSQL choosing the B-tree course index (<code className="font-mono text-[11px]">idx_vec_bench_*_course</code>).
        </p>
        <div className="grid gap-3 sm:grid-cols-2">
          {filterScaleData.configs
            .filter((c) => Boolean(c.explain_cold_filter))
            .map((c) => (
              <ExplainBlock
                key={`cold-${c.label}`}
                title={`${c.label} cold-course plan (${filterScale.toLocaleString()})`}
                explain={(c.explain_cold_filter as ExplainInfo | null) ?? null}
              />
            ))}
        </div>
      </section>

      <section className="space-y-4">
        <h2 className={heading}>Construction, storage and write overhead</h2>
        <div className="grid gap-4 md:grid-cols-2">
          <div className="space-y-3 rounded-md border border-[var(--border)] bg-[var(--panel)] p-4">
            <h3 className="text-sm font-semibold">Build time ({activeWorkload.shortLabel})</h3>
            <div className="space-y-2.5 text-xs tabular-nums">
              {uniqueBuildEntries.map((entry) => (
                <div key={entry.family} className="space-y-1">
                  <div className="flex justify-between">
                    <span>{entry.label}</span>
                    <span className="font-medium">{entry.build_seconds.toFixed(3)} s</span>
                  </div>
                  <div className="h-2 rounded bg-[var(--subtle)]">
                    <div
                      className="h-2 rounded"
                      style={{
                        width: `${Math.max(1.5, (entry.build_seconds / maxBuildInWorkload) * 100)}%`,
                        background: familyColor[entry.family],
                      }}
                    />
                  </div>
                </div>
              ))}
            </div>
            <p className="text-[11px] text-[var(--muted)]">Base table load time: {activeWorkload.loadSeconds.toFixed(3)} s for {activeWorkload.scale.toLocaleString()} vectors.</p>
          </div>
          <div className="space-y-3 rounded-md border border-[var(--border)] bg-[var(--panel)] p-4">
            <h3 className="text-sm font-semibold">Heap vs index size ({activeWorkload.shortLabel})</h3>
            <div className="space-y-2.5 text-xs tabular-nums">
              {uniqueBuildEntries.map((entry) => (
                <div key={entry.family} className="space-y-1">
                  <div className="flex justify-between">
                    <span>{entry.label}</span>
                    <span className="font-medium">{entry.total_mb.toFixed(1)} MB total</span>
                  </div>
                  <div className="flex h-2 overflow-hidden rounded bg-[var(--subtle)]">
                    <div
                      style={{ width: `${(entry.heap_mb / maxTotalMbInWorkload) * 100}%`, background: "var(--muted)" }}
                      title={`Heap ${entry.heap_mb.toFixed(1)} MB`}
                    />
                    <div
                      style={{ width: `${(entry.index_mb / maxTotalMbInWorkload) * 100}%`, background: familyColor[entry.family] }}
                      title={`Index ${entry.index_mb.toFixed(1)} MB`}
                    />
                  </div>
                  <p className="text-[11px] text-[var(--muted)]">
                    heap {entry.heap_mb.toFixed(1)} MB · index {entry.index_mb.toFixed(1)} MB
                  </p>
                </div>
              ))}
            </div>
          </div>
        </div>

        <div className="space-y-2">
          <h3 className="text-sm font-semibold">300-row write overhead (recorded in synthetic stress runs only)</h3>
          <div className="overflow-x-auto rounded-md border border-[var(--border)]" tabIndex={0} role="region" aria-label="Index write overhead">
            <table className="w-full whitespace-nowrap text-right text-xs tabular-nums">
              <thead className="bg-[var(--subtle)] text-[var(--muted)]">
                <tr>
                  <th scope="col" className="px-3 py-2 text-left">Scale</th>
                  <th scope="col" className="px-2 py-2 text-left">Config</th>
                  <th scope="col" className="px-2 py-2">Insert total</th>
                  <th scope="col" className="px-2 py-2">Insert / row</th>
                  <th scope="col" className="px-2 py-2">Update total</th>
                  <th scope="col" className="px-2 py-2">Update / row</th>
                  <th scope="col" className="px-3 py-2">Delete total</th>
                </tr>
              </thead>
              <tbody>
                {writeRows.map((row) => (
                  <tr key={`${row.scale}-${row.label}`} className="border-t border-[var(--border)]">
                    <td className="px-3 py-2 text-left">{row.scale.toLocaleString()}</td>
                    <th scope="row" className="px-2 py-2 text-left font-medium">{row.label}</th>
                    <td className="px-2 py-2">{row.writes.insert_total_ms.toFixed(2)} ms</td>
                    <td className={`px-2 py-2 ${row.writes.insert_ms_per_row > 1 ? "font-medium text-[var(--warning)]" : ""}`}>
                      {row.writes.insert_ms_per_row.toFixed(3)} ms
                    </td>
                    <td className="px-2 py-2">{row.writes.update_total_ms.toFixed(2)} ms</td>
                    <td className="px-2 py-2">{row.writes.update_ms_per_row.toFixed(3)} ms</td>
                    <td className="px-3 py-2">{row.writes.delete_total_ms.toFixed(2)} ms</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="text-xs text-[var(--muted)]">
            HNSW graph insertion is substantially slower than IVFFlat or exact heap inserts (3.954 vs 0.095 ms/row at 100K). Row-level insert/update/delete overhead was not measured in the semantic benchmark (<code className="font-mono text-[11px]">eval_m4_semantic</code> recorded build time and sizes only).
          </p>
        </div>

        <div className="space-y-2">
          <h3 className="text-sm font-semibold">Concurrent query snapshot (100K synthetic stress, 100 queries)</h3>
          <div className="overflow-x-auto rounded-md border border-[var(--border)]" tabIndex={0} role="region" aria-label="Concurrent vector query throughput">
            <table className="w-full whitespace-nowrap text-right text-xs tabular-nums">
              <thead className="bg-[var(--subtle)] text-[var(--muted)]">
                <tr>
                  <th scope="col" className="px-3 py-2 text-left">Run</th>
                  <th scope="col" className="px-2 py-2">Workers</th>
                  <th scope="col" className="px-2 py-2">QPS</th>
                  <th scope="col" className="px-2 py-2">p50 (ms)</th>
                  <th scope="col" className="px-2 py-2">p95 (ms)</th>
                  <th scope="col" className="px-3 py-2">p99 (ms)</th>
                </tr>
              </thead>
              <tbody>
                {Object.entries(concurrency100k).map(([key, run]) => (
                  <tr key={key} className="border-t border-[var(--border)]">
                    <th scope="row" className="px-3 py-2 text-left font-medium">{key}</th>
                    <td className="px-2 py-2">{run.workers}</td>
                    <td className="px-2 py-2">{Math.round(run.qps).toLocaleString()}</td>
                    <td className="px-2 py-2">{run.latency_ms.p50.toFixed(3)}</td>
                    <td className="px-2 py-2">{run.latency_ms.p95.toFixed(3)}</td>
                    <td className="px-3 py-2">{run.latency_ms.p99.toFixed(3)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      </section>

      <section className="space-y-4">
        <h2 className={heading}>Semantic vs synthetic stress comparison</h2>
        <p className="text-xs leading-5 text-[var(--muted)]">
          Matched configurations behave dramatically differently depending on intrinsic vector geometry. Real semantic embeddings live on a lower-dimensional manifold; uniform-on-S³⁸³ random vectors defeat both clustering and graph navigation.
        </p>
        <div className="overflow-x-auto rounded-md border border-[var(--border)]" tabIndex={0} role="region" aria-label="Matched configuration comparison across workloads">
          <table className="w-full whitespace-nowrap text-right text-xs tabular-nums">
            <thead className="bg-[var(--subtle)] text-[var(--muted)]">
              <tr>
                <th scope="col" className="px-3 py-2 text-left">Config</th>
                <th scope="col" className="px-2 py-2">SciFact 17K Recall</th>
                <th scope="col" className="px-2 py-2">17K p95</th>
                <th scope="col" className="px-2 py-2">Jittered 100K Recall</th>
                <th scope="col" className="px-2 py-2">100K p95</th>
                <th scope="col" className="px-2 py-2">Stress 100K Recall</th>
                <th scope="col" className="px-3 py-2">Stress p95</th>
              </tr>
            </thead>
            <tbody>
              {matchedLabels.map((label) => {
                const a = sem17k.configs.find((c) => c.label === label);
                const b = sem100k.configs.find((c) => c.label === label);
                const c = syn100k.configs.find((x) => x.label === label);
                return (
                  <tr key={label} className="border-t border-[var(--border)]">
                    <th scope="row" className="px-3 py-2 text-left font-medium">{label}</th>
                    <td className="px-2 py-2">{a ? a.recall10.toFixed(3) : "—"}</td>
                    <td className="px-2 py-2">{a ? `${a.latency_ms.p95.toFixed(3)} ms` : "—"}</td>
                    <td className="px-2 py-2">{b ? b.recall10.toFixed(3) : "—"}</td>
                    <td className="px-2 py-2">{b ? `${b.latency_ms.p95.toFixed(3)} ms` : "—"}</td>
                    <td className={`px-2 py-2 ${c && c.recall10 < 0.4 ? "font-medium text-[var(--danger)]" : ""}`}>
                      {c ? c.recall10.toFixed(3) : "—"}
                    </td>
                    <td className="px-3 py-2">{c ? `${c.latency_ms.p95.toFixed(3)} ms` : "—"}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>

        <div className="rounded-md border border-dashed border-[var(--border-strong)] bg-[var(--subtle)] p-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="text-sm font-semibold">1,000,000-vector scale</h3>
            <span className="rounded border border-[var(--border-strong)] bg-[var(--panel)] px-2 py-0.5 text-[11px] font-medium text-[var(--warning)]">
              Projected · Not executed
            </span>
          </div>
          <p className="mt-1.5 text-xs leading-5 text-[var(--muted)]">{semProj.reason}</p>
          <dl className="mt-3 grid grid-cols-2 gap-2.5 text-xs tabular-nums sm:grid-cols-4">
            <div className="rounded border border-[var(--border)] bg-[var(--panel)] p-2.5">
              <dt className="text-[var(--muted)]">Projected heap</dt>
              <dd className="mt-0.5 font-semibold">{semProj.projected_heap_mb.toLocaleString()} MB</dd>
            </div>
            <div className="rounded border border-[var(--border)] bg-[var(--panel)] p-2.5">
              <dt className="text-[var(--muted)]">Projected HNSW index</dt>
              <dd className="mt-0.5 font-semibold">{semProj.projected_hnsw_index_mb.toLocaleString()} MB</dd>
            </div>
            <div className="rounded border border-[var(--border)] bg-[var(--panel)] p-2.5">
              <dt className="text-[var(--muted)]">Projected IVFFlat index</dt>
              <dd className="mt-0.5 font-semibold">{semProj.projected_ivfflat_index_mb.toLocaleString()} MB</dd>
              <dd className="text-[10px] text-[var(--muted)]">({synProj.projected_ivfflat_index_mb.toLocaleString()} MB in eval_m4)</dd>
            </div>
            <div className="rounded border border-[var(--border)] bg-[var(--panel)] p-2.5">
              <dt className="text-[var(--muted)]">Est. HNSW build</dt>
              <dd className="mt-0.5 font-semibold">~{semProj.projected_hnsw_build_seconds_approx} s</dd>
            </div>
          </dl>
        </div>
      </section>
    </div>
  );
}
