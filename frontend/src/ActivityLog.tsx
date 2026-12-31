// Request timing is measured locally. Workflow timestamps come from PostgreSQL.
// Missing server durations remain blank because backoff is not execution time.
import { useState } from 'react'
import type { Entry } from './types'
import { Icon } from './Icon'

export function ActivityLog({entries}: {entries: Entry[]}) {
  const [open, setOpen] = useState(false)
  return <section className={'panel activity' + (open ? ' open' : '')}>
    <button className="disclosure" aria-expanded={open} onClick={() => setOpen(!open)}>
      <Icon name="activity" size={18}/>Activity log<Icon name="arrow"/></button>
    <h2>Activity log</h2>
    <div className="events scroll">
      {!entries.length && <p className="empty">No activity yet.</p>}
      {entries.map(e => <details key={e.id}>
        <summary><time dateTime={e.time} title={e.time}>{e.time.slice(11,19)} UTC</time>
          <span>{e.step}</span><span>{e.outcome}</span><span>{e.ms == null ? '—' : e.ms + ' ms'}</span></summary>
        <pre>{JSON.stringify(e.detail, null, 2)}</pre>
      </details>)}
    </div>
  </section>
}
