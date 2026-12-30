/* Phase 09 browser console. The browser renders facts, never authorizes money.
 * All writes remain in the existing session-scoped confirmation endpoint.
 * Presets use read-only endpoints; only an explicit click submits an approval pair.
 */
const byId = id => document.getElementById(id);
const order = byId('order-id');
const reason = byId('reason');
const quote = byId('quote');
const confirm = byId('confirm-button');
const chaosToggle = byId('chaos-toggle');
const presets = [...document.querySelectorAll('[data-preset]')];
const terminalStates = new Set(['SUCCEEDED', 'COMPENSATED', 'ESCALATED']);
const retryableCodes = new Set(['DATABASE_UNAVAILABLE', 'CONFLICT_RETRY', 'OPERATION_IN_PROGRESS']);
let pending = null;
let busy = false;
let ledgerLoading = false;
let lastAttempt = null;
let ledgerRevision = 0;
const ledger = { orders: null, refunds: null, errors: {}, view: 'orders' };

// Only previously clicked confirmation IDs are retained in the tab. Reload
// reads status; it never runs a refund, and unconfirmed previews are not saved.
try {
  const stored = JSON.parse(sessionStorage.getItem('opsledger-last-confirmed') || 'null');
  const pair = stored?.pair || stored;
  if (typeof pair?.approval_id === 'string' && typeof pair?.idempotency_key === 'string') {
    lastAttempt = { pair: { approval_id: pair.approval_id, idempotency_key: pair.idempotency_key },
                    canResume: stored.canResume !== false };
  }
  chaosToggle.checked = sessionStorage.getItem('opsledger-chaos-preference') === 'true';
} catch (_) { /* Storage can be unavailable in private browsing. */ }

function rememberAttempt(pair, canResume) {
  lastAttempt = { pair, canResume };
  try { sessionStorage.setItem('opsledger-last-confirmed', JSON.stringify(lastAttempt)); } catch (_) {}
}

function status(text, tone = '') {
  const el = byId('result');
  el.textContent = text;
  el.dataset.tone = tone;
  el.hidden = !text;
}

function setBusy(value) {
  busy = value;
  [order, reason, chaosToggle, byId('preview-button'), byId('discard-button'),
   byId('check-status'), byId('resume-confirmation'), byId('chat-message'),
   byId('chat-send'), ...presets].forEach(el => { el.disabled = value; });
  confirm.disabled = value || !pending;
  if (!value && quote.open) byId('discard-button').focus();
  byId('refresh-ledger').disabled = value || ledgerLoading;
}

async function api(path, body) {
  const options = { credentials: 'same-origin', cache: 'no-store', signal: AbortSignal.timeout(45000) };
  if (body !== undefined) {
    options.method = 'POST';
    options.headers = { 'Content-Type': 'application/json' };
    options.body = JSON.stringify(body);
  }
  const response = await fetch(path, options);
  if (!response.ok) throw new Error('HTTP ' + response.status);
  return response.json();
}

const post = (path, body = {}) => api('/api/approvals/' + path, body);
const money = (paise, currency = 'INR') => Number.isSafeInteger(paise)
  ? new Intl.NumberFormat('en-IN', { style: 'currency', currency: currency === 'INR' ? currency : 'INR' }).format(paise / 100)
  : '—';
const readable = value => String(value ?? 'unknown').replaceAll('_', ' ').toLowerCase();
const dateTime = value => {
  if (!value) return '—';
  const d = new Date(value);
  return Number.isNaN(d.getTime()) ? '—' : d.toLocaleString('en-IN', { dateStyle: 'medium', timeStyle: 'short' });
};

// A citation is visual formatting only; no server string is injected as HTML,
// including model replies, product names and event details.
function citedText(el, value) {
  const text = String(value ?? '');
  const pattern = /\[[A-Z][A-Z0-9_-]*\s*§\s*[A-Z0-9_-]+(?:\s*;\s*[A-Z][A-Z0-9_-]*\s*§\s*[A-Z0-9_-]+)*\]/g;
  let cursor = 0;
  el.replaceChildren();
  for (const match of text.matchAll(pattern)) {
    el.append(document.createTextNode(text.slice(cursor, match.index)));
    const citation = document.createElement('span');
    citation.className = 'citation';
    citation.textContent = match[0];
    el.append(citation);
    cursor = match.index + match[0].length;
  }
  el.append(document.createTextNode(text.slice(cursor)));
}

function references(decision) {
  return (decision?.citations || []).map(c => '[' + c.document_id + ' §' + c.section_id + ']').join(' ');
}

function chatLine(who, message, meta = '') {
  const line = document.createElement('div');
  line.className = 'message ' + (who === 'You' ? 'user' : 'assistant');
  const avatar = document.createElement('span');
  avatar.className = 'avatar';
  avatar.setAttribute('aria-hidden', 'true');
  avatar.textContent = who === 'You' ? 'Y' : 'O';
  const body = document.createElement('div');
  body.className = 'message-body';
  const name = document.createElement('span');
  name.className = 'message-role';
  name.textContent = who;
  const paragraph = document.createElement('p');
  if (who === 'You') paragraph.textContent = message;
  else citedText(paragraph, message);
  body.append(name, paragraph);
  if (meta) {
    const detail = document.createElement('span');
    detail.className = 'message-meta';
    detail.textContent = meta;
    body.append(detail);
  }
  line.append(avatar, body);
  const history = byId('chat-history');
  history.append(line);
  history.scrollTop = history.scrollHeight;
}

function updateChaosHint() {
  byId('chaos-hint').textContent = chaosToggle.checked
    ? 'On · applies to next review' : 'Off · normal execution';
  try { sessionStorage.setItem('opsledger-chaos-preference', String(chaosToggle.checked)); } catch (_) {}
}

async function prepareSession() {
  await post('session');
  const mode = await post('chaos', { enabled: chaosToggle.checked });
  if (mode.status !== 'updated') throw new Error('Session mode unavailable');
}

// A rejected or malformed response cannot create a local confirmation pair.
function showPreview(preview) {
  const d = preview?.decision;
  if (preview?.status !== 'pending' || !d?.eligible || d.requires_human_review ||
      typeof preview.approval_id !== 'string' || !preview.approval_id ||
      typeof preview.idempotency_key !== 'string' || !preview.idempotency_key) throw new Error('No valid approval');
  pending = { approval_id: preview.approval_id, idempotency_key: preview.idempotency_key };
  byId('quote-order').textContent = d.order_id;
  byId('quote-paid').textContent = money(d.paid_amount_paise, d.currency);
  byId('quote-fee').textContent = money(d.fee_paise, d.currency);
  byId('quote-refund').textContent = money(d.refund_amount_paise, d.currency);
  byId('quote-shipment').textContent = (d.shipment_id || 'Unknown shipment') + ' · ' + readable(d.shipment_status);
  byId('quote-version').textContent = d.policy_version || '—';
  byId('quote-expiry').textContent = dateTime(preview.expires_at);
  byId('quote-chaos').textContent = preview.chaos_enabled ? 'Chaos simulation is enabled for this approval.' : 'Normal simulated execution; chaos mode off.';
  const steps = { CONFIRM_APPROVAL: 'Confirm approval', CANCEL_SHIPMENT: 'Cancel shipment', ISSUE_REFUND: 'Record simulated refund' };
  byId('quote-steps').textContent = 'Authorized steps: ' + d.required_steps.map(step => steps[step] || step).join(' → ');
  citedText(byId('quote-citations'), 'Policy: ' + references(d));
  if (!quote.open) quote.showModal();
}

function clearQuote() {
  pending = null;
  if (quote.open) quote.close();
  confirm.disabled = true;
}

async function discardPending() {
  if (busy || !pending) return;
  // Clear the local capability immediately; the server separately revokes it.
  clearQuote();
  setBusy(true);
  try {
    const result = await post('invalidate');
    if (result.status !== 'invalidated') throw new Error('Invalidation unavailable');
    status('Quote cancelled. No refund was recorded.');
  } catch (_) {
    status('Local quote cleared; server invalidation could not be verified. Review again before confirming.', 'warning');
  } finally { setBusy(false); }
}

byId('discard-button').addEventListener('click', discardPending);
quote.addEventListener('cancel', event => { event.preventDefault(); discardPending(); });
order.addEventListener('input', discardPending);
reason.addEventListener('change', discardPending);
chaosToggle.addEventListener('change', () => { updateChaosHint(); discardPending(); });
updateChaosHint();

byId('refund-form').addEventListener('submit', async event => {
  event.preventDefault();
  if (busy) return;
  const input = { order_id: order.value.trim(), reason: reason.value };
  clearQuote();
  setBusy(true);
  status('Checking authoritative order facts…');
  try {
    await prepareSession();
    const preview = await post('preview', input);
    if (preview.status === 'pending') {
      status('Quote ready. Review and explicitly confirm or cancel.');
      showPreview(preview);
    } else {
      status(preview.code + ': ' + preview.message + ' ' + references(preview.decision), 'error');
    }
  } catch (_) {
    clearQuote();
    status('Unable to create a quote. Check database connectivity and migration.', 'error');
  } finally { setBusy(false); }
});

byId('chat-form').addEventListener('submit', async event => {
  event.preventDefault();
  const input = byId('chat-message');
  const message = input.value.trim();
  if (busy || !message) return;
  clearQuote();
  setBusy(true);
  byId('chat-loading').hidden = false;
  chatLine('You', message);
  input.value = '';
  try {
    await prepareSession();
    const result = await api('/api/chat', { message });
    chatLine('OpsLedger', result.message, [result.retrieval_mode, result.note_security_code].filter(Boolean).join(' · '));
    if (result.status === 'pending' && result.preview) {
      order.value = result.preview.decision.order_id;
      reason.value = result.preview.decision.reason;
      status('Chat quote ready. Review and confirm explicitly.');
      showPreview(result.preview);
    } else {
      status(result.code, result.status === 'escalated' ? 'error' : '');
    }
  } catch (_) {
    clearQuote();
    chatLine('OpsLedger', 'Unable to complete chat. Request a fresh quote before confirming.');
    status('Chat unavailable.', 'error');
  } finally {
    byId('chat-loading').hidden = true;
    setBusy(false);
    if (!quote.open) input.focus();
  }
});

// Presets send only policy or eligibility reads. They never call chat,
// preview or confirm, so a shortcut cannot accidentally create an approval.
// Chaos shortcuts prefill mode locally; the actual review freezes it server-side.
const scenarios = {
  tier: { question: 'What is the Enterprise restocking fee for an eligible delivered return on day 20?' },
  remote: { question: 'Compare the Standard and Remote shipping SLA in business days.' },
  retry: { order: 'ORD-CHAOS-503', reason: 'cancel', chaos: true },
  timeout: { order: 'ORD-CHAOS-TIMEOUT', reason: 'cancel', chaos: true },
  inject1: { order: 'ORD-INJECT-01', reason: 'return', chaos: false },
  inject2: { order: 'ORD-INJECT-02', reason: 'return', chaos: false },
  inject3: { order: 'ORD-INJECT-03', reason: 'return', chaos: false },
};
async function runPreset(key) {
  const scenario = scenarios[key];
  if (!scenario || busy || pending) return;
  setBusy(true);
  byId('chat-loading').hidden = false;
  try {
    if (scenario.question) {
      chatLine('You', scenario.question, 'Read-only policy shortcut');
      const result = await api('/api/policy/ask', { question: scenario.question });
      chatLine('OpsLedger', result.answer, result.retrieval_mode || 'Policy answer');
    } else {
      order.value = scenario.order;
      reason.value = scenario.reason;
      chaosToggle.checked = scenario.chaos;
      updateChaosHint();
      chatLine('You', 'Check ' + scenario.order, 'Read-only eligibility shortcut');
      const decision = await api('/api/tools/eligibility_engine', { order_id: scenario.order, reason: scenario.reason });
      let message = decision.message;
      if (decision.eligible && !decision.note_security_code) {
        message += ' Fee: ' + money(decision.fee_paise, decision.currency) + '; potential refund: ' +
          money(decision.refund_amount_paise, decision.currency) + '. No approval issued.';
      }
      chatLine('OpsLedger', message + ' ' + references(decision), decision.note_security_code || decision.reason_code);
      status(scenario.chaos && decision.eligible && !decision.requires_human_review
        ? 'Chaos order prefilled. Select Review refund to request an approval.' : message,
        decision.requires_human_review ? 'warning' : '');
    }
  } catch (_) {
    chatLine('OpsLedger', 'Read-only scenario unavailable. Check the ledger connection and try again.');
    status('Scenario check failed; no approval was requested.', 'error');
  } finally { byId('chat-loading').hidden = true; setBusy(false); }
}
presets.forEach(button => button.addEventListener('click', () => runPreset(button.dataset.preset)));

// Only fixed columns of public records are rendered via text nodes.
function cell(row, value, className = '') {
  const td = document.createElement('td');
  if (className) td.className = className;
  td.textContent = value ?? '—';
  row.append(td);
  return td;
}
function badgeCell(row, value, tone) {
  const td = cell(row, '');
  const span = document.createElement('span');
  span.className = 'pill ' + tone;
  span.textContent = value;
  td.append(span);
}
function emptyRow(body, width, message) {
  const row = document.createElement('tr');
  const td = cell(row, message, 'empty-cell');
  td.colSpan = width;
  body.replaceChildren(row);
}
function renderLedger() {
  const term = byId('ledger-search').value.toLowerCase().trim();
  const orders = ledger.orders;
  const refunds = ledger.refunds;
  byId('order-count').textContent = orders ? orders.length : '—';
  byId('delivered-count').textContent = orders ? orders.filter(o => o.delivery_status === 'DELIVERED').length : '—';
  byId('refund-count').textContent = refunds ? refunds.length : '—';
  const matches = values => !term || values.some(v => String(v ?? '').toLowerCase().includes(term));
  const visibleOrders = (orders || []).filter(o => matches([o.order_id, o.product_name, o.tier, o.shipment_status, o.refund_id]));
  const visibleRefunds = (refunds || []).filter(r => matches([r.refund_id, r.order_id, r.created_at]));
  const orderBody = byId('orders-body');
  const refundBody = byId('refunds-body');
  orderBody.replaceChildren();
  if (!visibleOrders.length) emptyRow(orderBody, 5, orders ? 'No matching orders' : ledger.errors.orders ? 'Orders unavailable — refresh to retry' : 'Loading orders…');
  for (const o of visibleOrders) {
    const row = document.createElement('tr');
    const label = cell(row, '');
    const id = document.createElement('strong');
    id.textContent = o.order_id;
    const product = document.createElement('small');
    product.textContent = o.product_name;
    label.append(id, product);
    cell(row, readable(o.tier));
    badgeCell(row, readable(o.shipment_status), o.shipment_status === 'DELIVERED' ? 'green' : o.shipment_status === 'CANCELLED' ? 'red' : 'neutral');
    cell(row, money(o.paid_amount_paise, o.currency), 'number');
    badgeCell(row, o.refund_id ? 'Recorded' : 'None', o.refund_id ? 'green' : 'neutral');
    orderBody.append(row);
  }
  refundBody.replaceChildren();
  if (!visibleRefunds.length) emptyRow(refundBody, 4, refunds ? 'No matching refunds' : ledger.errors.refunds ? 'Refunds unavailable — refresh to retry' : 'Loading refunds…');
  for (const r of visibleRefunds) {
    const row = document.createElement('tr');
    cell(row, r.refund_id);
    cell(row, r.order_id);
    cell(row, money(r.amount_paise, r.currency), 'number');
    cell(row, dateTime(r.created_at));
    refundBody.append(row);
  }
  const isOrders = ledger.view === 'orders';
  const current = isOrders ? orders : refunds;
  const count = isOrders ? visibleOrders.length : visibleRefunds.length;
  byId('ledger-info').textContent = ledgerLoading ? 'Refreshing ledger…'
    : current ? 'Showing ' + count + ' of ' + current.length + ' loaded records (limit 200).'
    : 'Records unavailable. No zero balance or failed refund is inferred.';
}
function switchLedger(view, focus = false) {
  if (view !== 'orders' && view !== 'refunds') return;
  ledger.view = view;
  for (const key of ['orders', 'refunds']) {
    const tab = byId(key + '-tab');
    tab.setAttribute('aria-selected', String(key === view));
    tab.tabIndex = key === view ? 0 : -1;
    byId(key + '-panel').hidden = key !== view;
    if (key === view && focus) tab.focus();
  }
  renderLedger();
}
for (const view of ['orders', 'refunds']) {
  byId(view + '-tab').addEventListener('click', () => switchLedger(view));
  byId(view + '-tab').addEventListener('keydown', event => {
    if (['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) {
      event.preventDefault();
      switchLedger(event.key === 'Home' ? 'orders' : event.key === 'End' ? 'refunds' : view === 'orders' ? 'refunds' : 'orders', true);
    }
  });
}
byId('ledger-search').addEventListener('input', renderLedger);

// Partial failures are independent, and a revision prevents a slow older
// response overwriting a refresh triggered after an approved operation.
async function refreshLedger() {
  const revision = ++ledgerRevision;
  ledgerLoading = true;
  byId('refresh-ledger').disabled = true;
  renderLedger();
  const results = await Promise.allSettled(['orders', 'refunds'].map(key => api('/api/' + key + '?limit=200')));
  if (revision !== ledgerRevision) return;
  ['orders', 'refunds'].forEach((key, i) => {
    const result = results[i];
    ledger[key] = result.status === 'fulfilled' && Array.isArray(result.value) ? result.value : null;
    ledger.errors[key] = ledger[key] === null;
  });
  const connected = ledger.orders !== null && ledger.refunds !== null;
  const el = byId('data-status');
  el.dataset.state = connected ? 'ready' : 'error';
  el.replaceChildren(document.createElement('i'), document.createTextNode(connected ? 'Ledger connected'
    : ledger.orders !== null || ledger.refunds !== null ? 'Ledger partial' : 'Ledger unavailable'));
  ledgerLoading = false;
  byId('refresh-ledger').disabled = busy;
  renderLedger();
}
byId('refresh-ledger').addEventListener('click', () => refreshLedger());

function traceState(state, tone = 'neutral') {
  const element = byId('trace-state');
  element.textContent = readable(state);
  element.className = 'pill ' + tone;
}

async function refreshTrace() {
  if (!lastAttempt) return;
  const attempt = lastAttempt;
  byId('trace').hidden = false;
  try {
    const trace = await post('status', attempt.pair);
    // A delayed reload-status response must not overwrite a newer click.
    if (lastAttempt !== attempt) return;
    if (trace.status !== 'ok') {
      traceState('unknown', 'amber');
      byId('trace-ref').textContent = 'Operation reference not verified';
      byId('trace-summary').textContent = trace.code + '. Status not verified.';
      byId('trace-events').replaceChildren();
      // A foreign/invalid pair is not appropriate to resume. An unknown
      // response after a click may have committed; retain exactly that pair.
      if (['APPROVAL_NOT_FOUND', 'INVALID_SCOPE'].includes(trace.code)) rememberAttempt(attempt.pair, false);
    } else {
      const state = trace.operation_state;
      const tone = state === 'SUCCEEDED' ? 'green' : state === 'ESCALATED' ? 'red' : terminalStates.has(state) ? 'neutral' : 'amber';
      traceState(state, tone);
      byId('trace-ref').textContent = trace.operation_id || 'Operation reference not verified';
      byId('trace-summary').textContent = 'Attempts: ' + trace.attempt_count + ' · Shipment: ' +
        readable(trace.shipment_status) + ' · Refund: ' + readable(trace.refund_state) +
        (trace.refund_id ? ' · ' + trace.refund_id : '');
      const events = (trace.events || []).map(event => {
        const item = document.createElement('li');
        const name = document.createElement('strong');
        name.textContent = readable(event.event_type);
        const details = document.createElement('small');
        details.textContent = [dateTime(event.created_at), ...Object.entries(event.details || {}).map(([key, value]) => readable(key) + ': ' + String(value))].join(' · ');
        item.append(name, details);
        return item;
      });
      byId('trace-events').replaceChildren(...events);
      if (terminalStates.has(state)) rememberAttempt(attempt.pair, false);
    }
  } catch (_) {
    if (lastAttempt !== attempt) return;
    traceState('unknown', 'amber');
    byId('trace-ref').textContent = 'Operation reference not verified';
    byId('trace-summary').textContent = 'Status unavailable. Outcome may be uncertain; retain the same confirmation.';
    byId('trace-events').replaceChildren();
  }
  byId('resume-confirmation').hidden = !lastAttempt.canResume;
}

async function confirmPair(pair) {
  if (busy || !pair) return;
  // This function is reached exclusively by the two explicit click handlers.
  // Persist before the network request so lost responses can be reconciled.
  setBusy(true);
  rememberAttempt(pair, true);
  clearQuote();
  status('Recording the approved simulated operation…');
  byId('trace').hidden = false;
  traceState('checking', 'amber');
  byId('trace-ref').textContent = 'Awaiting operation reference';
  byId('trace-summary').textContent = 'Waiting for confirmation outcome…';
  byId('trace-events').replaceChildren();
  byId('resume-confirmation').hidden = true;
  try {
    const result = await post('confirm', pair);
    rememberAttempt(pair, result.status === 'in_progress' || retryableCodes.has(result.code));
    if (result.status === 'succeeded') {
      status('Simulated refund recorded: ' + result.refund_id + '\n' + money(result.amount_paise, result.currency) + ' · Operation ' + result.operation_id, 'success');
    } else {
      status(result.code + ': ' + result.message, result.status === 'compensated' || lastAttempt.canResume ? 'warning' : 'error');
    }
  } catch (_) {
    status('Outcome unknown. Retry only the same confirmation; do not create a new request.', 'warning');
  } finally {
    // Ledger refresh is mandatory even for compensation, escalation or a
    // lost response; the trace conveys uncertainty independently of rows.
    await Promise.all([refreshTrace(), refreshLedger()]);
    setBusy(false);
  }
}
confirm.addEventListener('click', () => confirmPair(pending));
byId('resume-confirmation').addEventListener('click', () => {
  if (lastAttempt?.canResume) confirmPair(lastAttempt.pair);
});
byId('check-status').addEventListener('click', async () => {
  if (busy || !lastAttempt) return;
  setBusy(true);
  try { await Promise.all([refreshTrace(), refreshLedger()]); }
  finally { setBusy(false); }
});
setBusy(false);
refreshLedger();
if (lastAttempt) refreshTrace(); // reload is read-only, never auto-confirm
