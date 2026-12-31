// Preserve only already-clicked confirmations in this browser tab.
// Refresh can read status but never invokes an executor automatically.
import type { Attempt, Operation, Turn, Entry } from './types'
import { money } from './api'
const key = 'opsledger:unresolved:v1'

export function remember(attempt: Attempt | null) {
  try {
    if (attempt) sessionStorage.setItem(key, JSON.stringify(attempt))
    else sessionStorage.removeItem(key)
    return true
  } catch { return false }
}
export function restore(): Attempt | null {
  try {
    const item = JSON.parse(sessionStorage.getItem(key) || 'null')
    if (typeof item?.pair?.approval_id !== 'string' || typeof item.pair.idempotency_key !== 'string' ||
        typeof item.customer !== 'string' || typeof item.decision?.order_id !== 'string' ||
        !Array.isArray(item.decision.citations) || !Array.isArray(item.decision.required_steps)) return null
    return item
  } catch { return null }
}

export function trace(op: Operation): Entry[] {
  return op.events.map(event => ({
    id: op.operation_id + ':' + event.step_no, time: event.created_at,
    step: event.event_type.toLowerCase().replaceAll('_', ' '),
    outcome: String(event.details.reason ?? event.details.refund_state ??
      event.details.http_status ?? (event.details.attempt ? 'Attempt ' + event.details.attempt : 'Logged')),
    detail: event,
  }))
}

// Only a matching durable success and recorded refund justify a success stamp.
// Use the server event for the amount if the HTTP confirmation response was lost.
export function recovered(op: Operation): Omit<Turn,'id'> | null {
  if (op.status !== 'ok') return null
  if (op.operation_state === 'SUCCEEDED' && op.refund_state === 'recorded' && op.refund_id) {
    const amount = op.events.find(e => ['REFUND_RECORDED','REFUND_RECONCILED','APPROVAL_CONFIRMED']
      .includes(e.event_type) && typeof e.details.amount_paise === 'number')?.details.amount_paise
    if (typeof amount === 'number') return {label:'Refunded', text:'Refund approved · ' + money(amount,'INR')}
  }
  if (op.operation_state === 'COMPENSATED') return {label:'Compensated',
    text: 'The operation was compensated. No refund was recorded.'}
  if (op.operation_state === 'ESCALATED') return {label:'Escalated',
    text: op.shipment_status === 'CANCELLED' && op.refund_state !== 'recorded'
      ? 'Shipment cancelled. Refund not confirmed. Escalated to a person.'
      : 'The operation requires human review. Check the activity log.'}
  return null
}
