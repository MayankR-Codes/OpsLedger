// Public policy answers carry exact passage IDs. Render the captured text
// as plain React nodes, and never guess a source by its document name.
import { useId, useState } from 'react'
import type { PolicyClaim, PolicyEvidence, Turn } from './types'
import { ResultStamp } from './ResultStamp'

function CitedClaim({claim, evidence}: {claim: PolicyClaim; evidence: PolicyEvidence[]}) {
  const [selected, setSelected] = useState<string | null>(null)
  const panelId = useId()
  const sources = (claim.passage_ids || []).map(id => evidence.find(p => p.passage_id === id))
  // Older API responses may have only section labels. Keep those readable;
  // do not make them clickable without a verified passage snapshot.
  const complete = sources.length > 0 && sources.every(p => p && typeof p.text === 'string')
  const active = complete ? sources.find(p => p?.passage_id === selected) : undefined
  return <div className="policy-claim">
    {claim.text}{' '}
    {complete ? <span className="claim-links">[{sources.map((p,i) => p && <span key={p.passage_id}>
      {i > 0 && '; '}
      <button type="button" className="citation-link" aria-expanded={selected === p.passage_id}
        aria-label={'Show source ' + p.document_id + ' §' + p.section_id + ', chunk ' + p.passage_id}
        aria-controls={panelId}
        onClick={() => setSelected(old => old === p.passage_id ? null : p.passage_id)}>
        {p.document_id} §{p.section_id}
      </button>
    </span>)}]</span> : <cite>[{claim.citations.join('; ')}]</cite>}
    <div id={panelId} hidden={!active} className="citation-panel">
      {active && <>
        <h3>{active.title} §{active.section_id}</h3>
        <p className="source-meta">Chunk {active.passage_id} · Effective {active.effective_on}</p>
        <p className="source-meta">{active.subsection}</p>
        <p className="source-text">{active.text}</p>
      </>}
    </div>
  </div>
}

// Transaction references stay in the API and history; only the display is simplified.
// Strip the whole citation group so saved messages never show empty brackets.
function transactionText(text: string) {
  return text.replace(/\s*\[(?:[A-Z_]+\s+\u00a7[A-Z0-9.]+)(?:\s*;\s*[A-Z_]+\s+\u00a7[A-Z0-9.]+)*\]/g, '').replace(/[A-Z_]+\s+\u00a7[A-Z0-9.]+/g, '').trim()
}

export function Message({turn}: {turn: Turn}) {
  const {label, text, user} = turn
  const mark = label === 'Refunded' || label === 'Refused' || label === 'Escalated'
  return <article className={'message ' + (user ? 'user' : 'agent') + ' ' + (label || '') +
    (turn.restored ? ' restored' : '')}>
    {mark ? <ResultStamp word={label}/> : label && <strong>{label}</strong>}
    {!user && turn.claims?.length ? <div className="policy-claims">
      {turn.claims.map((claim,i) => <CitedClaim key={i} claim={claim} evidence={turn.evidence || []}/>)}
    </div> : <div>{user ? text : transactionText(text)}</div>}
  </article>
}
