// Run with isolated production builds. Only loopback HTTP is used.
import {createServer, request} from 'node:http'
import {createRequire} from 'node:module'
import {once} from 'node:events'
import {readFileSync} from 'node:fs'
import {join,extname} from 'node:path'
import {gzipSync} from 'node:zlib'
import {setTimeout as delay} from 'node:timers/promises'
import assert from 'node:assert/strict'
const {chromium}=createRequire(import.meta.url)('playwright')
const courses = ['Operating Systems','Data Structures','Networks','Databases','Linear Algebra'].map((name,i)=>({
  name,id:'c'+i,user_id:'student',code:'CS'+i,created_at:'2026-01-05'
}))
const metrics=Object.fromEntries(courses.map(c=>[c.id,{documents:1,attempts:0,accuracy:null}]))
const overview={courses,metrics}
const sample = Array.from({length:20},(_,i)=>'Segment'+String(i).padStart(2,'0')+' ').join('')
const sse=(event,data)=>'event: '+event+'\ndata: '+JSON.stringify(data)+'\n\n'
const trials=[]
const browser=await chromium.launch({executablePath:process.env.CHROME_BIN,args:['--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1']})
const version=browser.version()
async function run(app,trial) {
  const react=app==='React'
  const calls=[]
  const server=createServer(async(req,res)=>{
    const url=new URL(req.url,'http://localhost')
    const p=url.pathname
    if(p.startsWith('/fixture/')){
      calls.push(p.slice(8))
      await delay(50)
      if(p.endsWith('/stream')){
        res.writeHead(200,{'Content-Type':'text/event-stream'})
        for(const text of sample.match(/.{10}/g)){
          res.write(sse('delta',{text}))
          await delay(25)
        }
        return res.end(sse('complete',{question:'Explain',answer:sample,sources:[],context_mode:'standalone',citation_status:'no_citations',cited_source_numbers:[]}))
      }
      const course=courses.find(c=>p.endsWith('/'+c.id+'/workspace'))
      const data=course ? {course,documents:[{id:'d',filename:'Notes.pdf',course_id:course.id,status:'ready',page_count:5}]} :
        p.endsWith('/overview') ? overview : p.endsWith('/conversations') ? {conversations:[]} : null
      assert.ok(data,p)
      return res.writeHead(200,{'Content-Type':'application/json','Cache-Control':'no-store'}).end(JSON.stringify(data))
    }
    function send(buf,type,status=200,headers={}) {
      const bytes=gzipSync(buf)
      res.writeHead(status,{...headers,'Content-Type':type,'Content-Encoding':'gzip','Content-Length':bytes.length,
        'Cache-Control':/^(\/assets\/|\/_next\/static\/)/.test(p)?'public,max-age=3600,immutable':'no-store'})
      res.end(bytes)
    }
    if(react){
      const upstream=request({host:'127.0.0.1',port:4321,path:req.url,headers:{...req.headers,'accept-encoding':'identity'}},r=>{
        const chunks=[]
        r.on('data',chunk=>chunks.push(chunk))
        r.on('end',()=>send(Buffer.concat(chunks),r.headers['content-type']||'text/plain',r.statusCode,r.headers.vary?{vary:r.headers.vary}:{}))
      })
      upstream.end()
    }else{
      const type={'.js':'text/javascript','.css':'text/css','.svg':'image/svg+xml','.woff2':'font/woff2','.json':'application/json'}[extname(p)]
      try {send(readFileSync(join(process.env.STUDY_DIST,type?p:'index.html')),type||'text/html')}
      catch {res.writeHead(404).end()}
    }
  })
  server.listen(0,'127.0.0.1')
  await once(server,'listening')
  const origin='http://127.0.0.1:'+server.address().port
  const result={app,trial}
  let page=await browser.newPage({viewport:{width:1440,height:900}})
  page.setDefaultTimeout(5000)
  try {
    await page.addInitScript(()=>{
      localStorage.setItem('sb-127-auth-token',JSON.stringify({user:{id:'student',email:'test@example.invalid'},access_token:'fixture',refresh_token:'fixture',token_type:'bearer',expires_at:Date.now()/1000+3600}))
    })
    const card=i=>react?'article a[href="/courses/c'+i+'"]':'article[data-bench=c'+i+'] .course-title-btn'
    async function load(key,path,selector) {
      calls.length=0
      await page.goto(origin+path,{waitUntil:'commit'})
      await page.waitForFunction(sel=>{
        for(const article of document.querySelectorAll('article')){
          const title=article.querySelector('.course-title-btn')?.textContent
          if(title?.includes('Operating Systems')) article.dataset.bench='c0'
          if(title?.includes('Data Structures')) article.dataset.bench='c1'
        }
        const el=document.querySelector(sel)
        if(!el?.getBoundingClientRect().width||el.disabled)return false
        window.readyMs=performance.now()
        return true
      },selector)
      await page.waitForLoadState()
      await page.waitForTimeout(350)
      result[key]=await page.evaluate(()=>{
        const nav=performance.getEntriesByType('navigation')[0]
        const scripts=performance.getEntriesByType('resource').filter(r=>new URL(r.name).pathname.endsWith('.js'))
        return {ready:window.readyMs,load:nav.loadEventEnd,networkJS:scripts.filter(r=>r.transferSize>0).reduce((n,r)=>n+r.encodedBodySize,0),jsGzip:scripts.reduce((n,r)=>n+r.encodedBodySize,0),
          jsRaw:scripts.reduce((n,r)=>n+r.decodedBodySize,0),scripts:scripts.map(r=>[new URL(r.name).pathname,r.encodedBodySize,r.transferSize]),htmlGzip:nav.encodedBodySize}
      })
      result[key].api=[...calls]
    }
    await load('cold','/',card(0))
    await load('warm','/',card(0))
    for(const i of [0,1]){
      calls.length=0
      await page.evaluate(sel=>{window.clicked=performance.now();document.querySelector(sel).click()},card(i))
      await page.waitForFunction(()=>document.querySelector('textarea:enabled')?.getBoundingClientRect().width)
      result['course'+i]={ready:await page.evaluate(()=>performance.now()-window.clicked),api:[...calls]}
      if(!i){
        await page.goBack()
        if(!react) await page.locator('.course-title-btn').filter({hasText:'Data Structures'}).first().evaluate(el=>el.closest('article').dataset.bench='c1')
        await page.locator(card(1)).first().waitFor()
        await page.waitForTimeout(160)
      }
    }
    calls.length=0
    await page.locator('textarea:visible').first().fill('Explain')
    await page.evaluate(()=>{
      window.framesSeen=[]
      const form=document.querySelector('textarea').closest('form')
      window.start=performance.now()
      form.requestSubmit()
      function tick(){
        const count=new Set(document.body.innerText.match(/Segment\d+/g)).size
        if(count && count!==window.framesSeen.at(-1)?.[0]) window.framesSeen.push([count,performance.now()-window.start])
        if(count<20)requestAnimationFrame(tick)
      }
      tick()
    })
    await page.waitForFunction(()=>window.framesSeen.at(-1)?.[0]===20)
    result.stream={frames:await page.evaluate(()=>window.framesSeen),api:[...calls]}
    await page.close()
    page=await browser.newPage({viewport:{width:1440,height:900}})
    page.setDefaultTimeout(5000)
    for(const id of ['overview','retrieval','vectors','ingestion','reliability','architecture']){
      await load(id,'/engineering-lab'+(id==='overview'?'':'/'+id),id==='overview'?'main a[href="/engineering-lab/vectors"]':react?'main select':'main [role=combobox]')
    }
    trials.push(result)
    console.error(app,trial,result.cold.ready,result.cold.jsGzip)
  }catch(e){console.error(page.url(),calls,(await page.locator('body').innerText()).slice(0,450));throw e}
  finally{await page.close();server.closeAllConnections();server.close()}
}
try{
  for(let i=1;i<=Number(process.env.TRIALS||5);i++){
    for(const app of (i%2?['React','Vue']:['Vue','React'])) await run(app,i)
  }
  console.log(JSON.stringify({version,node:process.version,trials},null,2))
}finally{await browser.close()}
