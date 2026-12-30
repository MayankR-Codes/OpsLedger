# Payment and Refund Operations

Document ID: PAYMENTS
Effective date: 2026-01-01

## P1 — Amount, rounding and method

Calculate amounts on the actual paid item price after discount, excluding shipping, stored as integer INR paise. Compute the restocking fee using the applicable percentage and round half-up to the nearest paise (a half-paise rounds upward). Refund amount equals paid item amount minus rounded fee. In this demo, a refund is simulated to the original payment method; do not promise a specific arrival date or claim real money moved.

### Monetary authority and ledger units

The monetary source of truth is the authoritative paid item amount associated with the order. It represents the amount actually paid after discounts and excluding shipping. The displayed list price, the amount requested in a support message, a promotional comparison, and a price embedded in customer notes are not alternative refund bases. Do not accept a model-generated number as an instruction to execute a refund. Policy eligibility and fee decisions must be calculated deterministically by the backend using the order's verified facts.

The storage and calculation unit is the integer INR paise. One rupee equals one hundred paise. The refund and fee fields should remain integers throughout the decision and ledger workflow; a rupee-formatted string may be derived for readable presentation but must not become the authoritative input. Avoid binary floating-point arithmetic for currency. Do not calculate a fee on an invented amount, include a shipping price that the documented paid-item base excludes, or combine an unsupported adjustment or compensation with the permitted refund.

### Calculation sequence and interpretation

1. Obtain the order's authoritative paid item amount and payment status. An unpaid order cannot receive an automatic refund, and a missing or invalid paid amount requires investigation rather than guessing.
2. Confirm the supported business scenario under REFUNDS R1 and determine the effective fee rate from REFUNDS R2, TIER T1 and ADDENDUM AD1 where applicable. Fee selection uses the applicable rule scope and date, not natural-language arithmetic.
3. Calculate the restocking fee as the paid item amount multiplied by the applicable percentage. Round the fee half-up once to the nearest paise; at an exact half-paise boundary round upward.
4. Subtract that rounded fee from the actual paid item amount. A zero-fee case produces a refund equal to that base, never greater than it.
5. Show the calculated base, fee and proposed refund in the approval preview. The calculation is not the business ledger mutation. APPROVAL A1 determines when the action may be executed.
6. On execution, use the already validated scope and idempotency protection described in P2. Report a final outcome only when confirmed, or reconcile/escalate an uncertain response.

### Worked calculation table

The following values are mathematical illustrations of the documented rules for otherwise eligible orders, not independent eligibility criteria.

| Paid item amount | Applicable fee | Rounded fee | Proposed refund |
|---:|---:|---:|---:|
| INR 1,000.00 | 10% | INR 100.00 | INR 900.00 |
| INR 1,000.00 | 0% | INR 0.00 | INR 1,000.00 |
| INR 1,500.00 | 0% | INR 0.00 | INR 1,500.00 |
| INR 1.04 (104 paise) | 10% | INR 0.10 (10 paise) | INR 0.94 (94 paise) |
| INR 1.05 (105 paise) | 10% | INR 0.11 (11 paise) | INR 0.94 (94 paise) |
| INR 1.06 (106 paise) | 10% | INR 0.11 (11 paise) | INR 0.95 (95 paise) |

The 105-paise example illustrates the half-up boundary: the exact fee is ten and one-half paise, which rounds to eleven paise. Round the fee, then subtract it, rather than separately rounding multiple parts and introducing discrepancies. If two applicable policy exceptions waive the same restocking fee, apply one zero fee. The same fee may not be waived twice to produce a larger refund than the paid item amount. If an unexpected record or unresolved policy conflict makes the amounts unsafe to determine, escalate rather than forcing a result.

### Simulation scope and communication

This is a synthetic operations environment. The application persists refund records in its own database and simulates the payment-side effect; it does not move real customer funds or call an external payment processor. A successful simulated refund can be reported as a completed demo operation according to the ledger, without claiming that a customer's actual bank balance changed. A proposed refund must be clearly distinguished from a completed refund. Do not claim a precise payment settlement date or arrival time from the amount calculation, and do not invent an unsupported guarantee about a bank or payment method.

### Paid price and rounding in a practical comparison

Suppose an item originally listed for INR 1,499 has a recorded discounted paid item amount of INR 1,249.95, excluding a separate shipping charge. For an otherwise eligible Standard day-20 return with the ten-percent fee, the authoritative base is INR 1,249.95, the half-up rounded fee is INR 125.00, and the proposed refund is INR 1,124.95. Do not calculate the percentage from the list price or add shipping to the refund base. A zero-fee exception on that same paid item amount would lead to a proposed INR 1,249.95 refund, not the original list price. The integer paise calculation rounds the fee once before subtraction, preserving the exact relationship between the base, fee and refund.

## P2 — One refund per order

Each order may receive at most one refund, including a previously completed historical refund. An idempotency key and a database uniqueness constraint must prevent duplicate effects. A retry of the same confirmed operation returns or reconciles the previous outcome instead of issuing another refund. Uncertain outcomes must be escalated or reconciled before any new attempt.

### Why the refund-once rule is mandatory

An order has one permitted refund effect in the demo. This applies even if the first refund was a historical ledger entry and not created by the current ticket, or the support agent restarts during the workflow. The UI may disable a repeated confirmation click, but that is only a convenience; it is not a sufficient financial protection. The backend must enforce duplicate prevention through a durable database invariant and operation identity. Two simultaneous requests must not both read an empty ledger and independently conclude that they are free to insert a refund.

An idempotency key identifies the same intended operation across retries. It is associated with the validated order and approved scope, and the backend must not accept changing an operation's meaning while reusing its identity. Repeating an operation with the same key should return or reconcile its recorded result. A different key on an order with a recorded refund must not make a second refund possible. The order-level ledger uniqueness protection and operation-level key protection address different duplicate scenarios; both should remain enforceable regardless of the language model's response.

### Typical operation and retry situations

| Situation | Correct ledger treatment |
|---|---|
| User views a refund preview without confirming | No new refund record |
| Explicit approval accepted and operation succeeds | Exactly one recorded refund effect for the intended order |
| User double-clicks Confirm or a request is retried using the same key | Return the stored result, or the in-progress/uncertain state; do not insert another refund |
| A new key is supplied for an order already refunded | Reject another refund and reference the existing outcome |
| Temporary service error before a confirmed effect | Use bounded retry/recovery with the same operation identity where safe |
| Shipment cancelled but refund response timed out | Reconcile the recorded outcome before retrying; do not assume that a timeout proves the refund did not happen |
| Prior effect remains uncertain | Escalate for review and keep the uncertainty visible; block a new automatic attempt |

### Partial failure and reconciliation

For a multi-step pre-dispatch cancellation and refund, the shipment action and the payment-side action may not finish together. The workflow must track which steps are confirmed. A temporary error may permit a retry, but only if doing so preserves the operation identity and does not risk issuing another refund. When a response is lost or times out, reconcile the existing operation and ledger evidence before deciding whether any effect is safe to retry. A timeout can occur after an effect was committed, so treating it as an automatic failure creates a duplicate-refund risk.

If the refund is confirmed absent and an earlier simulated shipment cancellation needs compensation, follow the authorized and supported compensation path. Compensation must not be used when a successful refund may already exist. If the outcome remains ambiguous or compensation cannot be established, refer the operation for review under APPROVAL A2 and make its known and unknown states visible. Do not label a partially finished workflow as confidently successful, hide the cancellation, or initiate an unrelated refund in an attempt to fix the ambiguity.

### Responding to repeated customer requests

A customer checking whether a refund has completed should receive the recorded operation outcome or a clear statement that the outcome is not yet known. A request to “refund it again” is not authorization for a second record. The agent should explain the duplicate restriction and use the existing operation reference where available. If the order was refunded historically, the same one-refund rule applies. If the order was not eligible and no authorized workflow ever began, distinguish that decision from a payment failure. When the task must be escalated, the reviewer should receive the order and operation reference, known ledger state, known shipment state, and relevant policy citations, not an invented success message.

### Replay, retry and compensation are different outcomes

A repeated confirmation for the same approved operation and matching idempotency identity retrieves or resumes the existing outcome; it does not create an independent refund. A second approval for the same order cannot bypass a previously recorded refund merely because its identity differs. A temporary service failure that establishes no refund effect may allow a bounded retry within the same approved operation. A timeout after an effect may have committed must instead be reconciled against the ledger before another attempt. If a previous cancellation is known but refund outcome remains uncertain, report the partial state and escalate rather than restoring the shipment blindly. Restoration is only appropriate through the authorized recovery path when no refund effect is established and compensation is safe.
