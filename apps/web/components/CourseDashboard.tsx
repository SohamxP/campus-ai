"use client";
import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import ConnectionNotice from "./ConnectionNotice";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { supabase } from "@/lib/supabase";
import { createCourse, listCourses, getDocuments, getMastery, getCourseOverview, updateCourse, removeCourse, type Course } from "@/lib/api";
import { filterCourses, recordRecent, validateCourse, summarizeMastery } from "@/lib/dashboard.mjs";
import WorkspaceIcon, { CampusMark } from "./WorkspaceIcon";
import {courseSnapshot} from "@/lib/course-snapshot.mjs";
import { ThemeToggle } from "./ThemeProvider";

type Design = "studio" | "library" | "index" | "scholar";
const designs: {id: Design; name: string; description: string}[] = [
  {id:"studio", name:"A · Studio", description:"Sage workspace · original design"},
  {id:"library", name:"B · Library", description:"Editorial · spacious, top navigation"},
  {id:"index", name:"C · Index", description:"Compact · monochrome, list-first"},
  {id:"scholar", name:"D · Scholar", description:"Warm, editorial typography · compact course index"},
];

type Metrics = {documents: number | null; attempts: number | null; accuracy: number | null};
type Modal = {kind: "create"} | {kind: "edit" | "delete"; course: Course};
const sampleCourses: Course[] = [
  {id:"demo-1", user_id:"demo",name:"Data Structures & Algorithms",code:"CSE 3318",created_at:"2026-11-24T12:00:00Z"},
  {id:"demo-2", user_id:"demo",name:"Linear Algebra",code:"MATH 3330",created_at:"2026-11-22T12:00:00Z"},
  {id:"demo-3", user_id:"demo",name:"Database Systems",code:"CSE 3330",created_at:"2026-11-21T12:00:00Z"},
  {id:"demo-4", user_id:"demo",name:"Operating Systems",code:"CSE 3320",created_at:"2026-11-19T12:00:00Z"},
  {id:"demo-5", user_id:"demo",name:"Probability & Statistics",code:"MATH 3313",created_at:"2026-11-16T12:00:00Z"},
];
const sampleMetrics: Record<string, Metrics> = {
  "demo-1":{documents:5,attempts:12,accuracy:83}, "demo-2":{documents:3,attempts:8,accuracy:75},
  "demo-3":{documents:4,attempts:10,accuracy:90}, "demo-4":{documents:2,attempts:0,accuracy:null}, "demo-5":{documents:1,attempts:0,accuracy:null},
};

function courseColor(id: string) {
  return ["green","sand","slate","rose"][Array.from(id).reduce((sum,char)=>sum+char.charCodeAt(0),0)%4];
}

function CourseDialog({modal, busy, error, close, submit}: {modal: Modal; busy: boolean; error: string; close: () => void; submit: (name: string,code: string) => void}) {
  const ref = useRef<HTMLDialogElement>(null);
  const [name,setName]=useState(modal.kind==="create"?"":modal.course.name);
  const [code,setCode]=useState(modal.kind==="create"?"":modal.course.code??"");
  const [localError,setLocalError]=useState("");
  useEffect(()=>{ const el=ref.current; el?.showModal(); return ()=>el?.close(); },[]);
  function handleSubmit(event: FormEvent) {
    event.preventDefault();
    if(busy)return;
    if(modal.kind!=="delete") {const problem=validateCourse(name,code);if(problem){setLocalError(problem);return;}}
    setLocalError("");submit(name.trim(),code.trim());
  }
  const removing=modal.kind==="delete";
  return <dialog ref={ref} className="workspace-dialog" onCancel={event=>{event.preventDefault();if(!busy)close();}} aria-labelledby="course-dialog-title">
    <form onSubmit={handleSubmit}>
      <h2 id="course-dialog-title">{removing?"Delete course?":modal.kind==="edit"?"Edit course":"New course"}</h2>
      <p>{removing?"This permanently removes "+modal.course.name+" and its study materials. This cannot be undone.":modal.kind==="edit"?"Update the name or course code. Your study materials will stay in place.":"Give your course a name. You can add PDFs and start studying after creating it."}</p>
      {!removing&&<>
        <div className="workspace-field"><label htmlFor="course-name">Course name</label><input autoFocus id="course-name" required maxLength={120} value={name} onChange={e=>setName(e.target.value)} disabled={busy} placeholder="e.g. Data Structures"/></div>
        <div className="workspace-field"><label htmlFor="course-code">Course code <span style={{color:"var(--muted)",fontWeight:400}}>(optional)</span></label><input id="course-code" maxLength={40} value={code} onChange={e=>setCode(e.target.value)} disabled={busy} placeholder="e.g. CSE 3318"/></div>
      </>}
      {(localError||error)&&<div role="alert" className="workspace-message">{localError||error}</div>}
      <div className="workspace-dialog-actions"><button type="button" className="workspace-secondary" disabled={busy} onClick={close}>Cancel</button><button type="submit" className={"workspace-primary"+(removing?" workspace-danger":"")} disabled={busy}>{busy?"Saving…":removing?"Delete course":modal.kind==="edit"?"Save changes":"Create course"}</button></div>
    </form>
  </dialog>;
}

export default function CourseDashboard({demo=false}: {demo?: boolean}) {
  const router=useRouter();
  const [courses,setCourses]=useState<Course[]>(demo?sampleCourses:[]);
  const [metrics,setMetrics]=useState<Record<string,Metrics>>(demo?sampleMetrics:{});
  const [email,setEmail]=useState(demo?"student@example.com":"");
  const [userId,setUserId]=useState(demo?"demo":"");
  const [loading,setLoading]=useState(!demo);
  const [loadError,setLoadError]=useState("");
  const [query,setQuery]=useState("");
  const [sort,setSort]=useState("newest");
  const [view,setView]=useState<"grid"|"list">("list");
  const [design,setDesign]=useState<Design>("index");
  function changeDesign(next: Design) { setDesign(next); setView(next==="index"||next==="scholar"?"list":"grid"); setMenu(null); }
  const [section,setSection]=useState<"all"|"recent">("all");
  const [recent,setRecent]=useState<string[]>(demo?["demo-1","demo-3"]:[]);
  const [modal,setModal]=useState<Modal|null>(null);
  const [modalError,setModalError]=useState("");
  const [saving,setSaving]=useState(false);
  const [menu,setMenu]=useState<string|null>(null);
  const [notice,setNotice]=useState("");
  const [demoOpen,setDemoOpen]=useState<Course|null>(null);
  const requestId=useRef(0);
  const accountId=useRef("");
  const accountToken=useRef("");
  const savingRef=useRef(false);
  const refreshAbort=useRef<AbortController|null>(null);
  const refresh=useCallback(async(token?:string)=>{
    const owner=accountId.current;
    if(!owner)return;
    refreshAbort.current?.abort();
    const controller=new AbortController();refreshAbort.current=controller;
    const current=++requestId.current;
    const valid=()=>current===requestId.current&&accountId.current===owner&&!controller.signal.aborted;
    const cached=courseSnapshot.read(owner);
    if(cached){setCourses(cached.courses);setMetrics(cached.metrics);setLoading(false);}
    else setLoading(true);
    setLoadError("");
    const activeToken=token||accountToken.current||undefined;
    try{
      const overview=await getCourseOverview(owner,controller.signal,activeToken);
      if(!valid())return;
      if(overview){
        courseSnapshot.write(owner,overview);
        setCourses(overview.courses);setMetrics(overview.metrics);setLoading(false);
        return;
      }
      // Temporary compatibility with the previous backend; reuse one token and abort signal.
      const items=await listCourses(controller.signal,activeToken);
      if(!valid())return;
      if(items.some(c=>c.user_id!==owner))throw new Error("Course ownership mismatch.");
      setCourses(items);setMetrics({});setLoading(false);
      const allMetrics:Record<string,Metrics>={};
      for(let i=0;i<items.length;i+=3){
        const batch=await Promise.all(items.slice(i,i+3).map(async course=>{
          const [docs,mastery]=await Promise.allSettled([getDocuments(course.id,controller.signal,activeToken),getMastery(course.id,controller.signal,activeToken)]);
          const stat=mastery.status==="fulfilled"?summarizeMastery(mastery.value):null;
          return [course.id,{documents:docs.status==="fulfilled"?docs.value.length:null,attempts:stat?.attempts??null,accuracy:stat?.accuracy??null}] as const;
        }));
        if(!valid())return;
        Object.assign(allMetrics,Object.fromEntries(batch));
        setMetrics({...allMetrics});
      }
      if(valid())courseSnapshot.write(owner,{courses:items,metrics:allMetrics});
    }catch{
      if(valid()){
        if(cached)setNotice("Showing recently loaded courses. Refresh failed; try again.");
        else setLoadError("Could not load your courses. Check your connection and try again.");
        setLoading(false);
      }
    }
  },[]);
  useEffect(()=>{
    if(demo)return;
    let active=true;
    function reset(){
      refreshAbort.current?.abort();courseSnapshot.clear();requestId.current++;accountId.current="";accountToken.current="";setCourses([]);setMetrics({});setUserId("");setEmail("");setRecent([]);setModal(null);setNotice("");setLoading(true);router.replace("/auth");
    }
    function init(id:string,address:string,token?:string){
      if(!active)return;
      if(accountId.current===id){if(token)accountToken.current=token;return;}
      if(accountId.current&&accountId.current!==id){refreshAbort.current?.abort();courseSnapshot.clear();requestId.current++;}
      accountId.current=id;accountToken.current=token??"";setUserId(id);setEmail(address);setCourses([]);setMetrics({});setModal(null);setNotice("");
      try{const value=JSON.parse(localStorage.getItem("campusai-recent:"+id)||"[]");setRecent(Array.isArray(value)?value.filter((v:unknown)=>typeof v==="string").slice(0,12):[]);}catch{setRecent([]);}
      void refresh(token);
    }
    const {data:{subscription}}=supabase.auth.onAuthStateChange((_event,session)=>{
      if(!active)return;
      // Do not await further Supabase calls in the auth callback.
      window.setTimeout(()=>{if(!active)return;if(!session)reset();else init(session.user.id,session.user.email??"",session.access_token);},0);
    });
    void supabase.auth.getSession().then(({data,error})=>{
      if(!active)return;
      if(error){setLoadError("Could not check your session. Please refresh.");setLoading(false);return;}
      if(!data.session)reset();else init(data.session.user.id,data.session.user.email??"",data.session.access_token);
    }).catch(()=>{if(active){setLoadError("Could not check your session. Please refresh.");setLoading(false);}});
    return ()=>{active=false;refreshAbort.current?.abort();accountId.current="";subscription.unsubscribe();};
  },[demo,refresh,router]);
  useEffect(()=>{
    if(!menu)return;
    const close=(e:MouseEvent)=>{if(!(e.target instanceof Element)||!e.target.closest("[data-course-menu]"))setMenu(null);};
    const escape=(e:KeyboardEvent)=>{if(e.key==="Escape")setMenu(null);};
    document.addEventListener("click",close);document.addEventListener("keydown",escape);
    return ()=>{document.removeEventListener("click",close);document.removeEventListener("keydown",escape);};
  },[menu]);

  const recentCourses=recent.map(id=>courses.find(c=>c.id===id)).filter((c):c is Course=>!!c);
  const visible: Course[]=filterCourses(section==="recent"?recentCourses:courses,query,section==="recent"?"recent":sort,recent);
  const metricsComplete=courses.every(c=>metrics[c.id]?.documents!=null);
  const attemptsComplete=courses.every(c=>metrics[c.id]?.attempts!=null);
  const totalDocs=courses.reduce((sum,c)=>sum+(metrics[c.id]?.documents??0),0);
  const totalAttempts=courses.reduce((sum,c)=>sum+(metrics[c.id]?.attempts??0),0);
  function remember(course:Course) {
    const next=recordRecent(recent,course.id);setRecent(next);
    if(!demo&&userId){try{localStorage.setItem("campusai-recent:"+userId,JSON.stringify(next));}catch{}}
    if(demo){if(course.id==="demo-1")router.push("/design-preview/course");else setDemoOpen(course);}
  }
  function openModal(next:Modal){setMenu(null);setModalError("");setModal(next);setNotice("");}
  async function save(name:string,code:string){
    if(!modal||savingRef.current)return;
    savingRef.current=true;setSaving(true);setModalError("");
    const initiatingAccount=accountId.current;
    try{
      if(modal.kind==="delete"){
        if(!demo)await removeCourse(modal.course.id);
        if(!demo&&initiatingAccount!==accountId.current)return;
        setCourses(old=>old.filter(c=>c.id!==modal.course.id));setNotice("Course deleted.");
      }else if(modal.kind==="edit"){
        const updated=demo?{...modal.course,name,code:code||null}:await updateCourse(modal.course.id,name,code);
        if(!demo&&initiatingAccount!==accountId.current)return;
        setCourses(old=>old.map(c=>c.id===updated.id?updated:c));setNotice("Course updated.");
      }else{
        const added=demo?{id:crypto.randomUUID(),user_id:"demo",name,code:code||null,created_at:new Date().toISOString()}:await createCourse(name,code);
        if(!demo&&initiatingAccount!==accountId.current)return;
        setCourses(old=>[added,...old]);setMetrics(old=>({...old,[added.id]:{documents:0,attempts:0,accuracy:null}}));setSection("all");setQuery("");setNotice("Course created.");
      }
      setModal(null);
      if(!demo){courseSnapshot.clear();void refresh();}
    }catch(e){setModalError(e instanceof Error?e.message:"Something went wrong. Please try again.");}
    finally{savingRef.current=false;setSaving(false);}
  }
  async function signOut(){
    const {error}=await supabase.auth.signOut();
    if(error){setNotice("Could not sign out. Please try again.");return;}
    courseSnapshot.clear();refreshAbort.current?.abort();router.replace("/auth");router.refresh();
  }
  function courseLink(course:Course, content:React.ReactNode, className:string){
    return demo?<button type="button" className={className} onClick={()=>remember(course)}>{content}</button>:<Link href={"/courses/"+encodeURIComponent(course.id)} className={className} onClick={()=>remember(course)}>{content}</Link>;
  }
  return <main className="workspace" data-design={demo?design:"index"}>
    <a className="workspace-skip" href="#courses">Skip to courses</a>
    <aside className="workspace-sidebar">
      <div className="workspace-brand"><CampusMark/><span>CampusAI</span></div>
      <div className="workspace-nav-heading">Workspace</div>
      <button className="workspace-nav-item" data-active={section==="all"} aria-pressed={section==="all"} onClick={()=>{setSection("all");setQuery("");}}><WorkspaceIcon name="home"/><span>My courses</span></button>
      <button className="workspace-nav-item" data-active={section==="recent"} aria-pressed={section==="recent"} onClick={()=>{setSection("recent");setQuery("");}}><WorkspaceIcon name="clock"/><span>Recently opened</span></button>
      <div className="flex items-center justify-between"><div className="workspace-nav-heading">Courses</div><button className="workspace-icon-button mt-2" aria-label="New course" onClick={()=>openModal({kind:"create"})}><WorkspaceIcon name="plus"/></button></div>
      {courses.slice(0,12).map(course=><div key={course.id}>{courseLink(course,<><WorkspaceIcon name="book"/><span>{course.code||course.name}</span></>,"workspace-nav-item")}</div>)}
      {!courses.length&&!loading&&!loadError&&<p className="px-3 py-2 text-xs text-[var(--muted)]">No courses yet</p>}
      <div className="workspace-sidebar-bottom"><ThemeToggle label/><div className="workspace-account"><div className="workspace-avatar">{email?email.slice(0,2).toUpperCase():"—"}</div><div className="workspace-account-info"><strong>{demo?"Preview account":"Your account"}</strong><small title={email}>{email||"Checking session…"}</small></div>{!demo&&<button onClick={signOut} className="workspace-icon-button" aria-label="Sign out" title="Sign out"><WorkspaceIcon name="logout"/></button>}</div></div>
    </aside>
    <div className="workspace-main">
      {demo&&<div className="design-switcher"><div className="design-switcher-intro"><strong>Design review</strong><span>Sample data only · choose a layout</span></div><div className="design-options" role="group" aria-label="Dashboard design">{designs.map(option=><button key={option.id} type="button" aria-pressed={design===option.id} onClick={()=>changeDesign(option.id)} title={option.description}>{option.name}</button>)}</div><div className="flex flex-wrap items-center gap-3"><Link href="/design-preview/course" className="design-real-link">Study screen <WorkspaceIcon name="arrow" width={13} height={13}/></Link><Link href="/" className="design-real-link">Real workspace <WorkspaceIcon name="arrow" width={13} height={13}/></Link></div></div>}
      <header className="workspace-topbar"><div className="workspace-mobile-brand"><CampusMark/>CampusAI</div>{demo&&design==="library"&&<nav className="library-nav" aria-label="Library navigation"><button data-active={section==="all"} aria-pressed={section==="all"} onClick={()=>{setSection("all");setQuery("");}}>My courses</button><button data-active={section==="recent"} aria-pressed={section==="recent"} onClick={()=>{setSection("recent");setQuery("");}}>Recent</button></nav>}<span className="workspace-breadcrumb">Workspace <span className="mx-2">/</span> <strong>{section==="all"?"My courses":"Recently opened"}</strong></span><div className="workspace-topbar-right"><Link href="/engineering-lab" className="lab-link">Engineering Lab</Link><ThemeToggle/>{!demo&&<button onClick={signOut} className="workspace-icon-button workspace-mobile-signout" aria-label="Sign out"><WorkspaceIcon name="logout"/></button>}</div></header>
      <nav className="workspace-mobile-nav" aria-label="Workspace"><button className="workspace-nav-item" data-active={section==="all"} aria-pressed={section==="all"} onClick={()=>{setSection("all");setQuery("");}}><WorkspaceIcon name="home"/>My courses</button><button className="workspace-nav-item" data-active={section==="recent"} aria-pressed={section==="recent"} onClick={()=>{setSection("recent");setQuery("");}}><WorkspaceIcon name="clock"/>Recent</button></nav>
      <div className="workspace-content" id="courses" tabIndex={-1}>
       {!demo&&<ConnectionNotice/>}
        <div className="workspace-heading"><div><div className="workspace-kicker">{demo&&design==="scholar"?"Study workspace":demo&&design==="library"?"Your study library":design==="index"?"Workspace / Courses":"Personal workspace"}</div><h1 className="workspace-title">{section==="all"?"My courses":"Recently opened"}</h1><p className="workspace-description">{section==="all"?"Keep your course materials, questions and practice in one place.":"Pick up where you left off on this device."}</p></div><button className="workspace-primary" disabled={!demo&&!userId} onClick={()=>openModal({kind:"create"})}><WorkspaceIcon name="plus"/>New course</button></div>
        {section==="all"&&!(demo&&design==="scholar")&&<section className="workspace-summary" aria-label="Study overview">
          <div className="workspace-stat"><div className="workspace-stat-label"><WorkspaceIcon name="book"/>Courses</div><div className="workspace-stat-value">{loading?"—":courses.length}</div><div className="workspace-stat-note">In your workspace</div></div>
          <div className="workspace-stat"><div className="workspace-stat-label"><WorkspaceIcon name="file"/>Documents</div><div className="workspace-stat-value">{loading||!metricsComplete?"—":totalDocs}</div><div className="workspace-stat-note">{!loading&&!metricsComplete?"Not all counts available":"Uploaded materials"}</div></div>
          <div className="workspace-stat"><div className="workspace-stat-label"><WorkspaceIcon name="chart"/>Questions answered</div><div className="workspace-stat-value">{loading||!attemptsComplete?"—":totalAttempts}</div><div className="workspace-stat-note">{!loading&&!attemptsComplete?"Not all results available":"Across your quizzes"}</div></div>
        </section>}
        {notice&&<p role="status" className="mb-3 text-sm text-[var(--accent)]">{notice}</p>}
        {demo&&design==="library"&&section==="all"&&recentCourses.length>0&&<section className="library-resume" aria-label="Continue studying"><div><span className="library-resume-kicker">Last opened</span><h2>{recentCourses[0].name}</h2><p>{recentCourses[0].code||"Course"} · Continue your study session</p></div>{courseLink(recentCourses[0],<>Open course <WorkspaceIcon name="arrow"/></>,"workspace-secondary")}</section>}
        {demo&&design==="scholar"&&section==="all"&&recentCourses.length>0&&<section className="scholar-resume" aria-label="Continue studying"><h2>Continue studying</h2><div className="scholar-resume-list">{recentCourses.slice(0,2).map(course=><div key={course.id} className="scholar-resume-row"><div className="scholar-book" aria-hidden="true"><WorkspaceIcon name="book"/></div><div className="scholar-resume-text"><h3>{course.name}</h3><p>{course.code||"Course"}{metrics[course.id]?.documents!=null? " · "+metrics[course.id].documents+" documents":""}</p></div>{courseLink(course,<>Resume <WorkspaceIcon name="arrow" width={16} height={16}/></>,"scholar-resume-link")}</div>)}</div></section>}
        <section aria-label="Course library">
          <div className="flex items-center justify-between gap-3"><h2 className="workspace-section-title">{section==="all"?"Course library":"Recent courses"}<span className="workspace-count">{loading?"":visible.length}</span></h2>{!demo&&<button title="Refresh courses" aria-label="Refresh courses" className="workspace-icon-button" onClick={()=>void refresh()} disabled={loading||!userId}><WorkspaceIcon name="refresh"/></button>}</div>
          <div className="workspace-controls"><label className="workspace-search"><WorkspaceIcon name="search"/><input aria-label="Search courses" placeholder="Search courses…" value={query} onChange={e=>setQuery(e.target.value)}/>{query&&<button type="button" aria-label="Clear search" onClick={()=>setQuery("")}><WorkspaceIcon name="close" width={15} height={15}/></button>}</label>{section==="all"&&<select className="workspace-select" aria-label="Sort courses" value={sort} onChange={e=>setSort(e.target.value)}><option value="newest">Newest first</option><option value="name">Name A–Z</option><option value="recent">Recently opened</option></select>}<div className="workspace-view"><button className="workspace-icon-button" aria-label="Grid view" aria-pressed={view==="grid"} onClick={()=>setView("grid")}><WorkspaceIcon name="grid"/></button><button className="workspace-icon-button" aria-label="List view" aria-pressed={view==="list"} onClick={()=>setView("list")}><WorkspaceIcon name="list"/></button></div></div>
          {loadError?<div className="workspace-empty" role="alert"><WorkspaceIcon name="refresh" width={28} height={28}/><strong>Could not load courses</strong><p>{loadError}</p><button className="workspace-secondary" onClick={()=>userId?void refresh():window.location.reload()}>Try again</button></div>:loading?<div role="status" aria-label="Loading your courses" className="workspace-courses" data-view={view}>{[0,1,2].map(i=><div key={i} className="course-tile animate-pulse" aria-hidden="true"><div className="h-4 w-20 rounded bg-[var(--subtle)]"/><div className="h-5 w-2/3 rounded bg-[var(--subtle)]"/><div className="h-3 w-32 rounded bg-[var(--subtle)]"/></div>)}</div>:visible.length===0?<div className="workspace-empty"><WorkspaceIcon name={query?"search":"book"} width={30} height={30}/><strong>{query?"No matching courses":section==="recent"?"No recently opened courses":"Create your first course"}</strong><p>{query?"Try a different course name or code.":section==="recent"?"Courses you open will appear here.":"Add a course, upload your lecture notes, and start studying from your own materials."}</p><button className="workspace-secondary" onClick={()=>query?setQuery(""):section==="recent"?setSection("all"):openModal({kind:"create"})}>{query?"Clear search":section==="recent"?"View all courses":"New course"}</button></div>:<div className="workspace-courses" data-view={view}>
          {visible.map(course=>{const stat=metrics[course.id];return <article className="course-tile" data-tone={courseColor(course.id)} key={course.id}><div className="course-tile-top"><div className="course-symbol" data-color={courseColor(course.id)}><WorkspaceIcon name="book" width={20} height={20}/></div><div data-course-menu><button type="button" className="workspace-icon-button" aria-label={"Options for "+course.name} aria-expanded={menu===course.id} onClick={()=>setMenu(old=>old===course.id?null:course.id)}><WorkspaceIcon name="more"/></button>{menu===course.id&&<div className="course-menu"><button onClick={()=>openModal({kind:"edit",course})}><WorkspaceIcon name="edit"/>Edit course</button><button onClick={()=>openModal({kind:"delete",course})}><WorkspaceIcon name="trash"/>Delete course</button></div>}</div></div>{courseLink(course,<><span className="course-code">{course.code||"Course"}</span><h3 className="course-name">{course.name}</h3></>,"course-title-link")}<div className="course-meta"><span><WorkspaceIcon name="file"/>{stat?.documents==null?"— documents":stat.documents+" "+(stat.documents===1?"document":"documents")}</span>{stat?.accuracy!=null&&<span className="course-accuracy" title="Quiz answer accuracy">{stat.accuracy}% quiz accuracy{(design==="index"||design==="scholar")&&<span className="index-meter" aria-hidden="true"><i style={{width:stat.accuracy+"%"}}/></span>}</span>}{courseLink(course,<>Open <WorkspaceIcon name="arrow" width={15} height={15}/></>,"course-open")}</div></article>})}
          </div>}
        </section>
        <div className="workspace-help"><WorkspaceIcon name="book" width={16} height={16}/>Study material stays organized by course. Open a course to upload files, ask questions or practice.</div>
      </div>
    </div>
    {modal&&<CourseDialog key={modal.kind+(modal.kind==="create"?"":modal.course.id)} modal={modal} busy={saving} error={modalError} close={()=>setModal(null)} submit={(name,code)=>void save(name,code)}/>}
    {demoOpen&&<div className="fixed inset-0 z-20 grid place-items-center bg-black/35 p-4" role="presentation"><section role="dialog" aria-modal="true" aria-label="Sample course" className="w-full max-w-sm rounded-lg border border-[var(--border)] bg-[var(--panel)] p-6"><h2 className="text-xl font-semibold">{demoOpen.name}</h2><p className="mt-2 text-sm text-[var(--muted)]">This is a sample course. Open Data Structures & Algorithms or the Study screen link to try the sample study workspace. Your real courses have their own documents and study data.</p><button autoFocus className="workspace-primary mt-5" onClick={()=>setDemoOpen(null)}>Back to preview</button></section></div>}
  </main>;
}
