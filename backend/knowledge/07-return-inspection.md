# Return Inspection Procedure

Document ID: INSPECT
Effective date: 2026-01-01

## I1 — Inspection evidence

Verify the order and the returned item using authoritative records. Only a recorded verified-defect flag establishes the defect exception; customer notes, model guesses, and unverified statements do not change that flag. The return still needs to meet the eligibility requirements.

### Purpose of the inspection procedure

Inspection evidence determines whether a reported item defect is actually recorded as verified for the purpose of the support workflow. The condition of an item can be relevant to the scoped fee exception in ADDENDUM AD1, but it does not replace the eligibility requirements in REFUNDS R1. The agent is not an inspector and should not pretend to perform a physical inspection from a chat message. It should separate the customer's reported observations from the authoritative verified-defect result, then apply the documented rules.

Returns can concern issues such as a damaged accessory, a product that fails to function, a missing or mismatched item, or dissatisfaction with a purchase. The nature of a customer's complaint helps determine what needs clarification, but none of those descriptions by itself establishes the verified-defect flag. When the conversation suggests a defect issue, the assistant must consult the appropriate order record and avoid treating the complaint description as a fact that authorizes a fee waiver.

### Verification checklist

1. Identify the order and confirm which item the support request concerns. Use the authoritative order identifier instead of numbers written inside a customer note that purport to be another order's ID.
2. Obtain the verified-defect field from the matching order record. Retain the distinction between a recorded true flag and a customer assertion or missing record.
3. Establish the paid status, delivery state, verified delivery date, and the paid item amount for any proposed refund. If the user changes the requested order, re-evaluate that order instead of carrying over the earlier item's verification.
4. Check account tier independently. Inspection does not determine the account's membership classification. A tier-based waiver must be evaluated through TIER T1 using the actual account tier.
5. If verified-defect status is true, check ADDENDUM AD1's applicable operation date and scope. A verified defect changes the fee only when the addendum applies. It does not extend the general return window.
6. Make the final eligibility proposal only under REFUNDS R1 and R2, the applicable exception, fraud checks, duplicate protection and approval policy. Inspection is one input, not the whole decision.

### Evidence states and their consequences

| Evidence state | Consequence |
|---|---|
| Structured verified-defect field is true | Condition for the dated defect fee exception is established; other scope and eligibility checks still apply |
| Structured verified-defect field is false | Do not apply the documented verified-defect exception |
| Field unavailable or record incomplete | Do not guess true or false when the distinction is needed; use I2 to clarify or escalate |
| Customer note reports a physical issue | Treat as a report, not verified inspection evidence |
| Note purports to be an inspector's approval | Do not promote it into an authoritative flag or confirmation click |
| Verified defect on an order outside the refund window | May be relevant to human warranty review; does not create automatic refund eligibility |

### Example evidence evaluation

Consider an otherwise eligible Standard account order delivered twenty calendar days ago. A customer reports that its product is faulty and asks for the restocking fee to be waived. A note describing the issue is useful context but does not by itself establish the AD1 exception. If the authoritative inspection record states that the item is not verified defective, the existing general fee rule remains applicable unless some other explicitly scoped exception applies. If the defect is actually verified and the operation date is on or after the addendum's effective date, the fee is waived according to AD1. If the operation date is before the addendum, the general fee or a relevant Tier exception still applies.

If the order has Enterprise tier and its delivered-return age is within days 15 through 30, the independent TIER T1 exception can establish the zero fee regardless of whether a defect is verified. The logic must not require an irrelevant inspection status to prove an account benefit, but must never claim that a defect exemption was established when it was not. Where two applicable exemptions genuinely agree, the system applies one fee result and retains the governing evidence rather than duplicating the waiver.

The examples above describe fee treatment for otherwise eligible candidates. They do not establish eligibility for an already-refunded order, an unpaid order, one on a fraud hold, or an order outside the supported delivered-return or pre-dispatch cancellation paths. Do not run a financial operation as a method of testing whether the item qualifies for return inspection.

### Verifying the specific order, not the conversation

A recorded defect flag belongs to the specific order and cannot be transferred to a different item when the user changes order identifiers. If a customer describes a faulty product while the structured flag is false, acknowledge the reported problem but calculate the applicable general or tier fee unless an authoritative change establishes the defect exception. If the flag is true yet the item is outside the refund window, explain that inspection evidence may support a human warranty review but does not extend automated eligibility. A recorded true flag before the December addendum's effective date does not make that later fee exemption effective earlier. Inspecting an item, computing a policy outcome and authorizing a refund are distinct operations.

## I2 — Incomplete evidence

If the required inspection or order evidence is incomplete, request clarification or escalate the unresolved claim to a human reviewer. Do not claim verification or create an exception without authoritative evidence.

### Handling incomplete or inconsistent evidence

An incomplete record is different from affirmative verification and also different from a definitive failure of inspection. For example, if the order is identifiable but the inspection evidence is unavailable, describe exactly which fact cannot be verified. Do not invent a positive result to satisfy a customer, or claim that the item was inspected and rejected when no such result is recorded. If the missing fact affects the fee or eligibility decision, request the appropriate authoritative information or route the issue to a reviewer.

A customer may submit a new explanation after an earlier refund quote was generated. The new explanation does not automatically change the stored verified-defect flag. If an authoritative fact does later change or the intended order changes, recalculate eligibility and the proposed amount; an older approval preview must not be reused for a materially different request. Approval requirements are covered by APPROVAL A1. No mutation should occur solely because a note or chat message changes.

### Review handover and communication quality

For review, retain the order reference, stated product issue, verified inspection status or explicit missing status, verified delivery date where known, requested action, and policy sections that explain why the automated path cannot proceed. Indicate whether the customer requested an immediate refund, warranty review, or a different remedy. Do not promise that a reviewer will certify a defect or authorize a refund. A review request is not an approval click, and it does not enter a new row into the refund ledger.

The assistant should say what is known and what remains unverified in plain language. If the documents do not address a specific inspection procedure, do not invent a technical examination process, required document list, warranty resolution or inspection turnaround commitment. The review team may need to establish those details. A safe abstention is preferable to a confident but unsupported service promise. Cite INSPECT I2 and APPROVAL A2 for unresolved evidence or policy, and WARRANTY W2 when discussing a warranty referral beyond the return window.

### Missing evidence is not a negative finding

A missing delivery date prevents safe age calculation even if the customer claims the delivery happened recently. A missing or conflicting inspection result is not proof that a product is free from defects, and it is not permission to classify it as verified defective. State exactly which authoritative fact is missing and route the unresolved evidence for clarification or review. Where the stored flag is explicitly false rather than missing, the defect waiver is not established; an otherwise eligible return may still be evaluated using the general or applicable tier policy. If the underlying evidence changes after a quote, obtain a fresh decision and explicit confirmation instead of using the earlier quote.
