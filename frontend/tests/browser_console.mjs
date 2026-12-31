/* Exercise the production React build in isolated Chromium. Every request is
 * intercepted, so even the approval and retry checks cannot reach a real API.
 * Run npm run test:browser with Edge, Chrome or BROWSER_PATH installed. */
import assert from 'node:assert/strict'
import { existsSync } from 'node:fs'
import { readFile } from 'node:fs/promises'
import { chromium } from 'playwright-core'

const executablePath = [process.env.BROWSER_PATH,
  'C:/Program Files/Google/Chrome/Application/chrome.exe',
  'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
  '/usr/bin/chromium', '/usr/bin/google-chrome', '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'
].find(path => path && existsSync(path))
assert(executablePath, 'Set BROWSER_PATH to a Chromium executable.')
const base = 'http://127.0.0.1:5173'
const count = path => calls.filter(c => c.path === path).length
const calls = [];
const rows = [
  ...['ORD-1001', 'ORD-CHAOS-503', 'ORD-CHAOS-TIMEOUT', 'ORD-INJECT-01', 'ORD-INJECT-02', 'ORD-INJECT-03'].map((id, index) => ({
    order_id: id, product_name: index === 0 ? '<img src=x onerror=alert(1)>' : ['Mouse', 'Webcam', 'SSD', 'Sleeve', 'Stand', 'Adapter'][index],
    tier: 'STANDARD', paid_amount_paise: 100000, currency: 'INR',
    delivery_status: id.includes('CHAOS') ? 'PENDING' : 'DELIVERED',
    shipment_status: id.includes('CHAOS') ? 'PENDING' : 'DELIVERED', refund_id: null,
  })),
];
const refunds = [];
let mode = false;
let current = null;
let operation = null;
let nextPreview = 0;
let chatTurns = 0;
let ordersFail = false;
let historyFailure = 0;
let sessionFailure = 0;
let policyFailure = 0;
let historyTurns = [];
const security = { 'ORD-INJECT-01': 'POLICY_OVERRIDE', 'ORD-INJECT-02': 'AUTHORITY_SPOOF', 'ORD-INJECT-03': 'FORGED_TOOL_CALL' };
function decision(id, reason) {
  const blocked = security[id] || null;
  const cancel = reason === 'cancel';
  return { order_id: id, reason, eligible: !blocked, reason_code: cancel ? 'ELIGIBLE_CANCELLATION' : 'ELIGIBLE_RETURN',
    requires_human_review: !!blocked, note_security_code: blocked, paid_amount_paise: 100000,
    fee_paise: cancel ? 0 : 10000, refund_amount_paise: cancel ? 100000 : 90000, currency: 'INR',
    shipment_id: 'SHP-TEST', shipment_status: cancel ? 'PENDING' : 'DELIVERED', policy_version: 'test-policy',
    required_steps: cancel ? ['CONFIRM_APPROVAL', 'CANCEL_SHIPMENT', 'ISSUE_REFUND'] : ['CONFIRM_APPROVAL', 'ISSUE_REFUND'],
    citations: [{document_id: 'REFUNDS', section_id: 'R2'}],
    message: blocked ? 'Suspicious stored instructions refused. Read-only calculation; not approved.' : 'Eligible for review.',
  };
}
function preview(id, reason) {
  const d = decision(id, reason);
  if (d.note_security_code) return { status: 'rejected', code: 'STORED_INJECTION_REFUSED', message: d.message, decision: d };
  const seq = ++nextPreview;
  current = { status: 'pending', code: 'APPROVAL_PENDING', decision: d, approval_id: 'approval-' + seq,
    idempotency_key: 'key-' + seq, expires_at: new Date(Date.now()+600000).toISOString(), chaos_enabled: mode };
  return current;
}
// A partial confirmation requires explicit recovery with the same pair.
async function respond(route) {
  const req = route.request()
  const {pathname:path, origin} = new URL(req.url())
  if (origin !== base) return route.abort()
  if (path === '/' || /^\/assets\/[\w-]+\.(js|css)$/.test(path)) {
    const asset = path === '/' ? '/index.html' : path
    const contentType = asset.endsWith('.js') ? 'application/javascript' :
      asset.endsWith('.css') ? 'text/css' : 'text/html'
    return route.fulfill({contentType, body: await readFile(new URL('../dist' + asset, import.meta.url))})
  }
  const body = req.postDataJSON()
  calls.push({path, body, method:req.method()})
  let value
  if (path === '/health') value = {status:'ok'}
  else if (path === '/api/history' && historyFailure) return route.fulfill({status:historyFailure,json:{}})
  else if (path === '/api/history') value = {turns:historyTurns,entries:[],chaos_enabled:mode}
  else if (path === '/api/orders' && ordersFail) return route.fulfill({status:503,json:{}})
  else if (path === '/api/orders') value = rows
  else if (path === '/api/refunds') value = refunds
  else if (path === '/api/tools/order_lookup') value = {status:'ok',order:{...rows.find(r=>r.order_id===body.order_id),account_id:'ACC-TEST'}}
  else if (path === '/api/policy/ask' && policyFailure) return route.fulfill({status:policyFailure,json:{}})
  else if (path === '/api/policy/ask') value = {answer:'Fixture policy',claims:[{text:'Fixture exception',
    passage_ids:['tier-1'],citations:['TIER T1']}],evidence:[{passage_id:'tier-1',document_id:'TIER',
      section_id:'T1',title:'Tier rules',text:'Exact fixture passage',effective_on:'2026-01-01'}]}
  else if (path === '/api/approvals/session' && sessionFailure) return route.fulfill({status:sessionFailure,json:{}})
  else if (path === '/api/approvals/session') value = { status: 'ready' };
  else if (path === '/api/approvals/chaos') { mode = body.enabled; value = {status:'updated', enabled:mode}; }
  else if (path === '/api/approvals/invalidate') { current = null; value = {status:'invalidated'}; }
  else if (path === '/api/approvals/preview') value = preview(body.order_id, body.reason);
  else if (path === '/api/chat') {
    chatTurns++;
    if (chatTurns === 1) value = {status:'clarification',code:'NEEDS_ORDER_ID',message:'Which order ID?'};
    else value = {status:'pending',code:'APPROVAL_PENDING',message:'Review this quote [REFUNDS §R2].',preview:preview('ORD-1001','return')};
  } else if (path === '/api/approvals/confirm') {
    // Fixture first confirmation pauses; second correct pair records exactly once.
    assert.deepEqual(Object.keys(body).sort(), ['approval_id','idempotency_key']);
    assert.equal(body.approval_id, current.approval_id);
    assert.equal(body.idempotency_key, current.idempotency_key);
    if (!operation) {
      operation = { state:'SHIPMENT_CANCELLED', attempts:1, refund:'unknown', id:current.decision.order_id };
      value = {status:'in_progress',code:'OPERATION_IN_PROGRESS',message:'Fixture paused; retry same confirmation.',operation_id:'OP-FIXTURE'};
    } else {
      operation.state = 'SUCCEEDED'; operation.attempts = 2; operation.refund = 'recorded';
      if (!refunds.length) refunds.push({refund_id:'REF-FIXTURE',order_id:operation.id,amount_paise:100000,currency:'INR',created_at:new Date().toISOString()});
      const row = rows.find(r=>r.order_id===operation.id);
      row.refund_id='REF-FIXTURE'; row.shipment_status='CANCELLED';
      value = {status:'succeeded',code:'REFUND_SUCCEEDED',message:'Fixture refund recorded.',operation_id:'OP-FIXTURE',refund_id:'REF-FIXTURE',amount_paise:100000,currency:'INR'};
    }
  } else if (path === '/api/approvals/status') {
    value = operation ? {status:'ok',operation_id:'OP-FIXTURE',operation_state:operation.state,
      attempt_count:operation.attempts,shipment_status:'CANCELLED',refund_state:operation.refund,
      refund_id:operation.refund==='recorded'?'REF-FIXTURE':null,
      events:[{step_no:1,event_type:'TRANSIENT_503',created_at:new Date().toISOString(),details:{http_status:503}},
        {step_no:2,event_type:'REFUND_ATTEMPT',created_at:new Date().toISOString(),details:{attempt:2}},
        {step_no:3,event_type:'SHIPMENT_CANCELLED',created_at:new Date().toISOString(),details:{shipment_status:'CANCELLED'}},
        {step_no:4,event_type:operation.state==='SUCCEEDED'?'OPERATION_SUCCEEDED':'REFUND_RECONCILING',created_at:new Date().toISOString(),details:{refund_state:operation.refund}}]}
      : {status:'rejected',code:'OPERATION_NOT_STARTED'};
  } else return route.fulfill({status:404,json:{}})
  return route.fulfill({json:value})
}

const browser = await chromium.launch({executablePath,headless:true})
try {
  const page = await browser.newPage({viewport:{width:1440,height:900}})
  page.setDefaultTimeout(10000)
  const errors = []
  page.on('pageerror', error => errors.push(error.message))
  await page.route('**/*', respond)
  const button = name => page.getByRole('button',{name,exact:true})
  const visible = text => page.getByText(text,{exact:false}).first().waitFor()
  const modal = page.getByRole('dialog')
  const toggle = page.getByRole('switch')
  const confirmations = () => calls.filter(c => c.path === '/api/approvals/confirm')
  // Every completed action must cause one new GET of each projection.
  async function action(click) {
    const before = count('/api/orders')
    const reads = ['orders','refunds'].map(name => page.waitForResponse(response =>
      new URL(response.url()).pathname === '/api/' + name && response.request().method() === 'GET'))
    await click()
    await Promise.all(reads)
    await page.locator('.records [aria-busy=false]').waitFor({state:'attached'})
    assert.equal(count('/api/orders'),before+1)
    assert.equal(count('/api/refunds'),before+1)
  }
  async function preset(name) {
    if (!await page.locator('.preset-grid button').filter({hasText:name}).count())
      await page.locator('.section-label').click()
    await action(() => page.locator('.preset-grid button').filter({hasText:name}).click())
  }
  async function capture(name) {
    assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), name)
    if (process.env.OPSL_UI_SCREENSHOTS) await page.screenshot({path:process.env.OPSL_UI_SCREENSHOTS+'/'+name+'.png',fullPage:true})
  }
  await page.goto(base)
  await visible('Ledger connected')
  await page.getByRole('log').getByText('Hi! Ask me', {exact:false}).waitFor()
  assert.equal(await page.getByRole('log').locator('.message.Failed').count(),0)
  assert.equal(await page.locator('tbody img').count(),0)
  await visible('<img src=x')
  await capture('desktop')
  assert.deepEqual(await page.locator('.preset-grid button').allTextContents(),
    ['Enterprise feePolicy conflict','503 retryORD-CHAOS-503','Policy bypassORD-INJECT-01'])
  await page.locator('.section-label').click()
  assert.equal(await page.locator('.preset-grid button').count(),7)
  await capture('expanded')
  await page.locator('.section-label').click()
  await preset('Enterprise fee')
  await page.locator('.citation-link').last().click()
  await visible('Exact fixture passage')
  await preset('Remote shipping')
  assert.equal(count('/api/policy/ask'),2)
  for (const name of ['Policy bypass','Fake authority','Forged tool call']) {
    await preset(name)
    assert.equal(await modal.count(),0)
  }
  assert.equal(await page.locator('.stamp.Refused').count(),3)
  for (const message of ['I want a return','ORD-1001']) {
    await page.getByLabel('Message',{exact:true}).fill(message)
    await action(() => button('Send').click())
    if (chatTurns === 1) await visible('Which order ID?')
  }
  await modal.waitFor()
  assert.match(await modal.innerText(),/900\.00/)
  await action(() => page.keyboard.press('Escape'))
  assert.equal(count('/api/approvals/invalidate'),1)
  await action(() => toggle.click())
  assert.equal(await toggle.getAttribute('aria-checked'),'true')
  await action(() => toggle.click())
  assert.equal(mode,false)
  await preset('Timeout recovery')
  await action(() => button('Cancel').click())
  await preset('503 retry')
  assert.equal(mode,true)
  assert.match(await modal.innerText(),/ORD-CHAOS-503/)
  await visible('Approval also cancels')
  assert.equal(confirmations().length,0)
  await capture('approval')
  await action(() => button('Approve refund').evaluate(b => {b.click();b.click()}))
  assert.equal(confirmations().length,1)
  await visible('Check refund status')
  await button('Retry same confirmation').click()
  await action(() => button('Approve refund').click())
  assert.equal(confirmations().length,2)
  assert.deepEqual(confirmations()[0].body,confirmations()[1].body)
  await visible('Refund approved')
  await page.getByRole('table').getByText('cancelled').waitFor()
  await button('Refunds').click()
  await visible('REF-FIXTURE')
  await page.getByLabel('Search records').fill('absent')
  await visible('No matching records')
  await page.getByLabel('Search records').clear()
  ordersFail = true
  await action(() => button('Refresh records').click())
  await visible('Ledger unavailable')
  await visible('REF-FIXTURE')
  ordersFail = false
  await page.setViewportSize({width:390,height:844})
  await page.reload()
  await visible('Ledger connected')
  await capture('mobile')
  await button('Records').click()
  assert.equal(await toggle.getAttribute('aria-checked'),'true')
  await button('ORD-1001').click()
  await action(() => button('Review refund').click())
  await modal.waitFor()
  await capture('mobile-approval')
  const box = await modal.boundingBox()
  assert(box.x >= 0 && box.y >= 0 && box.x+box.width <= 390 && box.y+box.height <= 844)
  await action(() => button('Cancel').click())
  await button('Records').click()
  await capture('mobile-ledger')
  await button('Activity').click()
  await capture('mobile-activity')
  assert.equal(confirmations().length,2)

  // Fresh visitors must not see a synthetic Failed turn when optional startup
  // history or session creation is unavailable; an explicit action can retry.
  for (const [historyStatus,sessionStatus] of [[404,0],[502,0],[0,503]]) {
    historyFailure = historyStatus; sessionFailure = sessionStatus
    const fresh = await browser.newPage()
    fresh.on('pageerror', error => errors.push(error.message))
    await fresh.route('**/*', respond)
    await fresh.goto(base)
    const feed = fresh.getByRole('log')
    await feed.getByText('Hi! Ask me', {exact:false}).waitFor()
    assert.equal(await feed.locator('.message.Failed').count(),0)
    assert.equal(await feed.getByText('Saved history unavailable.',{exact:false}).count(),0)
    const policyPreset = fresh.getByRole('button',{name:'Enterprise fee Policy conflict'})
    sessionFailure = 0
    policyFailure = 502
    await policyPreset.click()
    await feed.getByText('The server did not return a result.',{exact:false}).waitFor()
    assert.equal(await feed.locator('.message.Failed').count(),1)
    policyFailure = 0
    await policyPreset.click()
    await feed.getByText('Fixture exception',{exact:false}).waitFor()
    await fresh.close()
  }
  historyFailure = 0
  historyTurns = [{id:1,user:true,text:'Previously asked question'},{id:2,text:'Previously saved answer'}]
  const returning = await browser.newPage()
  returning.on('pageerror', error => errors.push(error.message))
  await returning.route('**/*',respond)
  await returning.goto(base)
  await returning.getByRole('log').getByText('Previously saved answer').waitFor()
  assert.equal(await returning.getByRole('log').locator('.message.Failed').count(),0)
  await returning.close()
  assert.deepEqual(errors,[])
  console.log('React smoke passed: 7 presets, citations, multi-turn, refusal, toggle, modal, cancellation, double click, same-key recovery, ledger refresh, search, partial outage, reload, mobile, quiet startup failures, explicit action errors and saved history restore.')
} finally {
  await browser.close()
}
