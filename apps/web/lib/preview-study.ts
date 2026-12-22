// Fictional, local-only fixtures for the non-production design review.
import type { Course, DocumentItem, Flashcard, QuizQuestion, MasteryItem, Source, QuizAnswerResult } from "./api";
export const previewCourse: Course = {id:"demo-1",user_id:"demo",name:"Data Structures & Algorithms",code:"CSE 3318",created_at:"2026-11-24T12:00:00Z"};
export const previewDocuments: DocumentItem[] = [
  {id:"sample-1",course_id:"demo-1",filename:"01 — Arrays and linked lists.pdf",page_count:18,status:"ready",created_at:"2026-11-24T12:00:00Z"},
  {id:"sample-2",course_id:"demo-1",filename:"02 — Stacks and queues.pdf",page_count:12,status:"ready",created_at:"2026-11-24T12:00:00Z"},
  {id:"sample-3",course_id:"demo-1",filename:"03 — Graph traversal.pdf",page_count:24,status:"ready",created_at:"2026-11-24T12:00:00Z"},
  {id:"sample-4",course_id:"demo-1",filename:"04 — Sorting algorithms.pdf",page_count:20,status:"ready",created_at:"2026-11-24T12:00:00Z"},
  {id:"sample-5",course_id:"demo-1",filename:"05 — Dynamic programming.pdf",page_count:16,status:"ready",created_at:"2026-11-24T12:00:00Z"},
];
export const previewPrompt = "When should I use BFS instead of DFS?";
export const previewAnswer = "Use breadth-first search (BFS) when you need the shortest path in an unweighted graph. BFS explores nodes in increasing distance from the source using a queue. [Source 1]\n\nDepth-first search (DFS) explores a branch before backtracking. It is useful for cycle detection, topological sorting and exploring connected components, but does not generally guarantee the shortest path.\n\nBoth traversals take O(V + E) time with adjacency lists.";
export const previewPassage = "A breadth-first traversal visits vertices one level at a time. In an unweighted graph, the first visit to a vertex therefore follows a path with the fewest edges. A FIFO queue keeps the frontier in level order.";
export const previewSources: Source[] = [{chunk_id:"sample-chunk",document_id:"sample-3",filename:previewDocuments[2].filename,page_number:7,rrf_score:0,reranker_score:0}];
export const previewCards: Flashcard[] = [
 {id:"card1",front:"What makes BFS find the shortest path in an unweighted graph?",back:"It processes vertices in order of increasing distance from the source.",topic:"Graph traversal",source_page:7},
 {id:"card2",front:"What data structure implements BFS?",back:"A FIFO queue.",topic:"Graph traversal",source_page:6},
 {id:"card3",front:"What is the time complexity of traversing an adjacency list?",back:"O(V + E), where V is the vertex count and E is the edge count.",topic:"Graph traversal",source_page:9},
 {id:"card4",front:"What does a stack's LIFO property mean?",back:"The last item pushed is the first item popped.",topic:"Stacks",source_page:3},
 {id:"card5",front:"When is dynamic programming useful?",back:"When subproblems overlap and optimal solutions can be built from their solutions.",topic:"Dynamic programming",source_page:4},
];
export const previewQuestions: QuizQuestion[] = [
 {id:"q1",question:"Which structure does breadth-first search use?",options:["Stack","Queue","Min heap","Hash map"],explanation:"A FIFO queue processes vertices in increasing distance.",topic:"Graph traversal",source_page:6},
 {id:"q2",question:"What is the worst-case time complexity of merge sort?",options:["O(n)","O(log n)","O(n log n)","O(n²)"],explanation:"There are logarithmically many levels, each requiring linear merging work.",topic:"Sorting",source_page:8},
 {id:"q3",question:"Which operation removes the most recently added item from a stack?",options:["Enqueue","Peek","Pop","Search"],explanation:"Pop removes the top item under the LIFO discipline.",topic:"Stacks",source_page:3},
 {id:"q4",question:"Which approach caches overlapping subproblems?",options:["Linear search","Dynamic programming","Selection sort","Plain recursion without memoization"],explanation:"Dynamic programming stores solutions to avoid recomputation.",topic:"Dynamic programming",source_page:4},
 {id:"q5",question:"What is the complexity of accessing an array element by index?",options:["O(1)","O(n)","O(n log n)","O(n²)"],explanation:"The address can be computed directly from the index.",topic:"Arrays",source_page:2},
];
const correctOptions: Record<string,string> = {q1:"Queue",q2:"O(n log n)",q3:"Pop",q4:"Dynamic programming",q5:"O(1)"};
export function previewGrade(question:QuizQuestion,selected:string):QuizAnswerResult {const correct=correctOptions[question.id];return {is_correct:selected===correct,correct_answer:correct,explanation:question.explanation??"",topic:question.topic};}
export const previewMastery: MasteryItem[] = [{topic:"Graph traversal",attempts:5,correct:4,mastery_score:.8},{topic:"Sorting",attempts:4,correct:3,mastery_score:.75},{topic:"Stacks",attempts:3,correct:3,mastery_score:1}];
