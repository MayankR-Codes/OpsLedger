// A successful health probe alone cannot establish that ledger reads work.
import type { Connection } from './types'
import { docsURL } from './api'
import { Icon } from './Icon'

export function Header({connection, ledger, chaos, check}: {
  connection: Connection; ledger: 'connected' | 'loading' | 'unavailable'; chaos: boolean; check: () => void
}) {
  const status = connection !== 'Online' ? connection :
    ledger === 'connected' ? 'Ledger connected' : ledger === 'loading' ? 'Loading ledger' : 'Ledger unavailable'
  return <>
    <header>
      <div className="brand"><span className="mark" aria-hidden="true">O</span>OpsLedger
        <span className="context">Support console</span></div>
      <div className="controls">
        <span className="status" role="status"><i className={'dot ' + (connection === 'Online' ? ledger : connection)}/>{status}</span>
        {connection === 'Offline' && <button className="plain" onClick={check}>Try again</button>}
        <a href={docsURL} target="_blank" rel="noreferrer">API docs<Icon name="external"/></a>
      </div>
    </header>
    {chaos && <div className="banner" role="status">Chaos Mode is on. Test orders can simulate service failures.</div>}
  </>
}
