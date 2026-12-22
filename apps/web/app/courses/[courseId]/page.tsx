"use client";
import { useParams } from "next/navigation";
import IndexCourseWorkspace from "@/components/IndexCourseWorkspace";
export default function CoursePage() {
  const {courseId} = useParams<{courseId:string}>();
  return <IndexCourseWorkspace key={courseId} courseId={courseId}/>;
}
