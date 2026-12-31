// Wire projections of the FastAPI contracts. Nullable fields stay nullable:
// an absent quote, amount, or event is never replaced with a guessed value.
export type Order = {
  order_id: string; product_name: string; tier: string; region: string
  paid_amount_paise: number; currency: string; ordered_on: string; delivered_on: string | null
  payment_status: string; delivery_status: string; shipment_status: string | null; refund_id: string | null
}
export type Refund = {
  refund_id: string; order_id: string; amount_paise: number; currency: string; created_at: string
}
export type Lookup = { status: 'ok'; order: { order_id: string; account_id: string; product_name: string } }
  | { status: 'error'; code: string; message: string }
export type Citation = { document_id: string; section_id: string }
// Public policy snapshots are joined by passage_id, never by section alone.
export type PolicyClaim = { text: string; citations: string[]; passage_ids: string[] }
export type PolicyEvidence = Citation & {
  passage_id: string; title: string; section_title: string; subsection: string
  effective_on: string; text: string; reason: string; retrieval_mode: string
  score: number; bm25_rank: number | null; vector_rank: number | null; vector_similarity: number | null
}
export type Decision = {
  order_id: string; reason: 'refund' | 'return' | 'defective' | 'cancel'
  eligible: boolean; reason_code: string; message: string; requires_human_review: boolean
  paid_amount_paise: number | null; refund_amount_paise: number | null; fee_paise: number | null; currency: 'INR' | null
  citations: Citation[]; required_steps: string[]; note_security_code: string | null
}
export type Pair = { approval_id: string; idempotency_key: string }
export type Preview = {
  status: 'pending' | 'rejected'; code: string; message: string; decision: Decision | null
  approval_id: string | null; idempotency_key: string | null; operation_id: string | null
  expires_at: string | null; chaos_enabled: boolean
}
export type ChatResult = {
  status: 'clarification' | 'answer' | 'pending' | 'escalated'; code: string; message: string
  preview: Preview | null; note_security_code: string | null; retrieval_mode: string | null
  claims?: PolicyClaim[]; evidence?: PolicyEvidence[]
}
export type Execution = {
  status: 'succeeded' | 'rejected' | 'escalated' | 'compensated' | 'in_progress'
  code: string; message: string; operation_id: string | null; refund_id: string | null
  amount_paise: number | null; currency: 'INR' | null
}
export type TraceEvent = {
  step_no: number; event_type: string; created_at: string; details: Record<string, unknown>
}
export type Operation = {
  status: 'ok' | 'rejected'; code: string; operation_id: string | null; operation_state: string | null
  shipment_status: string | null; refund_state: 'recorded' | 'not_recorded' | 'unknown'
  refund_id: string | null; attempt_count: number; events: TraceEvent[]
}
export type Policy = { answer: string; abstained: boolean; claims: PolicyClaim[]; evidence: PolicyEvidence[] }
export type Connection = 'Online' | 'Waking up' | 'Offline'
export type Entry = { id: string; time: string; step: string; outcome: string; ms?: number; detail: unknown }
export type Stamp = 'Refunded' | 'Refused' | 'Escalated'
export type Turn = {
  id: number; user?: boolean; text: string; label?: Stamp | 'Abstained' | 'Failed' | 'Compensated'
  citations?: Citation[]; restored?: boolean
  claims?: PolicyClaim[]; evidence?: PolicyEvidence[]
}
// The confirm body is always reconstructed from pair alone, never from these display fields.
export type Quote = { pair: Pair; decision: Decision; customer: string; chaos: boolean }
export type Attempt = Quote


export type History = { chaos_enabled: boolean; turns: Turn[]; entries: Entry[] }
