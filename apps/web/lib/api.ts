import { supabase } from "@/lib/supabase";
import { readSse } from "./stream-events.mjs";

const API_URL = process.env.NEXT_PUBLIC_CAMPUS_PREVIEW === "true"
  ? "/preview-api"
  : process.env.NEXT_PUBLIC_AI_API_URL || "http://127.0.0.1:8001";

async function authHeaders(accessToken?: string): Promise<Record<string, string>> {
  if (accessToken) {
    return {
      Authorization: `Bearer ${accessToken}`,
    };
  }

  const {
    data: { session },
  } = await supabase.auth.getSession();

  if (!session?.access_token) {
    return {};
  }

  return {
    Authorization: `Bearer ${session.access_token}`,
  };
}

async function studyError(response: Response, fallback: string): Promise<never> {
  let detail: unknown;
  try { detail = (await response.json()).detail; } catch {}
  if ([400,401,404,409,429,502,503].includes(response.status) && typeof detail === "string" && detail.length <= 300) throw new Error(detail);
  throw new Error(fallback + " (HTTP " + response.status + ").");
}

export type Course = {
  id: string;
  user_id: string;
  name: string;
  code: string | null;
  created_at: string;
};

export type DocumentItem = {
  id: string;
  course_id: string;
  filename: string;
  page_count: number;
  status: string;
  created_at: string;
};

export type Source = {
  chunk_id: string;
  document_id: string;
  filename: string;
  page_number: number;
  rrf_score: number;
  reranker_score: number;
};

export async function createCourse(
  name: string,
  code: string,
): Promise<Course> {
  const headers = await authHeaders();

  const response = await fetch(`${API_URL}/courses`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
      ...headers,
    },
    body: JSON.stringify({
      name,
      code: code || null,
    }),
  });

  if (!response.ok) {
    throw new Error("Failed to create course");
  }

  return response.json();
}

export async function listCourses(signal?: AbortSignal, accessToken?: string): Promise<Course[]> {
  const response = await fetch(`${API_URL}/courses`, { cache: "no-store", signal, headers: await authHeaders(accessToken) });
  if (!response.ok) throw new Error("Could not load your courses.");
  const data = await response.json();
  return data.courses;
}

export async function updateCourse(courseId: string, name: string, code: string): Promise<Course> {
  const response = await fetch(`${API_URL}/courses/${encodeURIComponent(courseId)}`, {
    method: "PATCH", headers: { "Content-Type": "application/json", ...await authHeaders() },
    body: JSON.stringify({ name, code: code || null }),
  });
  if (response.status === 405) throw new Error("Course editing requires the updated backend. It is not deployed yet.");
  if (!response.ok) throw new Error("Could not save course changes.");
  return response.json();
}

export async function removeCourse(courseId: string): Promise<void> {
  const response = await fetch(`${API_URL}/courses/${encodeURIComponent(courseId)}`, {method: "DELETE", headers: await authHeaders()});
  if (!response.ok) throw new Error("Could not delete this course.");
}

export async function getCourse(
  courseId: string,
  signal?: AbortSignal,
  accessToken?: string,
): Promise<Course> {
  const headers = await authHeaders(accessToken);

  const response = await fetch(
    `${API_URL}/courses/${courseId}`,
    {
      cache: "no-store",
      signal,
      headers,
    },
  );

  if (!response.ok) {
    throw new Error("Failed to load course");
  }

  return response.json();
}

export async function getDocuments(
  courseId: string,
  signal?: AbortSignal,
  accessToken?: string,
): Promise<DocumentItem[]> {
  const headers = await authHeaders(accessToken);

  const response = await fetch(
    `${API_URL}/courses/${courseId}/documents`,
    {
      cache: "no-store",
      signal,
      headers,
    },
  );

  if (!response.ok) {
    throw new Error("Failed to load documents");
  }

  const data = await response.json();

  return data.documents;
}

export async function uploadDocument(
  courseId: string,
  file: File,
) {
  const formData = new FormData();
  formData.append("file", file);

  const headers = await authHeaders();

  const response = await fetch(
    `${API_URL}/courses/${courseId}/documents`,
    {
      method: "POST",
      headers,
      body: formData,
    },
  );

  if (!response.ok) {
    throw new Error("Failed to upload document");
  }

  return response.json();
}

export async function deleteDocument(
  documentId: string,
): Promise<void> {
  const headers = await authHeaders();

  const response = await fetch(
    `${API_URL}/documents/${documentId}`,
    {
      method: "DELETE",
      headers,
    },
  );

  if (!response.ok) {
    throw new Error("Failed to delete document");
  }
}

export async function askCampusAI(
  courseId: string,
  question: string,
): Promise<{
  question: string;
  answer: string;
  sources: Source[];
}> {
  const headers = await authHeaders();

  const response = await fetch(
    `${API_URL}/query/answer`,
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        ...headers,
      },
      body: JSON.stringify({
        course_id: courseId,
        question,
        limit: 5,
      }),
    },
  );

  if (!response.ok) {
    return studyError(response, "Failed to generate answer");
  }

  return response.json();
}

export type Flashcard = {
  id?: string;
  front: string;
  back: string;
  topic: string;
  source_page: number;
};

export type QuizQuestion = {
  id: string;
  question: string;
  options: string[];
  explanation?: string;
  topic: string;
  source_page: number;
};

export type QuizAnswerResult = {
  is_correct: boolean;
  correct_answer: string;
  explanation: string;
  topic: string;
};

export type MasteryItem = {
  topic: string;
  attempts: number;
  correct: number;
  mastery_score: number;
};

export async function generateFlashcards(
  courseId: string,
  count = 5,
): Promise<Flashcard[]> {
  const headers = await authHeaders();

  const response = await fetch(
    `${API_URL}/courses/${courseId}/flashcards/generate`,
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        ...headers,
      },
      body: JSON.stringify({ count }),
    },
  );

  if (!response.ok) {
    return studyError(response, "Failed to generate flashcards");
  }

  const data = await response.json();
  return data.flashcards;
}

export async function getFlashcards(
  courseId: string,
): Promise<Flashcard[]> {
  const headers = await authHeaders();

  const response = await fetch(
    `${API_URL}/courses/${courseId}/flashcards`,
    {
      headers,
    },
  );

  if (!response.ok) {
    return studyError(response, "Failed to load flashcards");
  }

  const data = await response.json();
  return data.flashcards;
}

export async function generateQuiz(
  courseId: string,
  count = 5,
): Promise<QuizQuestion[]> {
  const headers = await authHeaders();

  const response = await fetch(
    `${API_URL}/courses/${courseId}/quiz/generate`,
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        ...headers,
      },
      body: JSON.stringify({ count }),
    },
  );

  if (!response.ok) {
    return studyError(response, "Failed to generate quiz");
  }

  const data = await response.json();
  return data.questions;
}

export async function getQuiz(
  courseId: string,
): Promise<QuizQuestion[]> {
  const headers = await authHeaders();

  const response = await fetch(
    `${API_URL}/courses/${courseId}/quiz`,
    {
      headers,
    },
  );

  if (!response.ok) {
    return studyError(response, "Failed to load quiz");
  }

  const data = await response.json();
  return data.questions;
}

export async function submitQuizAnswer(
  questionId: string,
  selectedAnswer: string,
): Promise<QuizAnswerResult> {
  const headers = await authHeaders();

  const response = await fetch(
    `${API_URL}/quiz/${questionId}/answer`,
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        ...headers,
      },
      body: JSON.stringify({
        selected_answer: selectedAnswer,
      }),
    },
  );

  if (!response.ok) {
    return studyError(response, "Failed to submit quiz answer");
  }

  return response.json();
}

export async function getMastery(
  courseId: string,
  signal?: AbortSignal,
  accessToken?: string,
): Promise<MasteryItem[]> {
  const headers = await authHeaders(accessToken);

  const response = await fetch(
    `${API_URL}/courses/${courseId}/mastery`,
    {
      signal,
      headers,
    },
  );

  if (!response.ok) {
    return studyError(response, "Failed to load mastery data");
  }

  const data = await response.json();
  return data.mastery;
}


export type AdaptiveFocus = { topic: string; count: number; difficulty: "fundamentals" | "conceptual" | "application" };
export type AdaptivePlan = { focus: AdaptiveFocus[]; general_count: number };
export type TopicRecommendation = {
  topic: string; distinct_questions: number; estimated_mastery: number;
  level: "insufficient_evidence" | "needs_practice" | "developing" | "strong";
  difficulty: string; review_due: boolean; review_in_days: number; priority: number;
};
export type StudyPlan = { topics: TopicRecommendation[]; next_quiz: AdaptivePlan };

export async function getStudyPlan(courseId: string): Promise<StudyPlan> {
  const response = await fetch(`${API_URL}/courses/${encodeURIComponent(courseId)}/study-plan`, {
    cache: "no-store", headers: await authHeaders(),
  });
  if (!response.ok) return studyError(response, "Could not load personalized study plan");
  return response.json();
}

export async function generateAdaptiveQuiz(courseId: string, count = 5): Promise<{
  questions: QuizQuestion[]; plan: AdaptivePlan; personalized: boolean;
}> {
  const response = await fetch(`${API_URL}/courses/${encodeURIComponent(courseId)}/quiz/adaptive`, {
    method: "POST", headers: { "Content-Type": "application/json", ...await authHeaders() },
    body: JSON.stringify({ count }),
  });
  if (!response.ok) return studyError(response, "Adaptive quiz generation failed");
  return response.json();
}


export type ReviewRating = "again" | "hard" | "good" | "easy";
export type DueFlashcard = Flashcard & { id: string; due_at: string | null; version: number };
export type ReviewState = { due_at: string; interval_minutes: number; version: number; last_rating: ReviewRating };
export async function getDueFlashcards(courseId: string): Promise<{ cards: DueFlashcard[]; due_count: number }> {
  const response = await fetch(`${API_URL}/courses/${encodeURIComponent(courseId)}/flashcards/due`, {
    cache: "no-store", headers: await authHeaders(),
  });
  if (!response.ok) return studyError(response, "Could not load due flashcards");
  return response.json();
}
export async function rateFlashcard(courseId: string, card: DueFlashcard, rating: ReviewRating, requestId: string): Promise<ReviewState> {
  const response = await fetch(`${API_URL}/courses/${encodeURIComponent(courseId)}/flashcards/${encodeURIComponent(card.id)}/review`, {
    method: "POST", headers: {"Content-Type":"application/json", ...await authHeaders()},
    body: JSON.stringify({rating, expected_version:card.version, request_id:requestId}),
  });
  if (!response.ok) return studyError(response, "Could not save review");
  return response.json();
}


export type ConversationTurn = {question:string; answer:string; mode:"standalone"|"followup"};
export type SavedChat = {id:string;title:string;revision:number;updated_at:string};
export type AnswerBlock = {kind:"paragraph"|"heading"|"bullet"|"step"|"code"|"background";text:string};
export type SourceExcerpt = {chunk_id:string;document_id:string;filename:string;page_number:number;excerpt:string};
export type ConversationReply = {blocks?:AnswerBlock[];question:string;answer:string;sources:Source[];context_mode:"standalone"|"followup";context_turns:number;citation_status?:"invalid_markers"|"references_valid"|"no_citations";cited_source_numbers?:number[];conversation?:SavedChat};
export async function askConversation(courseId:string, question:string, history:ConversationTurn[], mode:"auto"|"standalone"|"followup", ownerId:string, saved?:SavedChat, signal?:AbortSignal):Promise<ConversationReply> {
  const {data:{session}}=await supabase.auth.getSession();
  if(!session||session.user.id!==ownerId) throw new Error("Your session changed. Sign in again.");
  const response=await fetch(`${API_URL}/query/conversation`,{
    method:"POST",signal,headers:{"Content-Type":"application/json",Authorization:`Bearer ${session.access_token}`},
    body:JSON.stringify({course_id:courseId,question,limit:5,mode,...(saved?{conversation_id:saved.id,expected_revision:saved.revision}:{history:history.slice(-3).map(turn=>({
      question:turn.question.slice(0,2000),answer:turn.answer.slice(0,1500),mode:turn.mode,
    }))})}),
  });
  if(!response.ok)return studyError(response,"Could not generate conversation answer");
  return response.json();
}


async function savedChatRequest<T>(courseId:string,ownerId:string,method:string,id?:string):Promise<T> {
  const {data:{session}}=await supabase.auth.getSession();
  if(!session||session.user.id!==ownerId)throw new Error("Your session changed. Sign in again.");
  const response=await fetch(`${API_URL}/query/courses/${encodeURIComponent(courseId)}/conversations${id?"/"+encodeURIComponent(id):""}`,{
    method,cache:"no-store",headers:{Authorization:`Bearer ${session.access_token}`},
  });
  if(!response.ok)return studyError(response,"Saved conversations unavailable");
  return response.json();
}
export const listSavedChats=(courseId:string,ownerId:string)=>savedChatRequest<{conversations:SavedChat[]}>(courseId,ownerId,"GET");
export const createSavedChat=(courseId:string,ownerId:string)=>savedChatRequest<SavedChat>(courseId,ownerId,"POST");
export const loadSavedChat=(courseId:string,ownerId:string,id:string)=>savedChatRequest<SavedChat&{turns:ConversationReply[]}>(courseId,ownerId,"GET",id);
export const deleteSavedChat=(courseId:string,ownerId:string,id:string)=>savedChatRequest<{deleted:boolean}>(courseId,ownerId,"DELETE",id);


export async function streamConversation(courseId:string,question:string,history:ConversationTurn[],mode:"auto"|"standalone"|"followup",ownerId:string,saved:SavedChat|undefined,signal:AbortSignal,onDelta:(text:string)=>void,onStatus:(stage:string)=>void):Promise<ConversationReply>{
  const {data:{session}}=await supabase.auth.getSession();
  if(!session||session.user.id!==ownerId)throw new Error("Your session changed. Sign in again.");
  const response=await fetch(`${API_URL}/query/conversation/stream`,{
    method:"POST",signal,cache:"no-store",headers:{"Content-Type":"application/json",Authorization:`Bearer ${session.access_token}`,Accept:"text/event-stream"},
    body:JSON.stringify({course_id:courseId,question,limit:5,mode,...(saved?{conversation_id:saved.id,expected_revision:saved.revision}:{history:history.slice(-3).map(t=>({question:t.question.slice(0,2000),answer:t.answer.slice(0,1500),mode:t.mode}))})})
  });
  // Only a missing endpoint on an older backend permits fallback. Never retry after generation starts.
  if(response.status===404||response.status===405){
    if(signal.aborted)throw new DOMException("Aborted","AbortError");
    // Avoid treating a real course-not-found response as an unavailable route.
    if(response.status===404){const body=await response.clone().json().catch(()=>null);if(body?.detail!=="Not Found")return studyError(response,"Course not found");}
    return askConversation(courseId,question,history,mode,ownerId,saved,signal);
  }
  if(!response.ok)return studyError(response,"Could not start answer");
  if(!response.body||!response.headers.get("content-type")?.includes("text/event-stream"))throw new Error("Streaming response unavailable.");
  let result:ConversationReply|undefined;
  await readSse(response.body,(kind,data)=>{
    if(kind==="status"&&typeof data.stage==="string")onStatus(data.stage);
    if(kind==="delta"&&typeof data.text==="string")onDelta(data.text);
    if(kind==="error")throw new Error(typeof data.message==="string"?data.message:"Answer interrupted.");
    if(kind==="complete"){
      if(typeof data.answer!=="string"||!Array.isArray(data.sources))throw new Error("Invalid completed answer.");
      result=data as unknown as ConversationReply;
    }
  });
  if(!result)throw new Error("Answer interrupted before completion.");
  return result;
}

export async function getSourceExcerpt(courseId:string,chunkId:string,ownerId:string,signal:AbortSignal):Promise<SourceExcerpt>{
  const {data:{session}}=await supabase.auth.getSession();
  if(!session||session.user.id!==ownerId)throw new Error("Your session changed.");
  const response=await fetch(`${API_URL}/query/courses/${encodeURIComponent(courseId)}/sources/${encodeURIComponent(chunkId)}`,{
    signal,cache:"no-store",headers:{Authorization:`Bearer ${session.access_token}`}
  });
  if(!response.ok)return studyError(response,"Source unavailable");
  return response.json();
}


export type CourseMetrics={documents:number|null;attempts:number|null;accuracy:number|null};
export type CourseOverview={courses:Course[];metrics:Record<string,CourseMetrics>};

// An older deployed backend does not have these routes. Only its exact route-not-found
// response permits compatibility fallback, never a failed auth or dependency request.
async function routeMissing(response:Response){
  if(response.status!==404)return false;
  const data=await response.clone().json().catch(()=>null);
  return data?.detail==="Not Found";
}

async function ownedHeaders(ownerId:string, accessToken?:string){
  if(accessToken)return {Authorization:`Bearer ${accessToken}`};
  const {data:{session}}=await supabase.auth.getSession();
  if(!session||session.user.id!==ownerId)throw new Error("Your session changed. Sign in again.");
  return {Authorization:`Bearer ${session.access_token}`};
}

export async function getCourseOverview(ownerId:string,signal?:AbortSignal,accessToken?:string):Promise<CourseOverview|null>{
  const response=await fetch(`${API_URL}/courses/dashboard/overview`,{cache:"no-store",signal,headers:await ownedHeaders(ownerId,accessToken)});
  if(await routeMissing(response))return null;
  if(!response.ok)return studyError(response,"Could not load courses");
  const result:CourseOverview=await response.json();
  if(result.courses.some(course=>course.user_id!==ownerId))throw new Error("Course ownership mismatch.");
  return result;
}

export async function getCourseWorkspace(courseId:string,ownerId:string,signal?:AbortSignal,accessToken?:string):Promise<{course:Course;documents:DocumentItem[]}>{
  const response=await fetch(`${API_URL}/courses/${encodeURIComponent(courseId)}/workspace`,{cache:"no-store",signal,headers:await ownedHeaders(ownerId,accessToken)});
  if(await routeMissing(response)){
    const token=accessToken||(await supabase.auth.getSession()).data.session?.access_token;
    const [course,documents]=await Promise.all([getCourse(courseId,signal,token),getDocuments(courseId,signal,token)]);
    if(course.user_id!==ownerId||course.id!==courseId)throw new Error("Course ownership mismatch.");
    return {course,documents};
  }
  if(!response.ok)return studyError(response,"Could not load course");
  const result:{course:Course;documents:DocumentItem[]}=await response.json();
  if(result.course.user_id!==ownerId||result.course.id!==courseId||result.documents.some(d=>d.course_id!==courseId))throw new Error("Course ownership mismatch.");
  return result;
}
