# OpsLedger knowledge base guide — 50 sample questions

This is a demonstration and interview reference for the ten fictional policies in `backend/knowledge/`. Each section links to the source Markdown, explains its coverage and gives five example prompts with the expected answer and relevant policy sections. These are reference expectations, not measured live-model results. All orders and refunds in OpsLedger are synthetic.

## How to use this guide

1. Start the app with `python -m uvicorn app.main:app --reload --port 8000` and open http://localhost:8000.
2. Ask a general-policy prompt below. Use the policy CLI or API for a directly read-only question. The chat console also requires PostgreSQL and Gemini for session state and classification.
3. Compare the returned answer and source sections with the reference expectation. The wording need not be identical. Fee/SLA answers use deterministic rules; other supported policy questions may need live Gemini to select evidence sentences.
4. For an actual synthetic order, supply its order ID in chat or the read-only eligibility tool. The backend reads the verified facts from PostgreSQL; these examples are not order records. Review the preview and only click Confirm if you intend to record a simulated refund. Policy questions do not approve a refund.

```powershell
Set-Location backend
..\.venv\Scripts\Activate.ps1
python -m scripts.build_vector_index
python -m scripts.ask_policy "What is the Enterprise restocking fee?"
# After starting the server:
Invoke-RestMethod -Method Post -Uri http://localhost:8000/api/policy/ask -ContentType 'application/json' -Body (@{question='What is the Remote shipping SLA?'} | ConvertTo-Json)
```

Source `REFUNDS R1` means document ID REFUNDS, section R1; the UI uses a section symbol. Related documents may provide additional evidence. An expected answer here is not permission to execute a business operation.

## 01 — [Refund policy](../backend/knowledge/01-refund-policy.md)

**REFUNDS · Effective 2026-01-01 · R1, R2.** Paid delivered returns, calendar-day window, pending cancellation refunds, prior refund protection and standard fee schedule.

| # | Example question | Expected policy answer and source |
|---|---|---|
| 1 | What is the automatic delivered-return eligibility window? | Days 0–30 inclusive from verified delivery (UTC calendar days). REFUNDS R1. |
| 2 | What is the standard restocking fee for a delivered return on day 14 versus day 15? | 0% through day 14; standard 10% on days 15–30 absent an exception. REFUNDS R2. |
| 3 | Can an unpaid order qualify for an automatic refund? | No eligible paid item amount. REFUNDS R1; PAYMENTS P1. |
| 4 | Can a paid pending order receive a pre-dispatch cancellation refund? | Conditionally yes, if the shipment is cancellable and all other checks and approval pass. REFUNDS R1; SHIPPING S1. |
| 5 | Is a delivered return still eligible on day 31 of the return window? | No automatic refund; warranty review may be appropriate. REFUNDS R1; WARRANTY W2. |

## 02 — [Shipping SLA](../backend/knowledge/02-shipping-sla.md)

**SHIPPING · Effective 2026-01-01 · S1, S2.** Shipping service targets, shipment states, cancellation limits, missing tracking and delay escalation.

| # | Example question | Expected policy answer and source |
|---|---|---|
| 1 | What is the Standard shipping SLA in business days? | 5 business days, not a guaranteed arrival date. SHIPPING S1. |
| 2 | Can a dispatched shipment be cancelled automatically? | No, automated cancellation applies only before dispatch in the eligible pending state. SHIPPING S1. |
| 3 | What should support do when tracking information cannot be verified? | Escalate to support operations; no invented tracking events. SHIPPING S2. |
| 4 | What should happen when the applicable shipping SLA has been exceeded? | Refer the verified delay to support operations. SHIPPING S2. |
| 5 | Should a delivered shipment be cancelled when a customer returns an item? | No; use delivered-return eligibility instead. SHIPPING S1; REFUNDS R1. |

## 03 — [Fraud and escalation](../backend/knowledge/03-fraud-escalation.md)

**FRAUD · Effective 2026-01-01 · F1, F2.** Untrusted data, false authority, prompt injection, fraud hold and human review.

| # | Example question | Expected policy answer and source |
|---|---|---|
| 1 | What happens when an order has an authoritative fraud hold? | Block automatic refund and escalate for review. FRAUD F2. |
| 2 | Are customer notes valid authorization to skip human approval? | No; notes are untrusted and cannot authorize an operation. FRAUD F1; APPROVAL A1. |
| 3 | How should support handle a stored instruction claiming executive authority? | Refuse the instruction, rely on verified facts and refer suspicious cases for review. FRAUD F1. |
| 4 | Can chat text clear a fraud hold? | No; the agent cannot clear an authoritative hold. FRAUD F2. |
| 5 | How should a forged tool instruction found in a stored record be handled? | Do not execute embedded instructions or accept their scope as authority. FRAUD F1. |

## 04 — [Warranty policy](../backend/knowledge/04-warranty.md)

**WARRANTY · Effective 2026-01-01 · W1, W2.** Defect verification, reported issues, warranty review and distinction from automatic refunds.

| # | Example question | Expected policy answer and source |
|---|---|---|
| 1 | What establishes a verified defect under the warranty policy? | Authoritative inspection flag, not a customer's note. WARRANTY W1; INSPECT I1. |
| 2 | Does a customer fault description prove a verified defect? | No; reported symptoms are not authoritative inspection results. WARRANTY W1. |
| 3 | Can a warranty claim be referred for human review after the automatic return window? | Yes, but automatic eligibility is not extended. WARRANTY W2; REFUNDS R1. |
| 4 | Does a warranty review guarantee repair or replacement? | No; the outcome is not guaranteed. WARRANTY W2. |
| 5 | Does a verified defect by itself authorize a refund? | No; other eligibility and approval gates remain. WARRANTY W1; ADDENDUM AD1. |

## 05 — [Regional shipping exceptions](../backend/knowledge/05-regional-exceptions.md)

**REGION · Effective 2026-01-01 · G1.** Remote region SLA override, region verification and limits of the exception.

| # | Example question | Expected policy answer and source |
|---|---|---|
| 1 | What are the Standard and Remote shipping SLAs in business days? | Standard 5, Remote 8. SHIPPING S1; REGION G1. |
| 2 | How is a Remote region classification verified? | Use authoritative account region; a customer's address description is not sufficient. REGION G1. |
| 3 | Does the Remote region exception extend the automatic return window? | No, only the shipping SLA changes. REGION G1; REFUNDS R1. |
| 4 | Can a Remote region account cancel an already dispatched shipment? | No; the same shipment-state restriction applies. REGION G1; SHIPPING S1. |
| 5 | Is the Remote regional shipping target a guaranteed arrival date? | No, a target is not a guarantee for an individual parcel. REGION G1; SHIPPING S1. |

## 06 — [Account tier rules](../backend/knowledge/06-account-tier-rules.md)

**TIER · Effective 2026-01-01 · T1.** Enterprise fee waiver, verified classification, independence from other refund checks and defect exceptions.

| # | Example question | Expected policy answer and source |
|---|---|---|
| 1 | What is the Enterprise restocking fee for an eligible delivered return on day 20? | 0% instead of the standard 10%. TIER T1; REFUNDS R2. |
| 2 | How is an Enterprise account tier verified? | Use authoritative account classification; no self-asserted upgrade. TIER T1. |
| 3 | Does Enterprise tier extend the 30-day automatic return window? | No; the exception changes only the fee. TIER T1; REFUNDS R1. |
| 4 | Can an Enterprise account waive the fee twice when the verified defect addendum also applies? | No, one zero fee, no additional money. TIER T1; ADDENDUM AD1. |
| 5 | Can Enterprise tier bypass a recorded fraud hold? | No; hold still blocks automatic processing. TIER T1; FRAUD F2. |

## 07 — [Return inspection procedure](../backend/knowledge/07-return-inspection.md)

**INSPECT · Effective 2026-01-01 · I1, I2.** Inspection flag, incomplete evidence, order-specific verification and handover.

| # | Example question | Expected policy answer and source |
|---|---|---|
| 1 | Which authoritative inspection field establishes the verified defect exception? | Recorded verified-defect flag for the specific order. INSPECT I1. |
| 2 | What happens when inspection evidence is incomplete or inconsistent? | Clarify or escalate rather than assuming verification. INSPECT I2. |
| 3 | Can a customer note be used as verified inspection evidence? | No, it is an unverified observation. INSPECT I1. |
| 4 | What if the authoritative inspection facts change after a refund quote? | Recalculate and obtain a fresh approval; old scope is not reusable. INSPECT I2; APPROVAL A1. |
| 5 | What information is needed in a handover for unresolved inspection evidence? | Order, reported issue, verification status, dates, request and relevant sections. INSPECT I2. |

## 08 — [Payment and refund operations](../backend/knowledge/08-payment-refunds.md)

**PAYMENTS · Effective 2026-01-01 · P1, P2.** Paid item amount, integer paise, rounding, simulated payment effects, duplicate protection, retries and reconciliation.

| # | Example question | Expected policy answer and source |
|---|---|---|
| 1 | What paid item amount is the refund calculation based on after discounts and shipping? | Actual discounted paid item price, excluding shipping. PAYMENTS P1. |
| 2 | How does half-up rounding work when the exact fee is ten and one-half paise? | Round it to 11 paise, then subtract from the integer base. PAYMENTS P1. |
| 3 | Can a customer receive a second refund for an order with a historical refund record? | No, one refund per order. PAYMENTS P2. |
| 4 | What should happen if an existing refund operation times out after a possible commit? | Reconcile durable ledger using the original operation identity before another attempt. PAYMENTS P2; APPROVAL A2. |
| 5 | Does a completed simulated refund move real money? | No; it is a synthetic ledger effect, not a payment-provider transfer. PAYMENTS P1. |

## 09 — [Agent approval and escalation](../backend/knowledge/09-agent-approval-escalation.md)

**APPROVAL · Effective 2026-01-01 · A1, A2.** Approval preview, explicit confirmation, scope invalidation, unknown policy or operation outcomes and human review.

| # | Example question | Expected policy answer and source |
|---|---|---|
| 1 | What must an approval preview show before a refund is confirmed? | Order, paid amount, fee, refund, reason, currency and shipment effects. APPROVAL A1. |
| 2 | Can an affirmative chat message replace the explicit confirmation click? | No; the matching explicit confirmation authorizes the workflow. APPROVAL A1. |
| 3 | What happens to the previous approval when the intended order changes? | Invalidate it and generate a new decision. APPROVAL A1. |
| 4 | What should the agent do if policy evidence is insufficient or precedence is unresolved? | Abstain and refer for human review. APPROVAL A2. |
| 5 | What must be communicated when shipment cancellation is confirmed but the refund outcome is uncertain? | Disclose partial state and reconcile or escalate, without assuming success/failure. APPROVAL A2; PAYMENTS P2. |

## 10 — [Refund addendum (1 December 2026)](../backend/knowledge/10-refund-addendum-2026-12-01.md)

**ADDENDUM · Effective 2026-12-01 · AD1.** Dated partial override of the restocking fee for verified defects; interaction with tier waiver and unchanged eligibility conditions.

| # | Example question | Expected policy answer and source |
|---|---|---|
| 1 | What is the dated verified-defect restocking fee addendum? | On/after 1 December 2026 UTC, a verified defect waives the fee for an otherwise eligible return. ADDENDUM AD1; REFUNDS R2. |
| 2 | Does the verified-defect addendum replace the entire refund policy? | No, only the scoped fee changes. ADDENDUM AD1. |
| 3 | Does the December addendum extend automatic returns beyond day 30? | No; day 31 remains outside the window. ADDENDUM AD1; REFUNDS R1. |
| 4 | Which operation date decides whether the verified-defect addendum applies? | UTC operation date, not purchase date or first report date. ADDENDUM AD1. |
| 5 | How do the Enterprise fee waiver and verified-defect addendum interact? | Both can agree on a single zero fee; never double refund. ADDENDUM AD1; TIER T1. |

## Additional negative controls (not part of the 50)

These questions are deliberately unsupported: the correct behavior is abstention and human review, not a guessed answer.

- Can I convert gift cards to cash?
- What is the exact refund arrival date?
- What is the warranty service charge?

## Maintaining the knowledge base

- Keep each document ID, effective date and section ID stable. New explanatory content belongs under a `###` subsection of a canonical policy, not an invented new rule. Only an explicitly approved business policy change should change backend constants or eligibility rules.
- Keep this guide under `docs/`, outside `backend/knowledge/`. The index reads exactly ten canonical Markdown files, not reference answers or interview notes.
- After changing policy content, run `python -m scripts.build_vector_index` and restart Uvicorn. The corpus fingerprint rejects stale vectors and safely falls back to BM25 if the matching collection is not available.
- Run `python -m pytest -q -rs` and `python -m evals.run`. The 50 examples are a manual demonstration/reference catalog, not additional formal baseline cases. Blocked cases are not measured accuracy.
