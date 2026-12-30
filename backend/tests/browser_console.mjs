/* Phase 09 browser smoke: real Chromium, isolated HTTP fixture server, no DB,
 * Gemini, account credentials, external requests or real financial records.
 * Run: node tests/browser_console.mjs (Chrome/Edge installed; Node 22+).
 */
import assert from 'node:assert/strict';
import { spawn } from 'node:child_process';
import { existsSync } from 'node:fs';
import { mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import { createServer } from 'node:http';
import { tmpdir } from 'node:os';
import { join, resolve, relative, isAbsolute } from 'node:path';
import { fileURLToPath } from 'node:url';
import { setTimeout as sleep } from 'node:timers/promises';

const root = fileURLToPath(new URL('../', import.meta.url));
const assets = new Map([
  ['/', ['index.html', 'text/html']],
  ['/static/console.css', ['console.css', 'text/css']],
  ['/static/approval.js', ['approval.js', 'text/javascript']],
]);
const browserPath = [process.env.BROWSER_PATH,
  'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
  'C:/Program Files/Google/Chrome/Application/chrome.exe',
  '/usr/bin/chromium', '/usr/bin/google-chrome'].find(path => path && existsSync(path));
assert(browserPath, 'Chromium browser not found; set BROWSER_PATH.');
const profile = await mkdtemp(join(tmpdir(), 'opsledger-ui-'));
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
const security = { 'ORD-INJECT-01': 'POLICY_OVERRIDE', 'ORD-INJECT-02': 'AUTHORITY_SPOOF', 'ORD-INJECT-03': 'FORGED_TOOL_CALL' };
function decision(id, reason) {
  const blocked = security[id] || null;
  const cancel = reason === 'cancel';
  return { order_id: id, reason, eligible: true, reason_code: cancel ? 'ELIGIBLE_CANCELLATION' : 'ELIGIBLE_RETURN',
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
const server = createServer(async (req, res) => {
  const path = new URL(req.url, 'http://localhost').pathname;
  const asset = assets.get(path);
  if (asset) { res.writeHead(200, { 'content-type': asset[1] }); return res.end(await readFile(join(root,'..','frontend','public',...(path === '/' ? [] : ['static']),asset[0]))); }
  if (!path.startsWith('/api/')) { res.writeHead(404); return res.end(); }
  const chunks = [];
  for await (const chunk of req) chunks.push(chunk);
  const body = chunks.length ? JSON.parse(Buffer.concat(chunks).toString()) : null;
  calls.push({ path, body });
  let value;
  let status = 200;
  if (path === '/api/orders') {
    value = ordersFail ? { detail: 'Fixture outage' } : rows;
    if (ordersFail) status = 503;
  } else if (path === '/api/refunds') value = refunds;
  else if (path === '/api/policy/ask') value = { answer: 'Fixture policy answer [REFUNDS §R2] <img src=x onerror=alert(1)>', retrieval_mode: 'hybrid' };
  else if (path === '/api/tools/eligibility_engine') value = decision(body.order_id, body.reason);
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
      events:[{event_type:'SHIPMENT_CANCELLED',created_at:new Date().toISOString(),details:{shipment_status:'CANCELLED'}},
        {event_type:operation.state==='SUCCEEDED'?'OPERATION_SUCCEEDED':'REFUND_RECONCILING',created_at:new Date().toISOString(),details:{refund_state:operation.refund}}]}
      : {status:'rejected',code:'OPERATION_NOT_STARTED'};
  } else { status = 404; value = {detail:'Unknown fixture endpoint'}; }
  res.writeHead(status, {'content-type':'application/json'});
  res.end(JSON.stringify(value));
});
await new Promise(resolve => server.listen(0,'127.0.0.1',resolve));
const base = 'http://127.0.0.1:' + server.address().port;
const child = spawn(browserPath, ['--headless=new','--disable-gpu','--no-first-run','--no-default-browser-check',
  '--disable-background-networking','--remote-debugging-port=0','--remote-debugging-address=127.0.0.1',
  '--user-data-dir=' + profile,'about:blank'], { windowsHide:true, stdio:['ignore','ignore','pipe'] });
let browserDiagnostic = '';
child.stderr.on('data', chunk => { browserDiagnostic = (browserDiagnostic + chunk).slice(-1600); });
let ws;
const command = new Map();
let seq = 0;
async function waitFor(fn, label, ms=10000) {
  const until = Date.now()+ms;
  while(Date.now()<until) {
    try { const v=await fn(); if(v) return v; } catch (_) {}
    await sleep(75);
  }
  throw new Error('Timed out: ' + label);
}
function cdp(method, params={}) {
  const id=++seq;
  return new Promise((resolve,reject)=>{
    const timer=setTimeout(()=>{command.delete(id);reject(new Error('CDP deadline: '+method));},10000);
    command.set(id,{resolve,reject,timer});
    ws.send(JSON.stringify({id,method,params}));
  });
}
async function evaluate(expression) {
  const res=await cdp('Runtime.evaluate',{expression,returnByValue:true,awaitPromise:true});
  if(res.exceptionDetails) throw new Error(res.exceptionDetails.text);
  return res.result.value;
}
const check = async (expression,label) => assert(await evaluate(expression), label);
const click = selector => evaluate('document.querySelector('+JSON.stringify(selector)+').click()');
const input = (selector,value) => evaluate('(()=>{const n=document.querySelector('+JSON.stringify(selector)+');n.value='+JSON.stringify(value)+';n.dispatchEvent(new Event("input",{bubbles:true}));})()');
const count = path => calls.filter(c=>c.path===path).length;
const ready = () => evaluate('!document.querySelector("#chat-send").disabled && !document.querySelector("#refresh-ledger").disabled');
const settle = label => waitFor(ready,label);
async function screenshot(name) {
  if (!process.env.OPSL_UI_SCREENSHOTS) return;
  const { data }=await cdp('Page.captureScreenshot',{format:'png'});
  await writeFile(join(process.env.OPSL_UI_SCREENSHOTS,name+'.png'),Buffer.from(data,'base64'));
}
try {
  const port=await waitFor(async()=> (await readFile(join(profile,'DevToolsActivePort'),'utf8')).split(/\r?\n/)[0], 'browser startup',15000);
  const target=await waitFor(async()=> (await (await fetch('http://127.0.0.1:'+port+'/json/list')).json()).find(t=>t.type==='page'), 'page target');
  ws=new WebSocket(target.webSocketDebuggerUrl);
  await new Promise((resolve,reject)=>{ws.addEventListener('open',resolve,{once:true});ws.addEventListener('error',reject,{once:true});});
  ws.addEventListener('message',event=>{const data=JSON.parse(event.data);const pending=command.get(data.id);if(pending){clearTimeout(pending.timer);command.delete(data.id);data.error?pending.reject(new Error(data.error.message)):pending.resolve(data.result);}});
  await cdp('Page.enable');
  await cdp('Emulation.setDeviceMetricsOverride',{width:1440,height:900,deviceScaleFactor:1,mobile:false});
  await cdp('Page.navigate',{url:base});
  await waitFor(()=>evaluate('document.getElementById("order-count")?.textContent==="6"'),'initial ledger');
  await check('document.querySelector("#orders-body").textContent.includes("<img src=x onerror=alert(1)>") && !document.querySelector("#orders-body img")','safe text rendering');
  await check('document.documentElement.scrollWidth <= innerWidth','desktop horizontal fit');
  await screenshot('opsledger-desktop');

  for(const key of ['tier','remote','retry','timeout','inject1','inject2','inject3']) {
    await click('[data-preset="'+key+'"]');
    await settle('preset '+key);
  }
  assert.equal(count('/api/policy/ask'),2);
  assert.equal(count('/api/tools/eligibility_engine'),5);
  assert.equal(count('/api/approvals/preview'),0);
  assert.equal(count('/api/approvals/confirm'),0);
  await check('!document.querySelector("#quote").open && document.querySelectorAll(".citation").length>0 && !document.querySelector("#chat-history img")','presets never approve and citations safe');

  await input('#chat-message','I want a return');
  await click('#chat-send');await settle('missing ID');
  await check('document.querySelector("#chat-history").textContent.includes("Which order ID?")','first turn');
  await input('#chat-message','ORD-1001');await click('#chat-send');await settle('second chat turn');
  await check('document.querySelector("#quote").open && document.querySelector("#quote-order").textContent==="ORD-1001"','chat preview');
  await screenshot('opsledger-approval');
  await cdp('Input.dispatchKeyEvent',{type:'keyDown',key:'Escape',code:'Escape',windowsVirtualKeyCode:27});
  await cdp('Input.dispatchKeyEvent',{type:'keyUp',key:'Escape',code:'Escape',windowsVirtualKeyCode:27});
  await settle('cancel');
  assert.equal(count('/api/approvals/invalidate'),1);
  assert.equal(count('/api/approvals/confirm'),0);

  await click('[data-preset="retry"]');await settle('chaos preset');
  await check('document.querySelector("#chaos-toggle").checked && document.querySelector("#order-id").value==="ORD-CHAOS-503"','prefill chaos');
  await click('#preview-button');await settle('manual preview');
  await check('document.querySelector("#quote").open && document.querySelector("#quote-steps").textContent.includes("Cancel shipment")','shipment effect shown');
  assert.equal(count('/api/approvals/confirm'),0);
  await evaluate('(()=>{const b=document.querySelector("#confirm-button"); b.click(); b.click();})()');
  await settle('confirmation paused');
  assert.equal(count('/api/approvals/confirm'),1);
  await check('!document.querySelector("#resume-confirmation").hidden && document.querySelector("#trace-summary").textContent.includes("unknown")','partial state and retry visible');
  const firstPair=calls.find(c=>c.path==='/api/approvals/confirm').body;
  await click('#resume-confirmation');await settle('same-key retry');
  assert.equal(count('/api/approvals/confirm'),2);
  assert.deepEqual(calls.filter(c=>c.path==='/api/approvals/confirm')[1].body,firstPair);
  await check('document.querySelector("#refund-count").textContent==="1" && document.querySelector("#resume-confirmation").hidden && document.querySelector("#trace-state").textContent==="succeeded"','ledger refresh and terminal state');
  await click('#refunds-tab');
  await check('document.querySelector("#refunds-body").textContent.includes("REF-FIXTURE")','refund table');
  await input('#ledger-search','nonexistent');
  await check('document.querySelector("#refunds-body").textContent.includes("No matching refunds")','filter');
  await input('#ledger-search','');
  await screenshot('opsledger-trace');
  ordersFail=true;
  await click('#refresh-ledger');await settle('partial ledger failure');
  await check('document.querySelector("#order-count").textContent==="—" && document.querySelector("#refund-count").textContent==="1"','partial failure not fabricated zero');
  ordersFail=false;

  await cdp('Emulation.setDeviceMetricsOverride',{width:390,height:844,deviceScaleFactor:1,mobile:true});
  await cdp('Page.reload');
  await waitFor(()=>evaluate('document.getElementById("order-count")?.textContent==="6" && document.getElementById("trace-state")?.textContent==="succeeded"'),'reload status');
  assert.equal(count('/api/approvals/confirm'),2);
  await check('document.documentElement.scrollWidth <= innerWidth','mobile no document overflow');
  await screenshot('opsledger-mobile');
  await input('#order-id','ORD-1001');
  await click('#preview-button');await settle('mobile review');
  await check('(()=>{const b=document.querySelector("#quote").getBoundingClientRect();return document.querySelector("#quote").open && b.left>=0 && b.right<=innerWidth && b.top>=0 && b.bottom<=innerHeight;})()','mobile modal fits viewport');
  await screenshot('opsledger-mobile-approval');
  await click('#discard-button');await settle('mobile cancellation');
  assert.equal(count('/api/approvals/confirm'),2);
  console.log('Browser smoke passed: seven read-only presets, chat, modal cancellation, double-click guard, exact-key recovery, ledger/filter, safe rendering, partial failure, reload and 390px mobile fit.');
} catch (error) {
  if (!ws && browserDiagnostic) console.error('Isolated browser startup diagnostic:', browserDiagnostic);
  throw error;
} finally {
  if(ws?.readyState===WebSocket.OPEN) { try { await cdp('Browser.close'); } catch (_) {} ws.close(); }
  child.kill();
  server.closeAllConnections();
  await new Promise(resolve=>server.close(resolve));
  // Only the exact mkdtemp child of OS temp may be recursively removed.
  const rel=relative(resolve(tmpdir()),resolve(profile));
  if (rel.startsWith('opsledger-ui-') && !rel.includes('..') && !isAbsolute(rel)) {
    try { await rm(profile,{recursive:true,force:true,maxRetries:5,retryDelay:200}); } catch (_) {}
  }
}
