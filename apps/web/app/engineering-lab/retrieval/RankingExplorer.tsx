"use client";
import {useState} from "react";
import data from "@/public/lab/retrieval.json";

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
const selectStyle = "workspace-select max-w-full";
const heading = "text-xl font-semibold tracking-tight";

function RankedList({example,side,initial}:{example:typeof data.examples[number];side:string;initial:Method}) {
  const [method,setMethod]=useState(initial);
  const relevance:Record<string,number|undefined>=example.relevance;
  return <section className="min-w-0 rounded-md border border-[var(--border)] p-4">
    <label className="flex flex-wrap items-center justify-between gap-2 font-medium">{side} method
      <select className={selectStyle} value={method} onChange={e=>setMethod(e.target.value as Method)}>
        {Object.entries(methods).map(([id,label])=><option key={id} value={id}>{label}</option>)}
      </select>
    </label>
    <p className="my-3 text-xs leading-5 text-[var(--muted)]">{descriptions[method]}</p>
    <ol className="divide-y divide-[var(--border)]">{example.ranks[method].slice(0,5).map((id,i)=>
      <li key={id}><details><summary className="cursor-pointer py-2">
        {i+1}. {passages[id].title} {Boolean(relevance[id])&&<small className="text-[var(--success)]">· Relevant</small>}
      </summary><p className="pb-3 leading-6">{passages[id].text}</p></details></li>)}</ol>
  </section>;
}

export default function RankingExplorer(){
  const [index,setIndex]=useState(0);
  const [order,setOrder]=useState("quality");
  const leaderboard=[...data.leaderboard].sort((a,b)=>order==="quality"
    ? b.ndcg_at_k[10]-a.ndcg_at_k[10] : a.latency_ms.p95-b.latency_ms.p95);
  const [caseId,setCaseId]=useState(data.cases.rerank_regressed[0].query_id);
  const ex=data.examples[index];
  const selected=cases.find(c=>c.query_id===caseId)!;
  return <>
    <section className="space-y-3">
      <h2 className={heading}>Passage comparison</h2>
      <p>Recorded offline replay on 36 synthetic course passages. Expand a rank to read the passage. Relevance labels come from the dataset author. Exact-term queries share vocabulary with the passage. Paraphrases test whether a method can find it through different wording.</p>
      <label className="flex flex-wrap items-center gap-3">Sample query
        <select className={selectStyle} value={index} onChange={e=>setIndex(Number(e.target.value))}>
          {data.examples.map(({query},i)=><option key={query.query_id} value={i}>{query.query_id} · {query.category.replaceAll("_"," ")}</option>)}
        </select>
      </label>
      <p className="border-l-2 border-[var(--accent)] pl-3 font-medium">{ex.query.question}</p>
      <div className="grid gap-3 md:grid-cols-2">
        <RankedList example={ex} side="First" initial="bm25"/><RankedList example={ex} side="Second" initial="dense"/>
      </div>
      <details><summary className="cursor-pointer">All labeled relevant passages ({Object.keys(ex.relevance).length})</summary>
        {Object.keys(ex.relevance).map(id=><div className="mt-3" key={id}><strong>{passages[id].title}</strong><p>{passages[id].text}</p></div>)}
      </details>
    </section>
    <section className="space-y-3">
      <h2 className={heading}>Quality and latency</h2>
      <p>Recorded SciFact evaluation on a local M4 CPU. The sweep used 200 development queries to select parameters and 300 held-out queries to measure performance. Latency covers in-memory retrieval and includes a mean query encoding cost for dense methods.</p>
      <label className="flex items-center gap-3">Order methods by <select className={selectStyle} value={order} onChange={e=>setOrder(e.target.value)}><option value="quality">Highest nDCG@10</option><option value="latency">Lowest p95 latency</option></select></label>
      <div className="overflow-x-auto" tabIndex={0} role="region" aria-label="Held-out results">
        <table className="w-full whitespace-nowrap text-right text-sm tabular-nums">
          <thead><tr>{["Method","nDCG@10","p95 (ms)","Hit@10","Recall@10","MRR@10"].map((col,i)=><th scope="col" key={col} className={"px-2 py-2 "+(!i?"text-left":"")}>{col}</th>)}</tr></thead>
          <tbody>{leaderboard.map(row=><tr key={row.name} className="border-t border-[var(--border)]">
            <th scope="row" className="px-2 py-2 text-left font-medium">{benchmarkNames[row.name]}</th>
            {[row.ndcg_at_k[10],row.latency_ms.p95,row.hit_at_k[10],row.recall_at_k[10],row.mrr].map((v,i)=><td key={i} className="px-2">{v.toFixed(i===1?2:4)}</td>)}
          </tr>)}</tbody>
        </table>
      </div>
      <p>Weighted RRF achieved the highest held-out nDCG@10. Dense search was faster. Rescoring adds a model evaluation for each candidate and can move relevant passages down the list. Both cross-encoder runs increased p95 and lowered average nDCG@10 relative to their fusion inputs.</p>
      <details><summary className="cursor-pointer">How to read the metrics</summary><p className="mt-2 leading-6">Hit@10 counts a query as a hit if any relevant document appears in its first ten results. Recall@10 measures the fraction of relevant documents found there. MRR@10 averages the reciprocal rank of the first relevant result, scoring a miss as zero. nDCG@10 discounts graded relevance by position and normalizes against the ideal order. The table averages quality across queries. p95 is the 95th percentile of query latency.</p></details>
    </section>
    <section className="space-y-3">
      <h2 className={heading}>Where rankings changed</h2>
      <p>The report preserves selected wins and regressions with per-query nDCG@10 and judged document IDs. These examples have no recorded passage order.</p>
      <label className="flex items-center gap-3">SciFact claim <select className={selectStyle} value={caseId} onChange={e=>setCaseId(e.target.value)}>
        {cases.map(c=><option key={c.query_id} value={c.query_id}>Claim {c.query_id}</option>)}
      </select></label>
      <blockquote className="border-l-2 border-[var(--accent)] pl-3">{selected.question}</blockquote>
      <dl className="grid grid-cols-2 gap-3 rounded-md bg-[var(--subtle)] p-4 sm:grid-cols-4">
        {Object.entries({"BM25":selected.bm25_ndcg10,"Dense":selected.dense_ndcg10,"Weighted RRF":selected.hybrid_ndcg10,"Rerank 10":selected.rerank_ndcg10}).map(([name,value])=><div key={name}><dt>{name}</dt><dd className="font-semibold tabular-nums">{value.toFixed(4)}</dd></div>)}
      </dl>
      <p className="text-xs text-[var(--muted)]">Judged relevant document IDs · {selected.relevant_doc_ids.join(", ")}</p>
    </section>
  </>;
}
