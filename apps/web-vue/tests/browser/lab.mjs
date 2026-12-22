// Production build only. Serve the SPA and snapshots from disk, with no API or external access.
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { createRequire } from 'node:module'
import fs from 'node:fs'
import path from 'node:path'

const { chromium } = createRequire(import.meta.url)('playwright')
const origin = 'http://127.0.0.1:4317'
const base = origin + '/engineering-lab'
const dist = process.env.LAB_DIST || 'dist'
const captures = process.env.LAB_SHOTS
const routes = ['overview','retrieval','vectors','ingestion','reliability','architecture']
const repo = path.resolve(import.meta.dirname,'../../../..')
const snapshot = name => JSON.parse(fs.readFileSync(path.join(dist,'lab',name+'.json'),'utf8'))
const rankings = snapshot('retrieval')
const button = (page,name) => page.getByRole('button',{name,exact:true})
const combo = (page,name) => page.getByRole('combobox',{name})
async function choose(page,name,option) {
  await combo(page,name).click()
  await page.getByRole('option',{name:option,exact:typeof option === 'string'}).click()
  await page.getByRole('listbox').waitFor({state:'hidden'})
}

async function layout(page) {
  const result = await page.evaluate(() => {
    const missing = [...document.querySelectorAll('main button, main input, main [role=button]')].filter(el =>
      !el.innerText?.trim() && !el.getAttribute('aria-label') && !el.getAttribute('aria-labelledby') && !el.labels?.length)
    return {
      overflow: document.documentElement.scrollWidth - innerWidth,
      missing: missing.map(el => el.outerHTML.slice(0,120)),
      clipped: [...document.querySelectorAll('.lab .panel, .lab .box, .lab figure, .lab .tile, .lab svg[role=group] text')].filter(el => {
        const r = el.getBoundingClientRect()
        return r.x < -1 || r.right > innerWidth+1
      }).map(el => el.textContent.slice(0,60)),
    }
  })
  assert.deepEqual(result, {overflow:0, missing:[], clipped:[]},page.url() + ' ' + JSON.stringify(result))
}

async function validateLinks(page) {
  for (const href of await page.locator('a[href]').evaluateAll(links => links.map(a => a.href))) {
    const url = new URL(href)
    if (url.origin === origin) {
      if (url.pathname.startsWith('/lab/')) assert.ok(fs.existsSync(path.join(dist,url.pathname)),href)
      else assert.ok(['/','/welcome','/auth','/engineering-lab',...routes.slice(1).map(id => '/engineering-lab/' + id)].includes(url.pathname),href)
    } else {
      assert.equal(url.origin,'https://github.com')
      if (url.pathname === '/SohamxP/campus-ai') continue
      const rel = decodeURIComponent(url.pathname.split('/blob/2698782/')[1])
      assert.ok(fs.existsSync(path.join(repo,rel)),href)
    }
  }
}

async function exercise(page,id,deep) {
  const main = page.locator('main')
  const check = async text => main.getByText(text,{exact:false}).first().waitFor()
  if (id === 'overview') {
    assert.equal(await main.locator('.tile').count(),4)
    assert.equal(await main.locator('.directory a').count(),5)
    await main.locator('.tile').first().click()
    await page.waitForURL(base+'/retrieval')
    await check('Passage comparison')
    await page.goBack()
    await main.locator('.directory').waitFor()
  }
  if (id === 'retrieval') {
    const methods = ['BM25 lexical','Dense MiniLM','Equal-weight RRF','Weighted RRF','Cross-encoder']
    for (const e of deep ? rankings.examples : [rankings.examples.at(-1)]) {
      await choose(page,'Sample query',new RegExp(e.query.query_id))
      await check(e.query.question)
      for (const [i,key] of Object.keys(e.ranks).entries()) {
        if (!deep && i !== 4) continue
        await choose(page,'First method',methods[i])
        const items = main.locator('.box').first().locator('details')
        assert.equal(await items.count(),Math.min(5,e.ranks[key].length))
        const passage = rankings.passages[e.ranks[key][0]]
        await items.first().locator('summary').press('Enter')
        assert.ok((await items.first().innerText()).includes(passage.text))
      }
    }
    await choose(page,'Second method','Weighted RRF')
    await main.locator('summary').filter({hasText:'All labeled'}).click()
    await choose(page,'Order methods by','Lowest p95 latency')
    const times = await main.locator('tbody td:nth-child(3)').allTextContents()
    assert.deepEqual(times, [...times].sort((a,b) => a-b))
    await main.locator('summary').filter({hasText:'How to read'}).click()
    const claim = Object.values(rankings.cases).flat().find(c => c.query_id !== rankings.cases.rerank_regressed[0].query_id)
    await choose(page,'SciFact claim','Claim '+claim.query_id)
    await check(claim.question)
  }
  if (id === 'vectors') {
    await choose(page,'Latency','p50')
    await choose(page,'Recall target','≥ 0.99')
    await page.getByRole('checkbox',{name:'Log latency axis'}).click()
    await page.getByRole('checkbox',{name:/Overlay/}).click()
    for (const name of ['Jittered 100K','Stress 10K','Stress 100K']) {
      await choose(page,'Workload',name)
      await layout(page)
    }
    const point = main.locator('svg [role=button]').first()
    await point.press('Space')
    assert.equal(await point.getAttribute('aria-pressed'),'true')
    await check('Sequential scan')
    await choose(page,'Configuration','ivfflat_p10')
    await check('idx_vec_bench_100000_course')
    await choose(page,'Sort by','Smallest total size')
    await button(main,'hnsw_ef100').click()
    await check('ef_search=100')
    await button(main,'exact_seq').first().click()
    await choose(page,'Synthetic stress scale','10K')
    await check('idx_vec_bench_10000_course')
    await check('Never executed')
  }
  if (id === 'ingestion') {
    for (const [label,options] of [
      ['Queue scenario',[/Normal claim/,/Duplicate enqueue/,/Retry backoff/,/Worker SIGKILL/]],
      ['Lifecycle scenario',[/Atomic document/,/Failed staging/,/Safe soft/,/Resumable backfill/]],
    ]) {
      const section = main.locator('section').filter({has:combo(page,label)})
      for (const option of deep ? options : options.slice(0,1)) {
        await choose(page,label,option)
        assert.ok(await button(section,'Prev').isDisabled())
        await button(section,'Next').click()
        await section.getByText(/Step 2 \//).waitFor()
        await button(section,'Prev').click()
        await section.locator('.split button').last().click()
        assert.ok(await button(section,'Next').isDisabled())
        await button(section,'Reset').click()
        assert.ok(await button(section,'Prev').isDisabled())
      }
    }
  }
  if (id === 'reliability') {
    await choose(page,'Recorded run',/Pool of 4/)
    await page.getByRole('checkbox',{name:'Log latency axis'}).click()
    await main.locator('figure').first().locator('button').first().press('Enter')
    await check('steady_10rps ·')
    await main.locator('figure').last().locator('button').last().click()
    await check('recovery_10rps ·')
    await choose(page,'Phase inspector','ramp_40rps')
    await button(main,'overload_100rps').click()
    await check('overload_100rps ·')
    for (const detail of await main.locator('summary').all()) await detail.click()
    await check('retrieval_latency_histogram_ms')
  }
  if (id === 'architecture') {
    for (const flow of [/Upload, queue/,/Worker SIGKILL/,/Tenant isolation/]) {
      await choose(page,'End-to-end flow',flow)
      await main.locator('.trace button').last().press('Enter')
      assert.equal(await main.locator('.trace button').last().getAttribute('data-active'),'true')
    }
    const nodes = await main.locator('.layers button').all()
    assert.equal(nodes.length,10)
    for (const node of deep ? nodes : nodes.slice(-1)) {
      await node.click()
      assert.equal(await main.locator('aside h3').innerText(),await node.locator('strong').innerText())
      await validateLinks(page)
    }
  }
  await layout(page)
}

test('anonymous engineering lab',async t => {
  const browser = await chromium.launch({executablePath:process.env.CHROME_BIN})
  t.after(() => browser.close())
  for (const [width,height] of [[375,812],[768,1024],[1440,900]]) for (const theme of ['light','dark']) {
    const page = await browser.newPage({viewport:{width,height}, reducedMotion:'reduce'})
    page.setDefaultTimeout(3500)
    const failures = []
    page.on('pageerror',e => failures.push(e.message))
    page.on('console',msg => { if (msg.type() === 'error') failures.push(msg.text()) })
    await page.addInitScript(mode => { localStorage.theme = mode },theme)
    await page.route('**/*',async route => {
      const request = route.request()
      const url = new URL(request.url())
      const file = request.isNavigationRequest() ? 'index.html' : url.pathname
      if (url.origin !== origin || request.headers().authorization || request.method() !== 'GET' ||
          !fs.existsSync(path.join(dist,file))) {
        failures.push(request.url())
        return route.abort()
      }
      return route.fulfill({path:path.join(dist,file)})
    })
    for (const id of routes) {
      let passed = false
      await t.test(width+' '+theme+' '+id,async () => {
        await page.goto(base+(id === 'overview' ? '' : '/'+id))
        await page.locator('.lab section').first().waitFor()
        await page.evaluate(() => document.fonts.ready)
        assert.equal(await page.locator('html').getAttribute('data-theme'),theme)
        assert.equal(await page.locator('h1').count(),1)
        assert.equal(await page.locator('.sections [aria-current=page]').count(),1)
        if (['retrieval','vectors','ingestion','reliability'].includes(id)) {
          const href = await page.getByRole('link',{name:/Raw data/}).getAttribute('href')
          assert.equal(href,'/lab/'+id+'.json')
          assert.deepEqual(await page.evaluate(url => fetch(url).then(r => r.json()),href),snapshot(id))
        }
        if (id === 'overview') {
          await page.keyboard.press('Tab')
          assert.equal(await page.locator(':focus').innerText(),'Skip to content')
          await page.keyboard.press('Enter')
          assert.equal(await page.locator(':focus').getAttribute('id'),'main-content')
          await page.evaluate(() => window.scrollTo(0,0))
        }
        await layout(page)
        await validateLinks(page)
        if (process.env.LAB_AXE) {
          await page.addScriptTag({path:process.env.LAB_AXE})
          const violations = await page.evaluate(async () => {
            const audit = await window.axe.run({ runOnly: ['wcag2a','wcag2aa','wcag21a','wcag21aa'] })
            return audit.violations.map(v => [v.id,v.nodes.length,v.nodes.slice(0,3).map(n => [n.target,n.failureSummary])])
          })
          assert.deepEqual(violations,[])
        }
        if (captures) await page.screenshot({path:path.join(captures,[id,width,theme].join('-')+'.png'), fullPage:true,animations:'disabled'})
        await exercise(page,id,width===1440 && theme==='light')
        assert.deepEqual(failures,[])
        passed = true
      })
      if (!passed) throw new Error('Failed '+id)
    }
    if (width === 375 && theme === 'light') {
      await page.route('**/lab/ingestion.json',route => route.fulfill({body:'truncated',contentType:'application/json'}),{times:1})
      await page.goto(base+'/ingestion')
      await button(page,'Try again').click()
      await page.getByText('Queue throughput',{exact:true}).waitFor()
      await button(page,'Switch to dark mode').click()
      await page.locator('html[data-theme=dark]').waitFor()
      await page.locator('.sections a').first().click()
      await page.locator('.directory').waitFor()
      assert.deepEqual(failures,[])
    }
    await page.close()
  }
})
