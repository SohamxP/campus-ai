// Single-account, bounded-age in-memory snapshot. No localStorage or document content.
export function createCourseSnapshot(ttl=60000,clock=Date.now){
  let entry=null;
  return {
    read(owner){
      if(!entry||entry.owner!==owner||entry.expires<=clock()){entry=null;return null;}
      return entry.value;
    },
    readCourse(owner,courseId){
      const current=this.read(owner);
      return current?.courses.find(c=>c.id===courseId&&c.user_id===owner)??null;
    },
    write(owner,value){
      if(!owner||value.courses.some(c=>c.user_id!==owner))throw new Error("Course ownership mismatch.");
      entry={owner,value,expires:clock()+ttl};
    },
    clear(){entry=null;}
  };
}
export const courseSnapshot=createCourseSnapshot();
