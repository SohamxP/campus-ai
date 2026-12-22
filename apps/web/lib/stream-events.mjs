// Incremental UTF-8 SSE parser. No HTML, eval, or assumption about network chunk boundaries.
export async function readSse(body,onEvent){
  const reader=body.getReader(),decoder=new TextDecoder();
  let buffer="",kind="",data=[],size=0;
  function line(value){
    if(value.endsWith("\r"))value=value.slice(0,-1);
    if(!value){
      if(data.length)onEvent(kind||"message",JSON.parse(data.join("\n")));
      kind="";data=[];size=0;
    }else if(value.startsWith("event:"))kind=value.slice(6).trim();
    else if(value.startsWith("data:")){
      const part=value.slice(5).replace(/^ /,"");
      size+=part.length;
      if(size>524288)throw new Error("Stream frame too large.");
      data.push(part);
    }
  }
  try{
    for(;;){
      const {value,done}=await reader.read();
      if(done)break;
      buffer+=decoder.decode(value,{stream:true});
      let index;
      while((index=buffer.indexOf("\n"))>=0){line(buffer.slice(0,index));buffer=buffer.slice(index+1);}
      if(buffer.length>524288)throw new Error("Stream frame too large.");
    }
    buffer+=decoder.decode();
    if(buffer.trim()||data.length)throw new Error("Incomplete stream frame.");
  }finally{
    await reader.cancel().catch(()=>{});
    reader.releaseLock();
  }
}
