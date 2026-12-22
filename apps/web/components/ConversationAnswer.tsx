"use client";
import {useEffect,useRef,useState} from "react";
import {getSourceExcerpt,type AnswerBlock,type ConversationReply,type SourceExcerpt} from "@/lib/api";

export default function ConversationAnswer({turn,courseId,ownerId,demo=false}:{turn:ConversationReply;courseId:string;ownerId:string|null;demo?:boolean}){
  const [selected,setSelected]=useState<number|null>(null);
  const [excerpt,setExcerpt]=useState<SourceExcerpt|null>(null);
  const [error,setError]=useState("");
  const [loading,setLoading]=useState(false);
  const abort=useRef<AbortController|null>(null);
  useEffect(()=>()=>abort.current?.abort(),[]);
  async function inspect(n:number){
    abort.current?.abort();setSelected(n);setExcerpt(null);setError("");
    const source=turn.sources[n-1];
    if(!source||!ownerId||demo){setLoading(false);setError("Excerpt unavailable in this preview.");return;}
    const controller=new AbortController();abort.current=controller;setLoading(true);
    try{
      const result=await getSourceExcerpt(courseId,source.chunk_id,ownerId,controller.signal);
      if(!controller.signal.aborted)setExcerpt(result);
    }catch(e){if(!controller.signal.aborted)setError(e instanceof Error?e.message:"Source unavailable.");}
    finally{if(!controller.signal.aborted)setLoading(false);}
  }
  function inline(text:string){
    return text.split(/(\[Source \d+\]|\*\*[^*\n]+\*\*)/g).map((part,i)=>{
      const match=/^\[Source (\d+)\]$/.exec(part);
      if(match){
        const n=Number(match[1]);
        if(n>=1&&n<=turn.sources.length)return <button key={i} type="button" onClick={()=>void inspect(n)} className="mx-0.5 rounded border border-[var(--border)] px-1.5 py-0.5 text-xs font-medium underline" aria-label={`Inspect source ${n}`}>Source {n}</button>;
      }
      if(part.startsWith("**")&&part.endsWith("**"))return <strong key={i}>{part.slice(2,-2)}</strong>;
      return <span key={i}>{part}</span>;
    });
  }
  const blocks:AnswerBlock[]=turn.blocks??turn.answer.split(/\n+/).filter(Boolean).map(text=>text.startsWith("General academic background:")?{kind:"background",text:text.slice(28).trim()}:{kind:"paragraph",text});
  return <div className="space-y-3">
    <div className="space-y-2 text-sm leading-7 break-words">{blocks.map((b,i)=>{
      if(b.kind==="heading")return <h3 key={i} className="font-semibold">{inline(b.text)}</h3>;
      if(b.kind==="bullet")return <div key={i} className="flex gap-2"><span aria-hidden="true">•</span><span>{inline(b.text)}</span></div>;
      if(b.kind==="step")return <p key={i} className="pl-2">{inline(b.text)}</p>;
      if(b.kind==="code")return <pre key={i} className="overflow-x-auto whitespace-pre-wrap rounded border border-[var(--border)] p-3 text-xs">{b.text}</pre>;
      if(b.kind==="background")return <div key={i} className="rounded-md border border-[var(--border)] p-3"><p className="text-xs font-medium text-[var(--muted)]">General academic background · not course-verified</p><p>{inline(b.text)}</p></div>;
      return <p key={i} className="whitespace-pre-wrap">{inline(b.text)}</p>;
    })}</div>
    {turn.citation_status==="invalid_markers"&&<p className="text-xs text-[var(--danger)]">Some citation numbers were invalid.</p>}
    {turn.sources.length>0&&<details className="rounded-md border border-[var(--border)] p-3"><summary className="cursor-pointer text-xs font-medium">Course sources · {turn.sources.length}</summary>
      {turn.sources.map((source,j)=><button type="button" key={source.chunk_id} onClick={()=>void inspect(j+1)} className="index-source-row w-full text-left"><span className="index-source-number">{j+1}</span><span className="min-w-0"><span className="block break-words text-sm">{source.filename}</span><span className="block text-xs text-[var(--muted)]">Page {source.page_number}{turn.cited_source_numbers?.includes(j+1)?" · Cited":" · Retrieved"}</span></span></button>)}
    </details>}
    {selected!==null&&<section className="space-y-2 rounded-md border border-[var(--border)] p-3" aria-live="polite"><div className="flex items-center justify-between gap-2"><p className="text-sm font-semibold">Source {selected} · {turn.sources[selected-1]?.filename}</p><button type="button" className="workspace-secondary" onClick={()=>{abort.current?.abort();setSelected(null);}}>Close</button></div><p className="text-xs text-[var(--muted)]">Page {turn.sources[selected-1]?.page_number} · Current retrieved excerpt</p>{loading?<p className="text-sm">Loading excerpt…</p>:error?<p className="text-sm">{error}</p>:excerpt?<p className="whitespace-pre-wrap break-words text-sm leading-6">{excerpt.excerpt}</p>:null}</section>}
  </div>;
}
