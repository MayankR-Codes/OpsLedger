// Only request a preview here. The modal owns the sole confirmation action.
import type { Decision } from './types'
export type Draft = { order: string; reason: Decision['reason'] }

export function RefundReview({draft, change, chaos, toggle, disabled, submit}: {
  draft: Draft; change: (draft: Draft) => void; chaos: boolean
  toggle: () => void; disabled: boolean; submit: () => void
}) {
  return <form className="panel review" aria-label="Refund review"
    onSubmit={event => { event.preventDefault(); if (!disabled) submit() }}>
    <div className="heading">
      <div><h2>Refund review</h2><p>Check eligibility before confirming.</p></div>
      <span className="badge">Approval required</span>
    </div>
    <div className="fields">
      <label>Order ID
        <input required maxLength={40} pattern="ORD-[A-Z0-9]+(-[A-Z0-9]+)*" title="Enter an order ID such as ORD-1001"
          placeholder="ORD-1001" value={draft.order} disabled={disabled} autoComplete="off"
          onChange={e => change({...draft, order:e.target.value.trim().toUpperCase()})}/>
      </label>
      <label>Reason
        <select value={draft.reason} disabled={disabled}
          onChange={e => change({...draft, reason:e.target.value as Draft['reason']})}>
          <option value="refund">Refund request</option>
          <option value="return">Delivered return</option>
          <option value="defective">Reported defect</option>
          <option value="cancel">Cancel pending order</option>
        </select>
      </label>
    </div>
    <div className="review-actions">
      <button type="button" className="toggle" role="switch" aria-label="Chaos Mode"
        aria-checked={chaos} disabled={disabled} onClick={toggle}>
        <span aria-hidden="true" className="track"/>
        <span>Chaos Mode<small>{chaos ? 'On · Simulated failures' : 'Off · Normal execution'}</small></span>
      </button>
      <button className="primary" disabled={disabled}>Review refund</button>
    </div>
  </form>
}
