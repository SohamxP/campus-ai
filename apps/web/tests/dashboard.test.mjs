import test from "node:test";
import assert from "node:assert/strict";
import {filterCourses,recordRecent,validateCourse,summarizeMastery} from "../lib/dashboard.mjs";
const courses = [{id:"a",name:"Data Structures",code:"CSE 3318",created_at:"2026-01-01"},{id:"b",name:"Calculus",code:null,created_at:"2026-02-01"}];
test("search matches names and codes without changing source",()=>{assert.deepEqual(filterCourses(courses," cse ").map(c=>c.id),["a"]);assert.deepEqual(filterCourses(courses,"").map(c=>c.id),["b","a"]);assert.equal(courses[0].id,"a")});
test("sort by name and recency",()=>{assert.deepEqual(filterCourses(courses,"","name").map(c=>c.id),["b","a"]);assert.deepEqual(filterCourses(courses,"","recent",["a"]).map(c=>c.id),["a","b"])});
test("recent is deduplicated and bounded",()=>{assert.deepEqual(recordRecent(["a","b"],"b"),["b","a"]);assert.equal(recordRecent(Array.from({length:20},(_,i)=>String(i)),"new").length,12)});
test("validate course names and codes",()=>{assert.ok(validateCourse("  ",""));assert.ok(validateCourse("a".repeat(121),""));assert.ok(validateCourse("valid","x".repeat(41)));assert.equal(validateCourse(" Algorithms ","CSE 1"),"")});
test("mastery uses weighted observed accuracy, not an invented score",()=>{assert.deepEqual(summarizeMastery([]),{attempts:0,accuracy:null});assert.deepEqual(summarizeMastery([{attempts:2,correct:1},{attempts:8,correct:7}]),{attempts:10,accuracy:80})});
