import type {Course, CourseOverview} from "./api";
type Snapshot={read(owner:string):CourseOverview|null;readCourse(owner:string,courseId:string):Course|null;write(owner:string,value:CourseOverview):void;clear():void};
export function createCourseSnapshot(ttl?:number,clock?:()=>number):Snapshot;
export const courseSnapshot:Snapshot;
