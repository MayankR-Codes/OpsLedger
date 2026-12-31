// Native modal provides focus containment and blocks the page behind it.
// Escape and Cancel both revoke the pending server quote. Only one click path executes.
import { useEffect, useRef } from 'react'
import type { Quote } from './types'
import { money } from './api'

export function ApprovalDialog({quote, cancel, approve, disabled}: {
  quote: Quote; cancel: () => void; approve: () => void; disabled: boolean
}) {
  const dialog = useRef<HTMLDialogElement>(null)
  const dismiss = useRef<HTMLButtonElement>(null)
  // Display the original server amounts without recalculating a quote on the client.
  const d = quote.decision
  useEffect(() => {
    const el = dialog.current!
    el.showModal()
    dismiss.current?.focus()
    return () => el.close()
  }, [])
  return <dialog ref={dialog} aria-labelledby="question" onCancel={e => {e.preventDefault(); cancel()}}>
    <h2 id="question">Refund this order?</h2>
    <dl>
      <dt>Order ID</dt><dd>{d.order_id}</dd>
      <dt>Customer account</dt><dd>{quote.customer}</dd>
      <dt>Reason</dt><dd>{{refund:'Refund request', return:'Delivered return',
        defective:'Reported defect', cancel:'Cancel pending order'}[d.reason]}</dd>
      <dt>Paid amount</dt><dd>{money(d.paid_amount_paise,d.currency)}</dd>
      <dt>Fee</dt><dd>{money(d.fee_paise,d.currency)}</dd>
      <dt>Refund amount</dt><dd><strong>{money(d.refund_amount_paise,d.currency)}</strong></dd>
    </dl>
    {d.required_steps.includes('CANCEL_SHIPMENT') && <p>Approval also cancels the shipment.</p>}
    {quote.chaos && <p className="warning">Chaos Mode is on for this refund.</p>}
    <div className="actions">
      <button ref={dismiss} disabled={disabled} onClick={cancel}>Cancel</button>
      <button className="primary" disabled={disabled} onClick={approve}>Approve refund</button>
    </div>
  </dialog>
}
