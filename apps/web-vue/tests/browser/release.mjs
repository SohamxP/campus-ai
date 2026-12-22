// Synthetic Supabase HTTP responses and course CRUD. Never contact an identity provider.
import assert from 'node:assert/strict'
import { test } from 'node:test'
import { createRequire } from 'node:module'
import path from 'node:path'
const { chromium } = createRequire(import.meta.url)('playwright')
const origin='http://127.0.0.1:4317'
const user={id:'student',email:'student@example.invalid',aud:'authenticated'}
const encode=payload=>Buffer.from(JSON.stringify(payload)).toString('base64url')
const token=[encode({alg:'HS256',typ:'JWT'}),encode({sub:user.id,exp:Math.floor(Date.now()/1000)+3600}),encode('fixture')].join('.')
const session={access_token:token,refresh_token:'synthetic',expires_in:3600,token_type:'bearer',user}
const key='sb-127-auth-token'
const password='SyntheticPassword#7'
const button=(scope,name)=>scope.getByRole('button',{name,exact:true})

test('public entry, authentication callbacks, protected navigation and course mutations',async t=>{
  const browser=await chromium.launch({executablePath:process.env.CHROME_BIN})
  t.after(()=>browser.close())
  for(const [width,height] of [[375,812],[768,1024],[1440,900]]) for(const theme of ['light','dark']){
    await t.test(width+' '+theme,async()=>{
      const page=await browser.newPage({viewport:{width,height},reducedMotion:'reduce'})
      page.setDefaultTimeout(4000)
      const errors=[],mutations=[],callbacks=[]
      let courses=[]
      page.on('pageerror',err=>errors.push(err.message))
      await page.addInitScript(([o,value])=>{if(location.origin===o)localStorage.theme=value},[origin,theme])
      await page.route('**/*',route=>{
        const req=route.request()
        const url=new URL(req.url())
        const method=req.method()
        const reply=json=>route.fulfill({json})
        if(url.origin==='http://127.0.0.1:54321'){
          const op=url.pathname.split('/').at(-1)
          callbacks.push(method+' '+op)
          if(['signup','resend','recover'].includes(op)){
            assert.equal(url.searchParams.get('redirect_to'),origin+(op==='recover'?'/auth/reset-password':'/auth'))
            return reply(op==='signup'?user:{})
          }
          if(op==='user'||op==='token'||op==='logout') return reply(op==='token'?session:user)
        }else if(url.origin===origin){
          if(!url.pathname.startsWith('/fixture/')) return route.fulfill({path:path.join(process.env.STUDY_DIST||'dist',req.isNavigationRequest()?'index.html':url.pathname)})
          assert.equal(req.headers().authorization,'Bearer '+token)
          if(url.pathname.endsWith('/overview')) return reply({courses,metrics:{}})
          if(url.pathname.match(/^\/fixture\/courses(\/example)?$/) && ['POST','PATCH','DELETE'].includes(method)){
            mutations.push(method)
            courses=method==='DELETE'?[]:[{id:'example',user_id:'student',created_at:'2026-01-01',...req.postDataJSON()}]
            return reply(courses[0]||{deleted:true})
          }
        }
        errors.push(url.pathname)
        return route.abort()
      })
      async function audit(id){
        assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true)
        assert.equal(await page.locator('html').getAttribute('data-theme'),theme)
        if(process.env.RELEASE_SHOTS)await page.screenshot({path:path.join(process.env.RELEASE_SHOTS,id+'-'+width+'-'+theme+'.png'),animations:'disabled'})
        if(process.env.LAB_AXE){
          if(!await page.evaluate(()=>!!window.axe))await page.addScriptTag({path:process.env.LAB_AXE})
          const issues=await page.evaluate(async()=>(await window.axe.run({runOnly:['wcag2a','wcag2aa','wcag21a','wcag21aa']})).violations.map(v=>[v.id,v.nodes.map(n=>n.target)]))
          if(issues.length)console.log(id,width,theme,JSON.stringify(issues))
          assert.deepEqual(issues,[],id+' '+width+' '+theme+' axe violations')
        }
      }
      const submit=()=>page.locator('form button[type=submit]').first().click()
      async function fill(){
        const email=page.locator('input[type=email]')
        if(await email.count())await email.fill(user.email)
        for(const input of await page.locator('input[type=password]').all())await input.fill(password)
        await submit()
      }
      await page.goto(origin+'/welcome')
      await page.locator('h1').waitFor()
      await audit('welcome')
      await page.goto(origin+'/courses/example')
      await page.waitForURL(u=>u.pathname==='/auth'&&u.searchParams.get('next')==='/courses/example')
      await page.locator('input[type=email]').waitFor()
      await audit('auth')
      for(const mode of ['signup','resend','forgot']){
        await page.goto(origin+'/auth?mode='+mode)
        await page.locator('input[type=email]').waitFor()
        await fill()
        await page.getByText(/Try again in/).first().waitFor()
      }
      await page.goto(origin+'/auth?next=//example.invalid')
      await page.locator('input[type=email]').waitFor()
      await fill()
      await page.waitForURL(origin+'/')
      await page.reload()
      const create=button(page,'New course').last()
      await create.waitFor()
      await page.context().setOffline(true)
      await page.getByText("You're offline").first().waitFor()
      await page.context().setOffline(false)
      await create.click()
      const dialog=page.getByRole('dialog')
      await dialog.locator('input').first().fill('Systems')
      await audit('create')
      await button(dialog,'Create course').click()
      for(const [action,title] of [['Edit course','Systems'],['Delete course','Networks']]){
        await button(page,'Options for '+title).click()
        await page.getByText(action,{exact:true}).click()
        if(action==='Edit course')await dialog.locator('input').first().fill('Networks')
        await button(dialog,action==='Edit course'?'Save changes':action).click()
        await dialog.waitFor({state:'hidden'})
      }
      assert.deepEqual(mutations,['POST','PATCH','DELETE'])
      // Recovery link must never overwrite an existing signed-in session in localStorage.
      const existingRaw=await page.evaluate(k=>localStorage.getItem(k),key)
      assert.ok(existingRaw)
      const hash='#access_token='+token+'&refresh_token=synthetic&expires_in=3600&token_type=bearer&type='
      await page.goto('about:blank')
      await page.goto(origin+'/auth/reset-password'+hash+'recovery')
      await page.locator('input[type=password]').first().waitFor()
      assert.equal(new URL(page.url()).hash,'')
      assert.equal(await page.evaluate(k=>localStorage.getItem(k),key),existingRaw)
      await page.goto('about:blank')
      await page.goto(origin+'/auth/reset-password#error=access_denied&error_code=otp_expired')
      await page.getByText('Recovery link unavailable').waitFor()
      assert.equal(await page.evaluate(k=>localStorage.getItem(k),key),existingRaw)
      // Fresh browser: valid recovery link stays strictly in memory.
      await page.evaluate(k=>localStorage.removeItem(k),key)
      await page.goto('about:blank')
      await page.goto(origin+'/auth/reset-password'+hash+'recovery')
      await page.locator('input[type=password]').first().waitFor()
      assert.equal(new URL(page.url()).hash,'')
      assert.equal(await page.evaluate(k=>localStorage.getItem(k),key),null)
      await fill()
      await page.getByText('Password updated',{exact:true}).waitFor()
      assert.equal(await page.evaluate(k=>localStorage.getItem(k),key),null)
      // Recovery hash arriving at /auth must not be persisted by the shared client.
      await page.goto('about:blank')
      await page.goto(origin+'/auth'+hash+'recovery')
      await page.locator('input[type=email]').waitFor()
      assert.equal(await page.evaluate(k=>localStorage.getItem(k),key),null)
      await page.goto('about:blank')
      await page.goto(origin+'/auth/reset-password?expired=1')
      await page.getByText('Recovery link unavailable').waitFor()
      await page.goto('about:blank')
      await page.goto(origin+'/auth'+hash+'signup')
      await create.waitFor()
      assert.equal(page.url(),origin+'/')
      for(const op of ['POST signup','POST resend','POST recover','POST token','PUT user'])assert.ok(callbacks.includes(op),op)
      assert.deepEqual(errors,[])
      await page.close()
    })
  }
})
