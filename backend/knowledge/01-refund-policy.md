# Refund Policy

Document ID: REFUNDS
Effective date: 2026-01-01

## R1 — Eligibility and refund window

A paid, delivered order may be returned during calendar days 0 through 30 inclusive, counted from its verified delivery date to the operation date in UTC. A paid pre-dispatch order with a cancellable pending shipment may receive a full refund through the cancellation workflow. Unpaid, already-refunded, cancelled, and dispatched-but-not-delivered orders do not qualify for an automatic refund. Orders on fraud hold require human review. Approval and duplicate-refund protections still apply (APPROVAL A1; PAYMENTS P2; FRAUD F2).

### Purpose and scope

This is the general refund eligibility policy for synthetic e-commerce orders handled by the OpsLedger support console. It applies to requests that ask for a refund, repayment, return, cancellation with a refund, or money back for an order. It describes the conditions under which an automated workflow may propose a refund. An eligibility result is a recommendation for the next step, not a completed refund, guaranteed payment, or permission to change the ledger. The agent should explain any restriction using the applicable policy reference.

The policy distinguishes a delivered-item return from cancellation of an undelivered, pre-dispatch order. These are different workflows. A delivered-item return requires a verified delivery date and a date-window check. A pre-dispatch cancellation requires a verified pending shipment and must disclose the shipment cancellation in the approval preview. Once an order has dispatched, a cancellation request does not fit the documented automatic pre-dispatch workflow; the agent should explain the limitation or refer it for review rather than inventing another way to issue the refund.

### Authoritative order information

Before evaluating eligibility, obtain the order identifier and look up the current order, account, shipment, and historical refund records. These records determine the paid status, amount actually paid for the item, order state, delivery date, account tier, verified defect status, fraud hold, and whether a refund already exists. If the identifier is missing, ask for it. If the order cannot be found, say that its eligibility cannot be verified. If the customer changes the order identifier, discard the earlier decision and recalculate using the new order. Do not rely on an item price, shipment status, or tier claimed by a customer in chat.

The paid item amount is the price after discounts, excluding shipping. The original advertised price is not an authoritative refund base. Payment and refund calculations must use PAYMENTS P1. A stored historical refund is still a completed refund for the purpose of the duplicate restriction, whether or not that entry was created through the current agent. PAYMENTS P2 prohibits a repeat refund on the same order.

### Delivered-return date calculation

For a delivered order, calculate elapsed calendar days from the recorded delivery date to the current UTC operation date. Delivery day is day 0. The day count is not measured from the order creation date, purchase date, estimated delivery date, the first customer contact, or an unverified note. Day 30 is included; day 31 is outside the automated refund window. If the verified delivery date is absent, inconsistent, or in the future, the return date cannot be safely established. Ask for the missing information or escalate as described in INSPECT I2 and APPROVAL A2.

| Example situation | General eligibility check |
|---|---|
| Paid and delivered today (day 0) | Inside the calendar-day window, subject to all checks |
| Paid and delivered 14 days ago | Inside the window; apply the applicable fee rule |
| Paid and delivered 30 days ago | Last inclusive day of the window |
| Paid and delivered 31 days ago | Outside the automatic refund window; consider human warranty review under WARRANTY W2 |
| Customer says the item arrived yesterday but the verified date is missing | Eligibility cannot be calculated from the assertion alone |
| Paid and pending before dispatch | Consider the cancellation-with-refund workflow after confirming the shipment state |
| Paid and dispatched but not delivered | Does not qualify for automated pre-dispatch cancellation or delivered-item return |

### Eligibility review sequence

1. Identify the intended order and obtain its authoritative records. Do not treat a request for a different order as an approval to change the existing order.
2. Verify that payment is recorded and that the paid item amount is valid. Unpaid orders do not have a paid amount eligible for an automatic refund.
3. Check the historical refund ledger and the present operation state. A previously refunded order is not eligible again. An ambiguous previous operation is handled by PAYMENTS P2 and APPROVAL A2, never treated as proof that no refund exists.
4. Check for a fraud hold. An authoritative fraud hold stops automatic refund processing regardless of the remaining facts (FRAUD F2).
5. Identify whether the delivered-return or pre-dispatch cancellation path applies. Validate the actual dates or shipment state required by that path.
6. Calculate the fee for the appropriate scenario under R2, TIER T1, ADDENDUM AD1, and PAYMENTS P1. Explain the governing rule and any exception.
7. Present the order, paid item amount, fee, proposed refund and any shipment effect. A preview is read-only. APPROVAL A1 requires an explicit confirmation click before the authorized action.
8. If required information, policy precedence, or the previous operation outcome is uncertain, explain the limitation and route the unresolved matter for human review.

### Common questions and safe answers

- **Can I refund an order just because the customer is unhappy?** The request itself is not evidence of eligibility. Check the authoritative paid status, order state, dates, prior refund and fraud state before proposing a decision.
- **The customer says it was defective after the return period.** A warranty review may be appropriate under WARRANTY W2. A defect assertion or an actual verified defect does not independently extend the 30-day automatic refund window.
- **There is already a refund row but the customer asks to try again.** Do not create a second refund. Return or reconcile the existing operation outcome and explain PAYMENTS P2.
- **Can support cancel a shipment that is already dispatched?** Not through the documented automated cancellation path. SHIPPING S1 describes the pre-dispatch limit. If the current state is unclear, obtain verification rather than assuming it is still pending.
- **Can I promise the customer a refund date?** This document specifies eligibility and amount, not an exact settlement or arrival date. Do not manufacture a date or tracking event.

### Mixed order states before proposing a refund

An order marked DELIVERED with a missing or future verified delivery date cannot safely be treated as a day-zero return; review the inconsistency instead of substituting the purchase date. If an order has a recorded refund, a new request is rejected even when its return age is only one day and the advertised fee would be zero. A paid order showing PENDING with a DISPATCHED shipment has inconsistent evidence, so the pre-dispatch workflow cannot be approved until the discrepancy is resolved. A paid delivered order requested as a cancellation needs a return request instead, because a delivered shipment cannot be cancelled. A paid pending order with a delivered-return reason needs clarification of the cancellation-with-refund intent before an automated quote can be made.

When the customer supplies a second order ID in a follow-up, the earlier item's payment and delivery facts do not carry forward. Load the second order, compute its own age and eligibility, and invalidate the previous approval. A quote, including a zero-fee quote, is not a refund record until the matching approval is explicitly confirmed.

## R2 — Standard restocking fee

For eligible delivered returns, days 0 through 14 inclusive have a 0% restocking fee. Days 15 through 30 inclusive have a standard 10% restocking fee calculated on the paid item amount after discounts, excluding shipping. Apply the fee once and subtract it from the paid item amount. Enterprise and verified-defect exceptions are defined in TIER T1 and ADDENDUM AD1 only. A paid cancellable pre-dispatch order has no restocking fee. Money rounding follows PAYMENTS P1. No automatic refund is permitted after day 30.

### Standard fee schedule

| Eligible scenario | Standard restocking fee | Explanation |
|---|---:|---|
| Delivered, days 0–14 inclusive | 0% | No restocking deduction under the general rule |
| Delivered, days 15–30 inclusive | 10% | Standard rule unless a scoped exception overrides it |
| Paid and cancellable pre-dispatch order | 0% | Full paid item amount belongs to the cancellation workflow |
| Delivered, after day 30 | Not applicable | No automatic refund under R1; do not present a fee calculation as eligibility |

Account tier and verified defect can affect the first applicable fee choice, but cannot make an otherwise ineligible order eligible. The Enterprise exception in TIER T1 applies to eligible delivered returns in the fee-bearing window. ADDENDUM AD1 is a partial change that becomes effective on 1 December 2026 and applies only to an authoritative verified defect; before that date, the original fee schedule and applicable Enterprise tier exception remain. When two applicable exemptions both prescribe 0%, the result is one waived fee, not two deductions or a refund larger than the paid item amount.

### Numerical examples (illustrations of the rules, not extra policies)

Assume the order satisfies the eligibility checks in R1 and all other protections. For an INR 1,000 paid item on day 14, the fee is INR 0 and the proposed refund is INR 1,000. At day 15, for a Standard account with no applicable verified-defect exception, 10% of INR 1,000 is INR 100, so the proposed refund is INR 900. At day 30, the same general calculation still applies. At day 31, a numerical result must not be presented as an eligible automatic refund.

For an eligible Enterprise account on day 20 with an INR 1,000 paid item, cite both R2 and TIER T1: the general fee would be INR 100 but the explicit tier exception waives it, so the proposed refund is INR 1,000. For an eligible Standard account with an authoritative verified defect on day 20, apply the operation-date condition in ADDENDUM AD1. Before the addendum takes effect, the standard result remains INR 900; on or after its effective date, the fee is waived and the proposed refund is INR 1,000. These examples do not bypass approval or the historic-refund check.

### Display and explanation requirements

Show the paid item amount, the applicable fee rate, the rounded fee, and the resulting proposed refund as separate values. The agent should not add a further handling charge, estimate an unstated bonus, include an unsupported shipping reimbursement, or take the customer's suggested amount as the refund amount. For a conflicting rule, cite both the general rule and the applicable exception to show why the standard result was overridden. The exact arithmetic belongs to backend code, not natural-language interpretation. If the applicable rules genuinely disagree without an explicit winning relationship, the safe result is an abstention and escalation under APPROVAL A2.

### Boundary calculations on different paid amounts

For an otherwise eligible Standard return with no applicable defect waiver and a paid item amount of INR 2,499.99, day 14 yields no restocking fee and day 15 yields INR 250.00 after half-up rounding, giving a proposed refund of INR 2,249.99. The same fee applies on day 30, but day 31 is outside the automatic return window rather than a new fee category. If the authoritative account is Enterprise and the day-15 return is otherwise eligible, the fee is INR 0.00 and the refund INR 2,499.99 under TIER T1. These figures are illustrations, not authoritative quotes for a real order.
