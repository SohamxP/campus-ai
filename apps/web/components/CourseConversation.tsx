"use client";
import {useEffect,useRef,useState,type FormEvent} from "react";
import {streamConversation,listSavedChats,createSavedChat,loadSavedChat,deleteSavedChat,type SavedChat,type ConversationReply,type ConversationTurn} from "@/lib/api";
import {supabase} from "@/lib/supabase";
import {previewPrompt,previewAnswer,previewSources} from "@/lib/preview-study";
import WorkspaceIcon from "./WorkspaceIcon";
import ConversationAnswer from "./ConversationAnswer";

export default function CourseConversation({courseId,demo=false,ready}:{courseId:string;demo?:boolean;ready:boolean}) {
  const [question,setQuestion]=useState(demo?previewPrompt:"");
  const [turns,setTurns]=useState<ConversationReply[]>([]);
  const [mode,setMode]=useState<"auto"|"standalone"|"followup">("auto");
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  const [saved,setSaved]=useState<SavedChat|null>(null);
  const [savedList,setSavedList]=useState<SavedChat[]>([]);
  const [showSaved,setShowSaved]=useState(false);
  const [partial,setPartial]=useState("");
  const [stage,setStage]=useState("");
  const streamAbort=useRef<AbortController|null>(null);
  const [answerOwner,setAnswerOwner]=useState<string|null>(null);
  const owner=useRef<string|null>(null);
  const pending=useRef(false);
  const epoch=useRef(0);
  const active=useRef(true);
  useEffect(()=>{
    active.current=true;
    epoch.current++;
    if(demo)return;
    const {data:{subscription}}=supabase.auth.onAuthStateChange((_event,session)=>{
      const next=session?.user.id||null;
      if(owner.current!==next){
        streamAbort.current?.abort();setPartial("");setStage("");
        setAnswerOwner(next);owner.current=next;epoch.current++;pending.current=false;setTurns([]);setQuestion("");setBusy(false);setError("");setMode("auto");setSaved(null);setSavedList([]);setShowSaved(false);
      }
    });
    return ()=>{active.current=false;streamAbort.current?.abort();subscription.unsubscribe();};
  },[demo,courseId]);
  function reset(){
    streamAbort.current?.abort();setPartial("");setStage("");
    epoch.current++;pending.current=false;setBusy(false);setTurns([]);setQuestion(demo?previewPrompt:"");setError("");setMode("auto");setSaved(null);
  }
  async function manage(action:"list"|"create"|"load"|"delete",id?:string){
    if(!owner.current||pending.current)return;
    if(action==="create"&&turns.length&&!window.confirm("Start a new saved chat? This does not save the current temporary chat."))return;
    if(action==="load"&&turns.length&&!saved&&!window.confirm("Replace the current temporary chat?"))return;
    if(action==="delete"&&!window.confirm("Permanently delete this saved chat?"))return;
    const who=owner.current,current=epoch.current;
    const valid=()=>active.current&&epoch.current===current;
    pending.current=true;setBusy(true);setError("");
    try{
      if(action==="create"){
        const chat=await createSavedChat(courseId,who);
        if(valid()){setSaved(chat);setTurns([]);setQuestion("");setMode("auto");setShowSaved(false);}
      }else if(action==="load"&&id){
        const chat=await loadSavedChat(courseId,who,id);
        if(valid()){setSaved(chat);setTurns(chat.turns);setQuestion("");setMode("auto");setShowSaved(false);}
      }else if(action==="delete"&&id){
        await deleteSavedChat(courseId,who,id);
        if(valid()&&saved?.id===id){setSaved(null);setTurns([]);setQuestion("");setMode("auto");}
        const data=await listSavedChats(courseId,who);
        if(valid())setSavedList(data.conversations);
      }else{
        const data=await listSavedChats(courseId,who);
        if(valid()){setSavedList(data.conversations);setShowSaved(true);}
      }
    }catch(e){if(valid())setError(e instanceof Error?e.message:"Saved conversation unavailable.");}
    finally{if(valid()){pending.current=false;setBusy(false);}}
  }
  async function submit(event:FormEvent){
    event.preventDefault();
    const text=question.trim();
    if(!text||!ready||pending.current||saved?.revision===50)return;
    if(!demo&&!owner.current){setError("Sign in to start a conversation.");return;}
    pending.current=true;setBusy(true);setError("");
    const current=epoch.current;
    const controller=new AbortController();streamAbort.current=controller;setPartial("");setStage("retrieving");
    try{
      let root=turns.length-1;
      while(root>0&&turns[root].context_mode!=="standalone")root--;
      const thread=turns.slice(Math.max(0,root));
      const recent=thread.length>3?[thread[0],...thread.slice(-2)]:thread;
      const history:ConversationTurn[]=recent.map(t=>({question:t.question,answer:t.answer,mode:t.context_mode}));
      const reply:ConversationReply=demo?{question:text,answer:previewAnswer,sources:previewSources,citation_status:"references_valid",cited_source_numbers:[1],context_mode:"standalone",context_turns:0}
        :await streamConversation(courseId,text,history,mode,owner.current!,saved??undefined,controller.signal,
          delta=>{if(active.current&&epoch.current===current&&!controller.signal.aborted)setPartial(old=>(old+delta).slice(0,16000));},
          next=>{if(active.current&&epoch.current===current&&!controller.signal.aborted)setStage(next);});
      if(active.current&&epoch.current===current&&!controller.signal.aborted){
        setTurns(old=>[...old,reply].slice(saved?-50:-20));if(reply.conversation)setSaved(reply.conversation);if(!demo)setQuestion("");setMode("auto");
      }
    }catch(e){if(active.current&&epoch.current===current)setError(controller.signal.aborted?(saved?"Stopped. Reload the saved chat before retrying; a completed answer may have been saved.":"Generation stopped."):(e instanceof Error?e.message:"Could not generate an answer."));}
    finally{if(active.current&&epoch.current===current){pending.current=false;setBusy(false);setPartial("");setStage("");streamAbort.current=null;}}
  }
  return <div className="space-y-4">
    <div className="flex items-start justify-between gap-2">
      <div><h2 className="font-semibold">Ask CampusAI</h2><p className="mt-1 text-sm text-[var(--muted)]">{demo?"Fixed example, no live AI requests.":"Ask questions about your course material. General academic background is labeled separately."}</p></div>
      {!demo&&<button type="button" className="workspace-secondary" onClick={reset} disabled={busy}>New chat</button>}
    </div>
    {!demo&&<p className="text-xs leading-5 text-[var(--muted)]">Recent questions and answers may be sent with course excerpts to Google Gemini. Free-tier content may be used to improve Google products. Avoid confidential material. Temporary chats stay in memory. Saved chats are opt-in and persist across devices until deleted. Deleting a document does not delete past saved answers.</p>}
    {!demo&&<div className="space-y-2 rounded-md border border-[var(--border)] p-3">
      <p className="text-xs text-[var(--muted)]">{saved?"Saved chat · "+saved.revision+"/50 turns":"Temporary chat · not stored in the database"}</p>
      <div className="flex flex-wrap gap-2">
        <button type="button" disabled={busy} className="workspace-secondary" onClick={()=>void manage("create")}>Start saved chat</button>
        <button type="button" disabled={busy} aria-expanded={showSaved} className="workspace-secondary" onClick={()=>showSaved?setShowSaved(false):void manage("list")}>{showSaved?"Hide saved chats":"Saved chats"}</button>
      </div>
      {showSaved&&<div className="space-y-2">{savedList.length===0?<p className="text-xs text-[var(--muted)]">No saved chats yet.</p>:savedList.map(chat=><div key={chat.id} className="flex items-center justify-between gap-2"><button type="button" disabled={busy} onClick={()=>void manage("load",chat.id)} className="break-words text-left text-sm underline">{chat.title}</button><button type="button" disabled={busy} onClick={()=>void manage("delete",chat.id)} className="workspace-secondary">Delete</button></div>)}</div>}
      {saved?.revision===50&&<p className="text-xs">This chat is full. Start a new chat to continue.</p>}
    </div>}
    <div className="space-y-5" aria-live="polite">{turns.map((turn,i)=><article key={i+":"+turn.question+":"+turn.answer} className="space-y-3 border-t border-[var(--border)] pt-4">
      <div className="rounded-md bg-[var(--subtle)] p-3"><p className="text-xs font-medium text-[var(--muted)]">You</p><p className="mt-1 whitespace-pre-wrap break-words text-sm">{turn.question}</p></div>
      <div><p className="mb-2 text-xs font-medium text-[var(--muted)]">CampusAI{turn.context_mode==="followup"?" · Follow-up":""}</p><ConversationAnswer turn={turn} courseId={courseId} ownerId={answerOwner} demo={demo}/></div>
    </article>)}</div>
    {busy&&stage&&<article className="space-y-2 border-t border-[var(--border)] pt-4"><p role="status" className="text-xs font-medium text-[var(--muted)]">{stage==="retrieving"?"Finding course material…":"Generating answer · citations pending"}</p>{partial&&<p className="whitespace-pre-wrap break-words text-sm leading-7">{partial}</p>}<button type="button" className="workspace-secondary" onClick={()=>streamAbort.current?.abort()}>Stop generating</button></article>}
    {error&&<p role="alert" className="text-sm text-[var(--danger)]">{error}</p>}
    <form onSubmit={submit} className="space-y-3">
      <label htmlFor="conversation-question" className="sr-only">Question</label>
      <textarea id="conversation-question" value={question} readOnly={demo} disabled={busy} maxLength={2000} onChange={e=>setQuestion(e.target.value)} placeholder={turns.length?"Ask a follow-up or a new question…":"Ask about your course material…"} rows={3} className="w-full resize-y rounded-md border border-[var(--border-strong)] bg-[var(--panel)] p-3 text-sm outline-none focus:border-[var(--focus)]"/>
      <div className="flex flex-wrap items-center justify-between gap-2">
        {!demo&&turns.length>0?<label className="text-xs text-[var(--muted)]">Context <select value={mode} disabled={busy} onChange={e=>setMode(e.target.value as typeof mode)} className="rounded border border-[var(--border)] bg-[var(--panel)] p-1"><option value="auto">Automatic</option><option value="followup">Follow-up</option><option value="standalone">New topic</option></select></label>:<span className="text-xs text-[var(--muted)]">{ready?"Course sources":"Upload a ready document first."}</span>}
        <button className="workspace-primary" disabled={!ready||!question.trim()||busy||saved?.revision===50}>{stage?"Generating…":demo?"Show sample answer":"Ask CampusAI"}<WorkspaceIcon name="arrow" width={15} height={15}/></button>
      </div>
    </form>
  </div>;
}
