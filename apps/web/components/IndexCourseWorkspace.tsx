"use client";
import { useEffect, useRef, useState, type FormEvent } from "react";
import Link from "next/link";
import WorkspaceIcon,{CampusMark,type IconName} from "./WorkspaceIcon";
import { ThemeToggle } from "./ThemeProvider";
import FlashcardsPanel from "./FlashcardsPanel";
import QuizPanel from "./QuizPanel";
import ProgressPanel from "./ProgressPanel";
import { askCampusAI, deleteDocument, getCourse, getDocuments, uploadDocument, type Course, type DocumentItem, type Source } from "@/lib/api";
import { supabase } from "@/lib/supabase";
import { recordRecent } from "@/lib/dashboard.mjs";
import { previewCourse,previewDocuments,previewPrompt,previewAnswer,previewSources } from "@/lib/preview-study";

type Tab="ask"|"flashcards"|"quiz"|"progress";
const tabs: {id:Tab;label:string;icon:IconName}[] = [
 {id:"ask",label:"Ask AI",icon:"search"},{id:"flashcards",label:"Flashcards",icon:"book"},{id:"quiz",label:"Quiz",icon:"check"},{id:"progress",label:"Progress",icon:"chart"},
];
export default function IndexCourseWorkspace({courseId,demo=false}:{courseId:string;demo?:boolean}){
 const [course,setCourse]=useState<Course|null>(demo?previewCourse:null);
 const [documents,setDocuments]=useState<DocumentItem[]>(demo?previewDocuments:[]);
 const [loading,setLoading]=useState(!demo);
 const [error,setError]=useState("");
 const [activeTab,setActiveTab]=useState<Tab>("ask");
 const [selectedFile,setSelectedFile]=useState<File|null>(null);
 const [uploading,setUploading]=useState(false);
 const [deleting,setDeleting]=useState<string|null>(null);
 const [asking,setAsking]=useState(false);
 const [question,setQuestion]=useState(demo?previewPrompt:"");
 const [answer,setAnswer]=useState("");
 const [sources,setSources]=useState<Source[]>([]);
 const fileInput=useRef<HTMLInputElement>(null);
 const pending=useRef(false);
 const [reload,setReload]=useState(0);
 const ready=documents.filter(d=>d.status==="ready").length;
 const processing=documents.filter(d=>d.status==="processing").length;
 const home=demo?"/design-preview":"/";
 useEffect(()=>{
   if(demo)return;
   let active=true;
   setLoading(true);setError("");
   void Promise.all([getCourse(courseId),getDocuments(courseId)]).then(async ([c,docs])=>{
     if(!active)return;
     setCourse(c);setDocuments(docs);
     try{const {data:{session}}=await supabase.auth.getSession();if(active&&session){const key="campusai-recent:"+session.user.id;const raw=JSON.parse(localStorage.getItem(key)||"[]");localStorage.setItem(key,JSON.stringify(recordRecent(Array.isArray(raw)?raw:[],courseId)));}}catch{}
   }).catch(()=>{if(active){setCourse(null);setError("Could not load this course. Check your connection or sign in again.");}}).finally(()=>{if(active)setLoading(false);});
   return ()=>{active=false;};
 },[courseId,demo,reload]);
 useEffect(()=>{
   if(demo||!processing)return;
   let active=true;let busy=false;
   const interval=window.setInterval(async()=>{if(busy)return;busy=true;try{const docs=await getDocuments(courseId);if(active)setDocuments(docs);}catch{}finally{busy=false;}},2000);
   return ()=>{active=false;window.clearInterval(interval);};
 },[courseId,demo,processing]);
 async function handleUpload(event:FormEvent){
   event.preventDefault();if(!selectedFile||uploading||demo)return;
   setUploading(true);setError("");
   try{await uploadDocument(courseId,selectedFile);setSelectedFile(null);if(fileInput.current)fileInput.current.value="";setDocuments(await getDocuments(courseId));}
   catch{setError("Could not upload document. Please try again.");}finally{setUploading(false);}
 }
 async function handleDelete(id:string){
   if(deleting||!window.confirm("Delete this document and its indexed content?"))return;
   setDeleting(id);setError("");
   try{if(!demo)await deleteDocument(id);setDocuments(old=>old.filter(d=>d.id!==id));}
   catch{setError("Could not delete document.");}finally{setDeleting(null);}
 }
 async function handleQuestion(event:FormEvent){
   event.preventDefault();if(!question.trim()||pending.current||!ready)return;
   pending.current=true;setAsking(true);setError("");setAnswer("");setSources([]);
   try{if(demo){setAnswer(previewAnswer);setSources(previewSources);}else{const response=await askCampusAI(courseId,question.trim());setAnswer(response.answer);setSources(response.sources);}}
   catch(e){setError(e instanceof Error?e.message:"Could not generate an answer. Please try again.");}finally{pending.current=false;setAsking(false);}
 }
 const nav=(mobile=false)=><nav aria-label="Study tools" className={mobile?"index-course-mobile-tabs":""}>{tabs.map(tab=><button key={tab.id} type="button" className="workspace-nav-item" data-active={activeTab===tab.id} aria-current={activeTab===tab.id?"page":undefined} onClick={()=>setActiveTab(tab.id)}><WorkspaceIcon name={tab.icon}/><span>{tab.label}</span></button>)}</nav>;
 return <main className="index-course-shell">
   <aside className="index-course-rail">
     <Link href={home} className="workspace-brand"><CampusMark/>CampusAI</Link>
     <Link href={home} className="workspace-nav-item"><WorkspaceIcon name="home"/><span>My courses</span></Link>
     <div className="workspace-nav-heading">Current course</div>
     <div className="index-course-label"><strong>{course?.name||"Course"}</strong><span>{course?.code||""}</span></div>
     <div className="workspace-nav-heading">Study tools</div>{nav()}
     <div className="workspace-sidebar-bottom"><ThemeToggle label/></div>
   </aside>
   <div className="index-course-main">
     {demo&&<div className="workspace-preview-note"><span>Index study preview · fictional materials and answers · no AI requests</span><Link className="underline" href={home}>Compare dashboards</Link></div>}
     <header className="index-course-top"><Link href={home} className="index-course-mobile-brand"><CampusMark/>CampusAI</Link><span className="index-course-breadcrumb"><Link href={home} className="hover:underline">My courses</Link><span className="mx-2">/</span><strong>{course?.code||"Course"}</strong><span className="mx-2">/</span>{tabs.find(t=>t.id===activeTab)?.label}</span><div className="workspace-topbar-right"><ThemeToggle/></div></header>
     {nav(true)}
     <div className="index-course-content">
       <header className="index-course-heading"><h1>{course?.name||(loading?"Loading course…":"Course unavailable")}</h1><p>{course?.code?course.code+" · ":""}{loading?"Loading materials":ready+" ready "+(ready===1?"document":"documents")}{processing?" · "+processing+" processing":""}</p></header>
       {error&&<div role="alert" className="workspace-message">{error}</div>}
       {!course&&!loading&&<button className="workspace-secondary" onClick={()=>setReload(n=>n+1)}>Try again</button>}
       {loading?<div className="workspace-empty" role="status">Loading your course…</div>:course&&<div className="index-course-grid">
         <section className="index-study-panel" aria-label={tabs.find(t=>t.id===activeTab)?.label}>
           {activeTab==="ask"&&<>
             <h2 className="font-semibold">Ask CampusAI</h2>
             <p className="mt-1 text-sm leading-6 text-[var(--muted)]">{demo?"Try the example below. This is a fixed sample response, not a live AI answer.":"Ask questions grounded in the documents uploaded to this course."}</p>
             {!demo&&<p className="mt-2 text-xs text-[var(--muted)]">AI requests send relevant course excerpts to Google Gemini. Free-tier content may be used to improve Google products; avoid sensitive or confidential material.</p>}
             <form onSubmit={handleQuestion} className="mt-5">
               <label className="sr-only" htmlFor="study-question">Question</label>
               <textarea id="study-question" value={question} readOnly={demo} onChange={event=>setQuestion(event.target.value)} placeholder="Ask about your course material…" rows={4} className="w-full resize-y rounded-md border border-[var(--border-strong)] bg-[var(--panel)] px-3 py-2.5 text-sm leading-6 outline-none focus:border-[var(--focus)]"/>
               <div className="mt-3 flex flex-wrap items-center justify-between gap-2"><span className="text-xs text-[var(--muted)]">{!ready?"Upload a ready document to ask questions.":demo?"Example question":"Gemini Flash-Lite · course sources"}</span><button className="workspace-primary" disabled={!question.trim()||asking||!ready}>{asking?"Generating…":demo?"Show sample answer":"Ask CampusAI"}<WorkspaceIcon name="arrow" width={15} height={15}/></button></div>
             </form>
             {answer&&<div className="mt-6 border-t border-[var(--border)] pt-5" aria-live="polite"><h3 className="text-sm font-semibold">{demo?"Sample answer":"Answer"}</h3><p className="mt-3 whitespace-pre-wrap break-words text-sm leading-7">{answer}</p>{sources.length>0&&<section className="mt-6"><h3 className="text-xs font-semibold text-[var(--muted)]">Sources · {sources.length}</h3><div className="mt-2">{sources.map((source,i)=><div key={source.chunk_id} className="index-source-row"><span className="index-source-number">{i+1}</span><div className="min-w-0"><p className="break-words text-sm font-medium">{source.filename}</p><p className="mt-1 text-xs text-[var(--muted)]">Page {source.page_number}{demo?" · fictional reference":""}</p></div></div>)}</div></section>}</div>}
           </>}
           {activeTab==="flashcards"&&<FlashcardsPanel courseId={courseId} demo={demo} ready={ready>0}/>}
           {activeTab==="quiz"&&<QuizPanel courseId={courseId} demo={demo} ready={ready>0}/>}
           {activeTab==="progress"&&<ProgressPanel courseId={courseId} demo={demo}/>}
         </section>
         <aside className="index-docs" aria-label="Course materials">
           <div className="index-docs-head"><h2>Course materials</h2><span>{documents.length} files</span></div>
           <form className="index-upload" onSubmit={handleUpload}>
             {demo?<p className="text-xs leading-5 text-[var(--muted)]">Sample PDFs. Uploads are disabled in the design preview.</p>:<><input ref={fileInput} type="file" accept=".pdf,application/pdf" aria-label="Choose PDF" onChange={event=>setSelectedFile(event.target.files?.[0]||null)} disabled={uploading}/><button className="workspace-secondary" disabled={uploading||!selectedFile}><WorkspaceIcon name="plus" width={15} height={15}/>{uploading?"Uploading…":"Upload PDF"}</button></>}
           </form>
           {documents.length===0&&<p className="p-4 text-xs text-[var(--muted)]">No documents uploaded yet.</p>}
           {documents.map(doc=><div key={doc.id} className="index-doc-row"><WorkspaceIcon name="file" width={16} height={16}/><div className="min-w-0 flex-1"><p>{doc.filename}</p><p className={"mt-1 text-[11px] "+(doc.status==="processing"?"text-[var(--warning)]":doc.status==="failed"?"text-[var(--danger)]":"text-[var(--muted)]")}>{doc.status==="ready"?doc.page_count+" pages · Ready":doc.status==="processing"?"Processing…":doc.status==="failed"?"Processing failed":doc.status}</p></div><button type="button" className="workspace-icon-button" aria-label={"Delete "+doc.filename} title="Delete document" disabled={!!deleting||doc.status==="processing"} onClick={()=>void handleDelete(doc.id)}><WorkspaceIcon name="trash" width={14} height={14}/></button></div>)}
         </aside>
       </div>}
     </div>
   </div>
 </main>;
}
