"use client";

import {useCallback,useEffect,useRef,useState} from "react";
import {getDueFlashcards,rateFlashcard,type DueFlashcard,type ReviewRating} from "@/lib/api";
const ratings: {value:ReviewRating;label:string;hint:string}[] = [
  {value:"again",label:"Again",hint:"Forgot"},
  {value:"hard",label:"Hard",hint:"Needed effort"},
  {value:"good",label:"Good",hint:"Remembered"},
  {value:"easy",label:"Easy",hint:"Instant recall"},
];

export default function ReviewQueue({courseId}:{courseId:string}) {
  const [cards,setCards]=useState<DueFlashcard[]>([]);
  const [count,setCount]=useState(0);
  const [loaded,setLoaded]=useState(false);
  const [flipped,setFlipped]=useState(false);
  const [busy,setBusy]=useState(false);
  const [error,setError]=useState("");
  const [message,setMessage]=useState("");
  const pending=useRef(false);
  const request=useRef<{cardId:string;rating:ReviewRating;id:string}|null>(null);
  const refresh=useCallback(async()=>{
    if(pending.current)return;
    pending.current=true;setBusy(true);setError("");
    try{const data=await getDueFlashcards(courseId);setCards(data.cards);setCount(data.due_count);setFlipped(false);setLoaded(true);request.current=null;}
    catch(e){setError(e instanceof Error?e.message:"Could not load review queue.");}
    finally{pending.current=false;setBusy(false);}
  },[courseId]);
  useEffect(()=>{void refresh();},[refresh]);
  const card=cards[0];
  async function rate(rating:ReviewRating){
    if(!card||!flipped||pending.current)return;
    pending.current=true;setBusy(true);setError("");
    const old=request.current;
    const id=old?.cardId===card.id&&old.rating===rating?old.id:crypto.randomUUID();
    request.current={cardId:card.id,rating,id};
    try{
      const state=await rateFlashcard(courseId,card,rating,id);
      setCards(old=>old.filter(item=>item.id!==card.id));setCount(n=>Math.max(0,n-1));setFlipped(false);request.current=null;
      setMessage("Next review: "+new Date(state.due_at).toLocaleString());
    }catch(e){setError(e instanceof Error?e.message:"Could not save review.");}
    finally{pending.current=false;setBusy(false);}
  }
  return <section className="space-y-4" aria-label="Spaced repetition">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <div><h3 className="font-semibold">{loaded?count+" due for review":"Due-card review"}</h3><p className="mt-1 text-xs text-[var(--muted)]">Recall the answer before revealing it, then rate how well you remembered.</p></div>
      <button type="button" disabled={busy} className="workspace-secondary" onClick={()=>void refresh()}>Refresh due cards</button>
    </div>
    {error&&<p role="alert" className="text-sm text-[var(--danger)]">{error}</p>}
    {message&&<p role="status" className="text-xs text-[var(--muted)]">{message}</p>}
    {card?<><button type="button" disabled={busy} onClick={()=>setFlipped(v=>!v)} className="block min-h-48 w-full rounded-md border border-[var(--border)] bg-[var(--panel)] p-6 text-center">
      <span className="block text-xs text-[var(--muted)]">{flipped?"Answer":"Question"} · {card.topic}</span>
      <span className="mt-4 block text-lg leading-7">{flipped?card.back:card.front}</span>
      <span className="mt-4 block text-xs text-[var(--muted)]">{flipped?"Click to show question":"Click to reveal answer"}</span>
    </button>
    {flipped&&<div className="grid grid-cols-2 gap-2 sm:grid-cols-4">{ratings.map(r=><button type="button" key={r.value} disabled={busy} onClick={()=>void rate(r.value)} className="rounded-md border border-[var(--border-strong)] p-3 text-sm hover:bg-[var(--hover)] disabled:opacity-50">
      <strong className="block">{r.label}</strong><span className="text-xs text-[var(--muted)]">{r.hint}</span>
    </button>)}</div>}</>:loaded?<p className="rounded-md border border-[var(--border)] p-5 text-sm">{count>0?"More cards are due. Refresh to load the next batch.":"You're caught up. Come back when more cards are due."}</p>:busy?<p role="status" className="text-sm">Loading review queue…</p>:null}
  </section>;
}
