// One screen and one session. The backend owns conversation memory, quote
// validity, arithmetic and execution. React only tracks what the visitor sees.
import { useEffect, useRef, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { createApi, explain, money } from './api'
import { recovered, remember, restore, trace } from './recovery'
import type { Attempt, Connection, Entry, Execution, Operation, Preview, Quote, Turn } from './types'
import type { Scenario } from './PresetBar'
import { Header } from './Header'
import { Chat } from './Chat'
import { ApprovalDialog } from './ApprovalDialog'
import { RefundReview, type Draft } from './RefundReview'
import { RecordsPanel, type Records } from './RecordsPanel'
import { ActivityLog } from './ActivityLog'
import { Footer } from './Footer'
import './tokens.css'
import './console.css'

function App() {
  const [page, setPage] = useState('Chat')
  const [connection, setConnection] = useState<Connection>('Waking up')
  const [slow, setSlow] = useState(false)
  const [entries, setEntries] = useState<Entry[]>([])
  const [turns, setTurns] = useState<Turn[]>([])
  const [working, setWorking] = useState('')
  const [policyFallback, setPolicyFallback] = useState('')
  const [chaos, setChaos] = useState(false)
  const [draft, setDraft] = useState<Draft>({order:'', reason:'refund'})
  const [quote, setQuote] = useState<Quote | null>(null)
  const [pending, setPending] = useState<Attempt | null>(restore)
  const [retrying, setRetrying] = useState(false)
  const [data, setData] = useState<Records>({orders:[], refunds:[], changed:new Set()})
  const [loading, setLoading] = useState(true)
  const serial = useRef(0)
  const lock = useRef(false)
  const reading = useRef(0)
  const pinging = useRef(false)
  const [api] = useState(() => createApi(entry => setEntries(old => [entry,...old].slice(0,150))))

  function say(text: string, extra: Partial<Turn> = {}) {
    const id = ++serial.current
    setTurns(old => [...old, {id, text, ...extra}])
  }

  // A synchronous guard closes the gap before React commits disabled controls.
  async function run(action: () => Promise<void>) {
    if (lock.current) return
    lock.current = true
    setWorking('Working')
    try { await action() }
    catch (err) { setPage('Chat'); say(explain(err), {label:'Failed'}) }
    finally {
      // Refresh both projections after every action, even a refusal or lost response.
      // The sequence number in refresh prevents slow reads from reverting newer rows.
      void refresh()
      lock.current = false
      setWorking('')
    }
  }

  async function ping() {
    if (pinging.current) return
    pinging.current = true
    const timer = window.setTimeout(() => { setSlow(true); setConnection('Waking up') }, 2500)
    try {
      const result = await api.health()
      setConnection(result.status === 'ok' ? 'Online' : 'Offline')
    } catch { setConnection('Offline') }
    finally { clearTimeout(timer); setSlow(false); pinging.current = false }
  }

  async function refresh() {
    const n = ++reading.current
    setLoading(true)
    const [orders,refunds] = await Promise.allSettled([api.orders(),api.refunds()])
    if (n !== reading.current) return // an older read cannot overwrite post-confirmation data
    setData(old => {
      const changed = new Set<string>()
      const next = orders.status === 'fulfilled' ? orders.value : old.orders
      const posted = refunds.status === 'fulfilled' ? refunds.value : old.refunds
      for (const row of next) {
        const prior = old.orders.find(o => o.order_id === row.order_id)
        if (prior && JSON.stringify(prior) !== JSON.stringify(row)) changed.add('o' + row.order_id)
      }
      if (n > 1 && !old.refundsError) for (const row of posted) {
        if (!old.refunds.some(r => r.refund_id === row.refund_id)) changed.add('r' + row.order_id)
      }
      return { orders:next, refunds:posted, changed,
        ordersError: orders.status === 'rejected' ? explain(orders.reason) : undefined,
        refundsError: refunds.status === 'rejected' ? explain(refunds.reason) : undefined }
    })
    setLoading(false)
  }

  useEffect(() => {
    void ping()
    void run(async () => {
      try {
        await api.ready()
        const history = await api.history()
        serial.current = Math.max(0, ...history.turns.map(turn => turn.id))
        setChaos(history.chaos_enabled)
        setTurns(history.turns)
        setEntries(history.entries)
      } catch {
        // History is an optional startup read, not a user chat turn. A new
        // session or temporary outage should leave the welcome screen intact.
        // Connection/ledger status and subsequent action errors remain visible.
      }
      if (pending) await settle(pending, undefined, true)
    })
    const interval = window.setInterval(ping, 30000)
    return () => clearInterval(interval)
  }, [])
  useEffect(() => {
    if (!data.changed.size) return
    const timer = window.setTimeout(() => setData(old => ({...old,changed:new Set()})),1500)
    return () => clearTimeout(timer)
  }, [data.changed])

  async function changeMode(enabled: boolean) {
    await api.ready()
    const mode = await api.chaos(enabled)
    if (mode.status !== 'updated' || mode.enabled !== enabled) throw new Error('Chaos Mode could not be verified.')
    setChaos(enabled)
  }

  async function review(preview: Preview) {
    const d = preview.decision
    if (preview.status !== 'pending') {
      const refused = preview.code.includes('REFUSED') || (d && !d.requires_human_review)
      say(preview.message, {label: refused ? 'Refused' : 'Escalated', citations:d?.citations})
      return
    }
    if (!d?.eligible || d.requires_human_review || !preview.approval_id || !preview.idempotency_key ||
        d.paid_amount_paise == null || d.refund_amount_paise == null || d.fee_paise == null || !d.currency || !d.citations.length)
      throw new Error('Incomplete approval details. Request a new quote.')
    setChaos(preview.chaos_enabled)
    const facts = await api.lookup(d.order_id)
    if (facts.status !== 'ok' || facts.order.order_id !== d.order_id)
      throw new Error('Customer account could not be verified. Request a new quote.')
    say(d.message, {citations:d.citations})
    setQuote({decision:d, customer:facts.order.account_id, chaos:preview.chaos_enabled,
      pair:{approval_id:preview.approval_id, idempotency_key:preview.idempotency_key}})
  }

  async function send(message: string) {
    setPolicyFallback('')
    say(message,{user:true})
    // Stateless policy search can still be available during a ticket DB outage.
    // Never silently reinterpret a failed chat request as a different action.
    try { await api.ready() }
    catch (err) {
      if (message.length >= 3) setPolicyFallback(message)
      throw err
    }
    const answer = await api.chat(message)
    if (['MODEL_UNAVAILABLE','DATABASE_UNAVAILABLE'].includes(answer.code) && message.length >= 3)
      setPolicyFallback(message)
    if (answer.preview) return review(answer.preview)
    say(answer.message, {claims:answer.claims, evidence:answer.evidence,
      label: answer.code === 'POLICY_ABSTAINED' ? 'Abstained' :
      answer.code.includes('REFUSED') || answer.code === 'UNTRUSTED_MODEL_OUTPUT' ? 'Refused' :
      answer.status === 'escalated' ? 'Escalated' : undefined})
  }

  async function readPolicy(question: string) {
    setPolicyFallback('')
    try { await api.ready() } catch { /* keep stateless policy reads available */ }
    const answer = await api.policy(question)
    say(answer.answer, {claims:answer.claims, evidence:answer.evidence,
      label:answer.abstained ? 'Abstained' : undefined})
  }

  // Manual reviews and scenario previews share the same approval guard as chat.
  async function requestReview(input: Draft, simulate = false) {
    setPage('Chat')
    setPolicyFallback('')
    say('Review ' + input.order + ' · ' + input.reason, {user:true})
    if (simulate) await changeMode(true)
    else await api.ready()
    await review(await api.preview(input.order, input.reason))
  }

  async function scenario(p: Scenario) {
    if (p.kind === 'policy') {
      setPolicyFallback('')
      say(p.question, {user:true})
      return readPolicy(p.question)
    }
    const input: Draft = {order:p.detail, reason:p.kind === 'chaos' ? 'cancel' : 'return'}
    setDraft(input)
    await requestReview(input, p.kind === 'chaos')
  }

  async function cancel() {
    setQuote(null)
    if (retrying) { setRetrying(false); say('Retry cancelled. The previous result still needs checking.'); return }
    const result = await api.invalidate()
    if (result.status !== 'invalidated') throw new Error('Approval cancellation could not be verified. No confirmation was sent.')
    say('Cancelled. Nothing was changed.')
  }

  // Status reads are safe to repeat. A lost HTTP response never schedules a
  // second confirmation. The user must review and click again with the same pair.
  async function settle(attempt: Attempt, result?: Execution, restored = false) {
    const unknown = !result || result.status === 'in_progress' ||
      ['DATABASE_UNAVAILABLE','CONFLICT_RETRY'].includes(result.code)
    if (unknown) setWorking('Result unknown, checking')
    let op: Operation | undefined
    for (let i = 0; i < (unknown ? 3 : 1); i++) {
      if (i) await new Promise(resolve => setTimeout(resolve, 1000))
      try { op = await api.status(attempt.pair) } catch { break }
      if (op.status === 'ok') {
        const events = trace(op)
        setEntries(old => [...events.reverse(), ...old.filter(e => !events.some(v => v.id === e.id))].slice(0,150))
      }
      if (recovered(op) || op.code === 'APPROVAL_NOT_FOUND') break
    }
    if (op?.events.some(e => e.event_type === 'TRANSIENT_503') &&
        op.events.some(e => e.event_type === 'REFUND_ATTEMPT' && e.details.attempt === 2))
      say('The first refund attempt returned 503. The server retried the request (attempt 2 of 3).')
    if (op?.events.some(e => e.event_type === 'REFUND_RESPONSE_TIMEOUT') &&
        op.events.some(e => e.event_type === 'REFUND_RECONCILED'))
      say('The refund response timed out. The server checked the ledger.')
    const outcome = op && recovered(op)
    if (result?.status === 'succeeded' && result.refund_id && result.amount_paise != null && result.currency)
      say('Refund approved · ' + money(result.amount_paise,result.currency), {label:'Refunded'})
    else if (outcome) say(outcome.text,{...outcome,restored})
    else if (result && !unknown && result.status !== 'succeeded')
      say(result.message, {label:result.status === 'rejected' ? 'Refused' :
        result.status === 'compensated' ? 'Compensated' : 'Escalated'})
    else {
      say('Result unknown. Check the status before retrying this confirmation or seek human review.')
      return
    }
    setPending(null)
    remember(null)
  }

  async function approve(q: Quote) {
    setQuote(null)
    setRetrying(false)
    const attempt = {pair:q.pair, decision:q.decision, customer:q.customer, chaos:q.chaos}
    setPending(attempt)
    if (!remember(attempt)) say('Tab storage is unavailable. Keep this page open until the result is known.')
    let result: Execution | undefined
    try { result = await api.confirm(q.pair) } catch (err) { say(explain(err)) }
    await settle(attempt,result)
  }

  return <div className="shell">
    <Header connection={connection} chaos={chaos} check={() => { void ping(); void refresh() }}
      ledger={loading ? 'loading' : data.ordersError || data.refundsError ? 'unavailable' : 'connected'}/>
    {slow && <div className="banner">Server is waking up. This can take a minute.</div>}
    <div className="intro">
      <div><h1>Support workspace</h1><p>Review orders, resolve policy questions and approve simulated refunds.</p></div>
      <span>Synthetic data · No real payments</span>
    </div>
    <nav aria-label="Workspace">{['Chat','Records','Activity'].map(name =>
      <button key={name} aria-pressed={page === name} onClick={() => setPage(name)}>{name}</button>)}</nav>
    <main data-page={page}>
      <Chat turns={turns} working={working} send={s => run(() => send(s))} run={p => run(() => scenario(p))}
        policyRead={policyFallback ? () => run(() => readPolicy(policyFallback)) : undefined}
        unresolved={!!pending} check={() => pending && run(() => settle(pending))}
        retry={() => { if (pending) { setRetrying(true); setQuote(pending) } }}/>
      <aside>
        <RefundReview draft={draft} change={setDraft} chaos={chaos} disabled={!!working || !!pending}
          toggle={() => run(() => changeMode(!chaos))} submit={() => run(() => requestReview(draft))}/>
        <RecordsPanel data={data} refresh={refresh} loading={loading} disabled={!!working || !!pending}
          select={order => setDraft({order, reason:'refund'})}/>
        <ActivityLog entries={entries}/>
      </aside>
    </main>
    <Footer/>
    {quote && <ApprovalDialog quote={quote} disabled={!!working}
      cancel={() => run(cancel)} approve={() => run(() => approve(quote))}/>}
  </div>
}

createRoot(document.getElementById('root')!).render(<App/>)
