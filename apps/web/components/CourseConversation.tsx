"use client";
import {useEffect,useRef,useState,type FormEvent} from "react";
import {askConversation,type ConversationReply,type ConversationTurn} from "@/lib/api";
import {supabase} from "@/lib/supabase";
import {previewPrompt,previewAnswer,previewSources} from "@/lib/preview-study";
import WorkspaceIcon from "./WorkspaceIcon";

export default function CourseConversation({courseId,demo=false,ready}:{courseId:string;demo?:boolean;ready:boolean}) {
  const [question,setQuestion]=useState(demo?previewPrompt:"");
  const [turns,setTurns]=useState<ConversationReply[]>([]);
  const [mode,setMode]=useState<"auto"|"standalone"|"followup">("auto");
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  const owner=useRef<string|null>(null);
  const pending=useRef(false);
  const epoch=useRef(0);
  const active=useRef(true);
  useEffect(()=>{
    active.current=true;
    if(demo)return;
    const {data:{subscription}}=supabase.auth.onAuthStateChange((_event,session)=>{
      const next=session?.user.id||null;
      if(owner.current!==next){
        owner.current=next;epoch.current++;pending.current=false;setTurns([]);setQuestion("");setBusy(false);setError("");setMode("auto");
      }
    });
    return ()=>{active.current=false;epoch.current++;subscription.unsubscribe();};
  },[demo,courseId]);
  function reset(){
    epoch.current++;pending.current=false;setBusy(false);setTurns([]);setQuestion(demo?previewPrompt:"");setError("");setMode("auto");
  }
  async function submit(event:FormEvent){
    event.preventDefault();
    const text=question.trim();
    if(!text||!ready||pending.current)return;
    if(!demo&&!owner.current){setError("Sign in to start a conversation.");return;}
    pending.current=true;setBusy(true);setError("");
    const current=epoch.current;
    try{
      let root=turns.length-1;
      while(root>0&&turns[root].context_mode!=="standalone")root--;
      const thread=turns.slice(Math.max(0,root));
      const recent=thread.length>3?[thread[0],...thread.slice(-2)]:thread;
      const history:ConversationTurn[]=recent.map(t=>({question:t.question,answer:t.answer,mode:t.context_mode}));
      const reply:ConversationReply=demo?{question:text,answer:previewAnswer,sources:previewSources,context_mode:"standalone",context_turns:0}
        :await askConversation(courseId,text,history,mode,owner.current!);
      if(active.current&&epoch.current===current){
        setTurns(old=>[...old,reply].slice(-20));if(!demo)setQuestion("");setMode("auto");
      }
    }catch(e){if(active.current&&epoch.current===current)setError(e instanceof Error?e.message:"Could not generate an answer.");}
    finally{if(active.current&&epoch.current===current){pending.current=false;setBusy(false);}}
  }
  return <div className="space-y-4">
    <div className="flex items-start justify-between gap-2">
      <div><h2 className="font-semibold">Ask CampusAI</h2><p className="mt-1 text-sm text-[var(--muted)]">{demo?"Fixed example, no live AI requests.":"Ask questions and follow up on your course material."}</p></div>
      {!demo&&<button type="button" className="workspace-secondary" onClick={reset} disabled={busy}>New chat</button>}
    </div>
    {!demo&&<p className="text-xs leading-5 text-[var(--muted)]">Recent questions and answers may be sent with course excerpts to Google Gemini. Free-tier content may be used to improve Google products. Avoid confidential material. Chat history is kept only while this course is open.</p>}
    <div className="space-y-5" aria-live="polite">{turns.map((turn,i)=><article key={i} className="space-y-3 border-t border-[var(--border)] pt-4">
      <div className="rounded-md bg-[var(--subtle)] p-3"><p className="text-xs font-medium text-[var(--muted)]">You</p><p className="mt-1 whitespace-pre-wrap break-words text-sm">{turn.question}</p></div>
      <div><p className="text-xs font-medium text-[var(--muted)]">CampusAI{turn.context_mode==="followup"?" · Follow-up":""}</p><p className="mt-2 whitespace-pre-wrap break-words text-sm leading-7">{turn.answer}</p></div>
      {turn.sources.length>0&&<details className="rounded-md border border-[var(--border)] p-3"><summary className="cursor-pointer text-xs font-medium">Sources · {turn.sources.length}</summary>
      {turn.sources.map((source,j)=><div key={source.chunk_id} className="index-source-row"><span className="index-source-number">{j+1}</span><div className="min-w-0"><p className="break-words text-sm">{source.filename}</p><p className="text-xs text-[var(--muted)]">Page {source.page_number}</p></div></div>)}</details>}
    </article>)}</div>
    {error&&<p role="alert" className="text-sm text-[var(--danger)]">{error}</p>}
    <form onSubmit={submit} className="space-y-3">
      <label htmlFor="conversation-question" className="sr-only">Question</label>
      <textarea id="conversation-question" value={question} readOnly={demo} disabled={busy} maxLength={2000} onChange={e=>setQuestion(e.target.value)} placeholder={turns.length?"Ask a follow-up or a new question…":"Ask about your course material…"} rows={3} className="w-full resize-y rounded-md border border-[var(--border-strong)] bg-[var(--panel)] p-3 text-sm outline-none focus:border-[var(--focus)]"/>
      <div className="flex flex-wrap items-center justify-between gap-2">
        {!demo&&turns.length>0?<label className="text-xs text-[var(--muted)]">Context <select value={mode} disabled={busy} onChange={e=>setMode(e.target.value as typeof mode)} className="rounded border border-[var(--border)] bg-[var(--panel)] p-1"><option value="auto">Automatic</option><option value="followup">Follow-up</option><option value="standalone">New topic</option></select></label>:<span className="text-xs text-[var(--muted)]">{ready?"Course sources":"Upload a ready document first."}</span>}
        <button className="workspace-primary" disabled={!ready||!question.trim()||busy}>{busy?"Generating…":demo?"Show sample answer":"Ask CampusAI"}<WorkspaceIcon name="arrow" width={15} height={15}/></button>
      </div>
    </form>
  </div>;
}
