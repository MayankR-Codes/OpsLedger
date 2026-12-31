// The composer submits one bounded turn. The parent owns all asynchronous actions.
import { useEffect, useRef, useState } from 'react'
import type { Turn } from './types'
import { Message } from './Message'
import { PresetBar, type Scenario } from './PresetBar'
import { Icon } from './Icon'

export function Chat({turns, working, send, run, unresolved, check, retry, policyRead}: {
  turns: Turn[]; working: string; send: (s: string) => void; run: (p: Scenario) => void
  unresolved: boolean; check: () => void; retry: () => void
  policyRead?: () => void
}) {
  const [draft,setDraft] = useState('')
  const feed = useRef<HTMLDivElement>(null)
  const input = useRef<HTMLTextAreaElement>(null)
  useEffect(() => {
    if (feed.current) feed.current.scrollTop = feed.current.scrollHeight
    if (turns.length && !working && document.activeElement === document.body) input.current?.focus()
  }, [turns,working])
  const blocked = !!working || unresolved
  return <section className="panel chat" aria-label="Support chat">
    <div className="heading">
      <div><h2>Support agent</h2><p>Gemini intent · Policy-grounded answers</p></div>
      <span className="badge green">Multi-turn</span>
    </div>
    <PresetBar disabled={blocked} run={run}/>
    <div className="feed" role="log" aria-label="Conversation" ref={feed}>
      {!turns.length && !working && !unresolved && <div className="welcome">
        <span className="mark" aria-hidden="true">O</span>
        <div><b>OpsLedger</b><p>Hi! Ask me about an order, refund eligibility or company policy.
          I’ll use verified records and policy sources. No refund is recorded without your approval.</p></div>
      </div>}
      {turns.map(turn => <Message key={turn.id} turn={turn}/>)}
      {policyRead && !working && <button onClick={policyRead}>Ask as a policy question</button>}
      {working && <p role="status">{working}</p>}
    </div>
    {unresolved && !working && <div className="recovery">
      <button onClick={check}>Check refund status</button>
      <button onClick={retry}>Retry same confirmation</button>
    </div>}
    <form className="compose" onSubmit={event => {
      event.preventDefault()
      if (!blocked && draft.trim()) { send(draft.trim()); setDraft('') }
    }}>
      <div className="composer">
        <textarea ref={input} rows={draft.includes('\n') ? 3 : 1} maxLength={600} aria-label="Message" placeholder="Ask about an order or policy…"
          value={draft} onChange={e => setDraft(e.target.value)} onKeyDown={e => {
            if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
              e.preventDefault()
              e.currentTarget.form?.requestSubmit()
            }
          }}/>
        <button type="submit" className="primary" disabled={blocked || !draft.trim()}>Send<Icon name="send"/></button>
      </div>
      <small>Text messages cannot authorize refunds.</small>
    </form>
  </section>
}
