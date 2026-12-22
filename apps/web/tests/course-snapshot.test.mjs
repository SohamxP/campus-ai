import test from "node:test";
import assert from "node:assert/strict";
import {createCourseSnapshot} from "../lib/course-snapshot.mjs";
const value={courses:[{id:"a",user_id:"alice"}],metrics:{}};
test("snapshot bounded by time and account",()=>{
  let now=0;const cache=createCourseSnapshot(60,()=>now);
  cache.write("alice",value);assert.deepEqual(cache.read("alice"),value);
  now=60;assert.equal(cache.read("alice"),null);
  cache.write("alice",value);assert.equal(cache.read("bob"),null);
  assert.equal(cache.read("alice"),null);
});
test("snapshot rejects mismatched data and clears on mutation",()=>{
  const cache=createCourseSnapshot();
  assert.throws(()=>cache.write("bob",value),/ownership/);
  cache.write("alice",value);
  assert.deepEqual(cache.readCourse("alice","a"),value.courses[0]);
  assert.equal(cache.readCourse("alice","missing"),null);
  assert.equal(cache.readCourse("bob","a"),null);
  cache.clear();assert.equal(cache.read("alice"),null);
});
