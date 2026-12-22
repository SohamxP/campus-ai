export function readSse(body:ReadableStream<Uint8Array>,onEvent:(kind:string,data:Record<string,unknown>)=>void):Promise<void>;
