import test from "node:test";
import assert from "node:assert/strict";
import {readSse} from "../lib/stream-events.mjs";

function body(text){
  const bytes=new TextEncoder().encode(text);
  return new ReadableStream({start(c){for(const byte of bytes)c.enqueue(Uint8Array.of(byte));c.close();}});
}
test("decodes fragmented UTF-8 and CRLF frames",async()=>{
  const events=[];
  await readSse(body('event: delta\r\ndata: {"text":"café"}\r\n\r\nevent: complete\ndata: {"answer":"café"}\n\n'),(k,d)=>events.push([k,d]));
  assert.deepEqual(events,[["delta",{text:"café"}],["complete",{answer:"café"}]]);
});
test("rejects incomplete frame",async()=>{
  await assert.rejects(readSse(body('event: delta\ndata: {"text":"cut"}'),()=>{}),/Incomplete/);
});
test("propagates application error",async()=>{
  await assert.rejects(readSse(body('event: error\ndata: {"message":"failure"}\n\n'),()=>{throw new Error("failure");}),/failure/);
});
