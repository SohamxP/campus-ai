"use client";
import { useEffect, useRef, useState, type FormEvent } from "react";
import ConnectionNotice from "./ConnectionNotice";
import Link from "next/link";
import WorkspaceIcon,{CampusMark,type IconName} from "./WorkspaceIcon";
import { ThemeToggle } from "./ThemeProvider";
import FlashcardsPanel from "./FlashcardsPanel";
import QuizPanel from "./QuizPanel";
import ProgressPanel from "./ProgressPanel";
import CourseConversation from "./CourseConversation";
import { deleteDocument, getCourseWorkspace, getDocuments, uploadDocument, type Course, type DocumentItem } from "@/lib/api";
import { supabase } from "@/lib/supabase";
import { recordRecent } from "@/lib/dashboard.mjs";
import {courseSnapshot} from "@/lib/course-snapshot.mjs";
import { previewCourse,previewDocuments } from "@/lib/preview-study";

type Tab="ask"|"flashcards"|"quiz"|"progress";
const tabs: {id:Tab;label:string;icon:IconName}[] = [
 {id:"ask",label:"Ask AI",icon:"search"},{id:"flashcards",label:"Flashcards",icon:"book"},{id:"quiz",label:"Quiz",icon:"check"},{id:"progress",label:"Progress",icon:"chart"},
];
export default function IndexCourseWorkspace({courseId,demo=false}:{courseId:string;demo?:boolean}){
 const [course,setCourse]=useState<Course|null>(demo?previewCourse:null);
 const [documents,setDocuments]=useState<DocumentItem[]>(demo?previewDocuments:[]);
 const [loading,setLoading]=useState(!demo);
 const [error,setError]=useState("");
 const [statusDelayed,setStatusDelayed]=useState(false);
 const [activeTab,setActiveTab]=useState<Tab>("ask");
 const [selectedFile,setSelectedFile]=useState<File|null>(null);
 const [uploading,setUploading]=useState(false);
 const [deleting,setDeleting]=useState<string|null>(null);
 const [conversationRevision,setConversationRevision]=useState(0);
 const fileInput=useRef<HTMLInputElement>(null);
 const [reload,setReload]=useState(0);
 const ready=documents.filter(d=>d.status==="ready").length;
 const processing=documents.filter(d=>d.status==="processing").length;
 const home=demo?"/design-preview":"/";
 useEffect(()=>{
   if(demo)return;
   let active=true;
   const controller=new AbortController();
   setLoading(true);setError("");
   void (async()=>{
     try{
       const {data:{session}}=await supabase.auth.getSession();
       if(!active)return;
       if(!session)throw new Error("Sign in again.");
       const owner=session.user.id;
       const cachedCourse=courseSnapshot.readCourse(owner,courseId);
       if(cachedCourse)setCourse(cachedCourse);
       const {course:c,documents:docs}=await getCourseWorkspace(courseId,owner,controller.signal,session.access_token);
       if(!active)return;
       setCourse(c);setDocuments(docs);setLoading(false);
       try{const key="campusai-recent:"+owner;const raw=JSON.parse(localStorage.getItem(key)||"[]");localStorage.setItem(key,JSON.stringify(recordRecent(Array.isArray(raw)?raw:[],courseId)));}catch{}
     }catch{if(active){setCourse(null);setDocuments([]);setError("Could not load this course. Check your connection or sign in again.");setLoading(false);}}
   })();
   return ()=>{active=false;controller.abort();};
 },[courseId,demo,reload]);
 useEffect(()=>{
   if(demo||!processing)return;
   let active=true;let busy=false;const controller=new AbortController();
   const interval=window.setInterval(async()=>{if(busy)return;busy=true;try{const docs=await getDocuments(courseId,controller.signal);if(active){setDocuments(docs);setStatusDelayed(false);}}catch{if(active&&!controller.signal.aborted)setStatusDelayed(true);}finally{busy=false;}},2000);
   return ()=>{active=false;controller.abort();window.clearInterval(interval);};
 },[courseId,demo,processing]);
 async function handleUpload(event:FormEvent){
   event.preventDefault();if(!selectedFile||uploading||demo)return;
   setUploading(true);setError("");
   try{await uploadDocument(courseId,selectedFile);courseSnapshot.clear();setSelectedFile(null);if(fileInput.current)fileInput.current.value="";setDocuments(await getDocuments(courseId));}
   catch{setError("Could not upload document. Please try again.");}finally{setUploading(false);}
 }
 async function handleDelete(id:string){
   if(deleting||!window.confirm("Delete this document and its indexed content?"))return;
   setDeleting(id);setError("");
   try{if(!demo){await deleteDocument(id);courseSnapshot.clear();}setDocuments(old=>old.filter(d=>d.id!==id));setConversationRevision(n=>n+1);}
   catch{setError("Could not delete document.");}finally{setDeleting(null);}
 }
 const nav=(mobile=false)=><nav aria-label="Study tools" className={mobile?"index-course-mobile-tabs":""}>{tabs.map(tab=><button key={tab.id} type="button" className="workspace-nav-item" data-active={activeTab===tab.id} aria-current={activeTab===tab.id?"page":undefined} onClick={()=>setActiveTab(tab.id)}><WorkspaceIcon name={tab.icon}/><span>{tab.label}</span></button>)}</nav>;
 return <main className="index-course-shell">
    <a className="workspace-skip" href="#study-tools">Skip to study tools</a>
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
     <header className="index-course-top"><Link href={home} className="index-course-mobile-brand"><CampusMark/>CampusAI</Link><span className="index-course-breadcrumb"><Link href={home} className="hover:underline">My courses</Link><span className="mx-2">/</span><strong>{course?.code||"Course"}</strong><span className="mx-2">/</span>{tabs.find(t=>t.id===activeTab)?.label}</span><div className="workspace-topbar-right"><Link href="/engineering-lab" className="lab-link">Engineering Lab</Link><ThemeToggle/></div></header>
     {nav(true)}
     <div className="index-course-content" id="study-tools" tabIndex={-1}>
       {!demo&&<ConnectionNotice/>}
       <header className="index-course-heading"><h1>{course?.name||(loading?"Loading course…":"Course unavailable")}</h1><p>{course?.code?course.code+" · ":""}{loading?"Loading materials":!course?"":ready+" ready "+(ready===1?"document":"documents")}{processing?" · "+processing+" processing":""}</p>{course&&<a className="materials-jump lab-link" href="#course-materials">Course materials ↓</a>}</header>
       {error&&<div role="alert" className="workspace-message">{error}</div>}
       {!course&&!loading&&<button className="workspace-secondary" onClick={()=>setReload(n=>n+1)}>Try again</button>}
       {loading?<div className="index-course-grid" role="status" aria-label="Loading your course"><div className="index-study-panel animate-pulse space-y-3" aria-hidden="true"><div className="h-5 w-40 rounded bg-[var(--subtle)]"/><div className="h-24 w-full rounded bg-[var(--subtle)]"/></div><aside className="index-docs animate-pulse space-y-3 p-4" aria-hidden="true"><div className="h-4 w-32 rounded bg-[var(--subtle)]"/><div className="h-10 w-full rounded bg-[var(--subtle)]"/></aside></div>:course&&<div className="index-course-grid">
         <section className="index-study-panel" aria-label={tabs.find(t=>t.id===activeTab)?.label}>
           <div hidden={activeTab!=="ask"}><CourseConversation key={courseId+":"+conversationRevision} courseId={courseId} demo={demo} ready={ready>0}/></div>
           {activeTab==="flashcards"&&<FlashcardsPanel courseId={courseId} demo={demo} ready={ready>0}/>}
           {activeTab==="quiz"&&<QuizPanel courseId={courseId} demo={demo} ready={ready>0}/>}
           {activeTab==="progress"&&<ProgressPanel courseId={courseId} demo={demo}/>}
         </section>
         <aside id="course-materials" tabIndex={-1} className="index-docs" aria-label="Course materials">
           <div className="index-docs-head"><h2>Course materials</h2><span>{documents.length} files</span></div>
           {processing>0&&statusDelayed&&<p role="status" className="workspace-message">Document status update delayed. Retrying…</p>}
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
