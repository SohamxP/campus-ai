import { notFound } from "next/navigation";
import CourseDashboard from "@/components/CourseDashboard";

export const dynamic = "force-dynamic";
export default function DesignPreview() {
  if (process.env.VERCEL_ENV !== "preview" && process.env.NODE_ENV !== "development") notFound();
  return <CourseDashboard demo/>;
}
