import { notFound } from "next/navigation";
import IndexCourseWorkspace from "@/components/IndexCourseWorkspace";
export const dynamic = "force-dynamic";
export default function CoursePreview() {
  if (process.env.VERCEL_ENV !== "preview" && process.env.NODE_ENV !== "development") notFound();
  return <IndexCourseWorkspace courseId="demo-1" demo/>;
}
