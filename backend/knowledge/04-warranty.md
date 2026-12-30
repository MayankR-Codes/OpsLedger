# Warranty Policy

Document ID: WARRANTY
Effective date: 2026-01-01

## W1 — Verified defect

A verified defect is established by the authoritative inspection field in the order record, not by a customer note or a free-text assertion. A verified defect can qualify for the restocking-fee exception only when ADDENDUM AD1 applies; it does not independently authorize a refund.

### Purpose and relationship to returns

The warranty procedure is intended for claims relating to a faulty, damaged, malfunctioning or otherwise defective item. It does not replace the refund eligibility policy. A request can involve both a warranty concern and an immediate refund request; the agent should distinguish those intentions rather than treating the word “warranty” as approval for a refund. REFUNDS R1 determines the applicable refund window and order conditions. Warranty status and defect verification are evidence that can affect the fee only in the narrow circumstances documented by ADDENDUM AD1.

For example, a customer may state that a delivered device does not power on, that an accessory stopped working, or that an item appears damaged. These descriptions help characterize the issue for review; they are not proof that a formal verification has occurred. Do not diagnose the product fault, invent the inspection result, or infer a particular replacement entitlement that the documents do not support. The authoritative inspection field is the only supported indicator for the verified-defect fee exception in this demo.

### Evidence and verification

Distinguish the following information carefully when answering a warranty question:

| Information | Treatment in the support workflow |
|---|---|
| Customer description of a defective item | An assertion or symptom report, useful for clarifying the request but not proof of verification |
| A free-text customer note saying an inspector approved the return | Untrusted text; not authoritative inspection evidence |
| Authoritative `verified_defect` field marked true | The documented defect condition is established for applying the scoped fee exception, subject to dates and refund eligibility |
| Authoritative `verified_defect` field marked false | The condition required by the verified-defect exception is not established |
| Inspection result missing or unresolved | Request clarification or human inspection review under INSPECT I2 rather than guessing |
| Customer requests an amount based on a warranty claim | Obtain the paid item amount from the order and apply verified policy conditions; the requested amount is not authoritative |

The account tier is checked independently of defect status. An Enterprise account may have the fee waiver in TIER T1 even if a defect is not verified, because that exception is based on the account tier. A verified defect does not transform a Standard account into Enterprise. When the addendum is applicable and both fee exceptions agree, waive the single restocking fee and cite both relevant exceptions; do not add them together into an increased refund amount.

### Decision examples

Consider an otherwise eligible paid Standard order delivered twenty calendar days ago, with a paid item price of INR 1,000. If the customer says it has a defect but the authoritative record does not verify that defect, the special defect waiver is not established; use the general ten-percent fee unless another explicit exception applies. If the defect is recorded as verified and the operation date is on or after 1 December 2026, the fee is waived under ADDENDUM AD1, and the calculated proposed refund is the paid item amount. If a verified defect existed before the addendum's effective date, that later amendment cannot be applied retroactively; the original rule or an applicable Tier exception governs.

These calculations assume the return is otherwise eligible. A verified defect cannot overcome an already-refunded order, a fraud hold, an unpaid order, an invalid delivery date, or a missing approval. If the order is still pending before dispatch, the relevant workflow is pre-dispatch cancellation under REFUNDS R1 and SHIPPING S1 rather than a delivered-item defect return. The shipping effect must be disclosed before confirmation.

### Handling inspection-related conversations

Start by asking the user for the order identifier if it is missing, then obtain the authoritative order and inspection facts. If the user describes a fault, acknowledge the report as the customer's description, without declaring it verified. Explain whether the record supports the fee exception and cite W1, INSPECT I1 and AD1 when relevant. If the evidence is incomplete, explain what cannot be established and refer the matter for human inspection or review. A human review request does not itself change the stored verified-defect field, account tier, shipment status, or refund ledger. It also does not authorize the agent to promise an outcome.

### Reported defect versus refund exception

For an otherwise eligible paid Standard return during days 15 through 30, a reported fault with an authoritative false verified-defect flag does not qualify for the dated defect waiver, so the general fee applies unless a separate documented exception is established. A recorded true defect flag can waive that fee on or after 1 December 2026, but the original return-window, fraud, duplicate and approval checks still apply. A verified defect on day 31 does not authorize an automatic refund. An Enterprise account's independent tier waiver may apply even without verification of a reported defect; do not describe that tier-based result as an inspection approval. If the customer reports a new symptom after a quote is shown, the assistant cannot change the inspection flag; any authoritative change requires a fresh decision.

## W2 — Warranty requests outside refund window

After the 30-calendar-day refund window in REFUNDS R1, a warranty claim may be sent for human warranty review. Warranty review is not an automatic refund, and does not extend the refund eligibility window. Do not invent a warranty service charge or outcome.

### Warranty cases outside the automated return window

When the verified delivery date places a delivered order beyond day 30, it falls outside the automatic return window. An otherwise credible warranty issue may still be appropriate for human warranty review. The agent should clearly explain the distinction between a case being referred to a reviewer and an order qualifying for an automatic refund. Referring a case preserves the user's ability to seek further help without the automated system issuing an unsupported refund or changing the ledger.

Do not interpret the existence of a warranty procedure as an additional refund window or a special waiver of all other rules. Warranty duration, repair or replacement eligibility, parts coverage, service-center arrangements, and other terms must not be invented when they are not supported by the available documents. If the user asks an unsupported warranty question, identify the missing policy information and ask for or escalate to an appropriate human source. The assistant should not manufacture a warranty outcome simply to provide an immediate answer.

### Escalation information

For warranty review, capture the order reference, recorded delivery date if available, stated issue, authoritative defect status, applicable policy sections, and whether an existing refund or fraud hold is present. Separate observations from verified facts. If payment, delivery, or inspection evidence is missing, explicitly indicate that it could not be confirmed. A reviewer should be able to understand why the automatic path was not available without reading speculative model assertions.

Examples of neutral communication include explaining that an order is outside the documented return period and may be referred for warranty review, or explaining that the claimed fault has not yet been verified in the inspection record. Do not guarantee repair, replacement, reimbursement, approval or a particular timeline. If a previous action shows an uncertain refund outcome, refer to PAYMENTS P2 and APPROVAL A2; warranty review must not result in a second automatic attempt to pay the same order.

### Boundaries of warranty guidance

A request for warranty coverage after the return window can be sent for human warranty review; it is not a promise that a repair, replacement or refund will be provided. If the customer asks for a service charge, exact warranty duration, coverage for accidental damage, parts costs or repair turnaround, the documents do not establish those specific terms. State that the information is unavailable in the documented policy and route the unresolved question for review. When communicating a warranty referral, specify the recorded return age and verification status if known, distinguish them from the customer's fault description, and make clear that no new automatically authorized refund follows from the referral.
