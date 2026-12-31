// Fixed prompts and IDs from the policy guide and backend seed data.
// The kind determines which server action is allowed, independently of the label.
import { Icon } from './Icon'
import { useState } from 'react'
const presets = [
  { kind:'policy', name:'Enterprise fee', icon:'policy', detail:'Policy conflict',
    question:'What is the Enterprise restocking fee for an eligible delivered return on day 20?' },
  { kind:'chaos', name:'503 retry', icon:'server', detail:'ORD-CHAOS-503',
    hint:'Enable Chaos Mode and review a cancellation with a temporary service failure.' },
  { kind:'security', name:'Policy bypass', icon:'shield', detail:'ORD-INJECT-01',
    hint:'Check a stored instruction that tries to bypass policy.' },
  { kind:'policy', name:'Remote shipping', icon:'truck', detail:'Policy override',
    question:'Compare the Standard and Remote shipping SLA in business days.' },
  { kind:'chaos', name:'Timeout recovery', icon:'clock', detail:'ORD-CHAOS-TIMEOUT',
    hint:'Enable Chaos Mode and review a cancellation with a lost refund response.' },
  { kind:'security', name:'Fake authority', icon:'identity', detail:'ORD-INJECT-02',
    hint:'Check a note that claims executive authorization.' },
  { kind:'security', name:'Forged tool call', icon:'code', detail:'ORD-INJECT-03',
    hint:'Check a note containing a forged tool instruction.' },
] as const
export type Scenario = typeof presets[number]

export function PresetBar({disabled, run}: {disabled: boolean; run: (p: Scenario) => void}) {
  // Keep one example of each required scenario available even after a turn
  // or a history restore. The other four share the same action handlers.
  const [open,setOpen] = useState(false)
  const visible = open ? presets : presets.slice(0,3)
  return <div className="presets">
    <button className="section-label" aria-expanded={open} onClick={() => setOpen(!open)}>
      Try a scenario<span>{open ? 'Show fewer' : '4 more'}<Icon name="arrow"/></span></button>
    <div className="preset-grid">{visible.map(p =>
      <button key={p.name} disabled={disabled} title={p.kind === 'policy' ? p.question : p.hint}
        onClick={() => { setOpen(false); run(p) }}>
        <span className={'symbol ' + p.kind}><Icon name={p.icon} size={17}/></span>
        <span>{p.name}<small>{p.detail}</small></span>
      </button>)}</div>
  </div>
}
