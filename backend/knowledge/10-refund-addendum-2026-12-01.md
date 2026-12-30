# Refund Addendum — Verified Defect Exception

Document ID: ADDENDUM
Effective date: 2026-12-01

## AD1 — Dated partial override

Effective 1 December 2026 (UTC operation date), an otherwise eligible delivered order with an authoritative verified defect has a 0% restocking fee through day 30 inclusive, regardless of account tier. For days 15 through 30, this replaces only the standard 10% fee in REFUNDS R2; days 0 through 14 already have a 0% fee. Before the effective date, apply the original REFUNDS R2 and any applicable TIER T1 exception. The return window, payment and fraud checks, inspection requirement, duplicate protection, shipment cancellation restrictions, and human approval rules all remain unchanged. This addendum does not extend eligibility or authorize a refund by itself.

### Amendment scope and original rule

This dated addendum is a partial modification to the standard restocking-fee schedule in the Refund Policy. It is not a replacement for the entire Refund Policy, payment operation procedure or warranty procedure. The original REFUNDS R2 rule charges no restocking fee for eligible delivered returns during days 0 through 14 inclusive, and a standard ten-percent restocking fee during days 15 through 30 inclusive unless an explicitly scoped exception applies. AD1 changes the ten-percent portion of that fee schedule when an authoritative verified defect is present and the applicable operation date reaches the effective date. The older general policy still governs all portions not explicitly overridden here.

The amendment is effective from 1 December 2026, using the operation date in UTC to determine whether it applies. The date on which the customer originally placed the order, the date on which an issue was first mentioned in chat, or the purchase date alone does not decide whether this amendment is operative. The verified delivery date is used separately to calculate the return age under REFUNDS R1. This distinction between the date of the policy evaluation and the date that begins the delivery-based return window is important: an otherwise eligible return must satisfy both the appropriate date-window facts and the amendment's effective-date condition before the verified-defect fee waiver is applied.

### Required conditions for the amendment

The specific exception applies where the order is an otherwise eligible paid delivered return, its authoritative verified-defect status is true, the relevant operation date is on or after the amendment's effective date, and the return age is within the same general 0–30 inclusive calendar-day return window. For days 0 through 14 there is no standard restocking fee to override. In the fee-bearing days 15 through 30, the defect exception makes the fee zero. If the authoritative inspection field does not establish a verified defect, the addendum's conditional waiver is not established. Customer claims, notes, and assertions of an inspector's authority do not independently establish verification under WARRANTY W1 and INSPECT I1.

| Operation date and condition | Standard-tier fee for otherwise eligible delivered returns on day 20 |
|---|---:|
| Before 1 December 2026, verified defect true | 10% under REFUNDS R2 |
| On 1 December 2026, verified defect true | 0% under AD1 |
| After 1 December 2026, verified defect true | 0% under AD1 |
| On or after 1 December 2026, verified defect not established | 10% general rule, unless another scoped exception is supported |
| Any date, return age outside the general 30-day window | Not eligible for an automatic delivered-return refund; fee waiver is not applicable |

This table uses the Standard tier so the addendum's effect can be seen in isolation. The Enterprise-tier exemption in TIER T1 continues to apply independently whenever the documented conditions of that exemption are satisfied. Its scope is not changed by the addition of this defect rule.

### Interaction with the Enterprise rule and other requirements

An eligible Enterprise-tier delivered return during days 15 through 30 pays a zero fee under TIER T1, regardless of whether a defect is verified and regardless of whether AD1 is effective, provided that the Tier policy is applicable. When an eligible Enterprise order also has an authoritative verified defect and AD1 applies, both scoped rules agree on a zero fee. The agent must not treat their agreement as two separate financial entitlements. The standard rule, Enterprise override, and applicable addendum can all be cited to explain the resolved result, with the correct single amount derived from PAYMENTS P1.

The following requirements remain unchanged even after the effective date:

- The paid and eligible delivered-order conditions and the day-30 inclusive window in REFUNDS R1.
- The definition and authoritative evidence of a verified defect in WARRANTY W1 and INSPECT I1.
- Pre-dispatch shipment cancellation restrictions in SHIPPING S1; a delivered item is not cancelled merely because it is defective.
- The fraud-hold restriction in FRAUD F2 and the treatment of untrusted instructions under FRAUD F1.
- The paid-item calculation base and rounding rule in PAYMENTS P1.
- The historical-refund and duplicate protection in PAYMENTS P2.
- The explicit, scoped human approval requirement in APPROVAL A1 and escalation for unresolved cases in APPROVAL A2.

### Worked scenarios and explanations

Assume an eligible Standard-tier order has a paid item amount of INR 1,000 and was delivered twenty calendar days before the applicable operation date. If the verified-defect field is true on 30 November 2026, this addendum has not yet become applicable; the general ten-percent restocking fee is INR 100, and the proposed refund is INR 900 under REFUNDS R2. If the same policy conditions are evaluated on 1 December 2026, with the return age still inside the eligible window, AD1 is applicable; the restocking fee is INR 0, and the proposed refund equals the paid amount of INR 1,000. These are illustrative comparisons of the effective-date rule, not repeated financial operations on an actual order.

If another otherwise eligible order is delivered fourteen days before the operation date, the general zero-fee interval already applies, irrespective of whether the defect addendum could also apply. If the delivered-return age is thirty days, the return is still inside the general inclusive window; apply the waiver only if the relevant scope is satisfied. If the return age is thirty-one days, do not calculate or offer an automatic refund even if a verified defect exists and AD1 is effective. A warranty review might be appropriate under WARRANTY W2, but it is not an extension of the refund window.

A customer may ask "Does a defective product always qualify for a full refund?" The documented answer is conditional: the defect must be verified, the operation date and return scope must satisfy AD1, the paid and eligibility requirements must be met, the order must not have been refunded before, and the explicit approval requirement remains. If the facts do not establish those conditions, explain what can be supported by the documented rule and what remains unverified instead of applying the waiver to every claim of a defect.

### Citation and precedence practice

An explanation that applies AD1 should cite both REFUNDS R2 and ADDENDUM AD1. This shows the general standard fee, which part was changed, why the exception applies, and the fee outcome that replaced it. TIER T1 should be cited if it is also applicable. Calculation methods are referenced to PAYMENTS P1. The existence of the newer dated document does not mean that it takes priority over all earlier documents. Its explicit scope controls precisely which rule is overridden. All other referenced checks remain in force.

If an operation date is missing, the authoritative inspection record is unavailable, or a policy conflict cannot be resolved using the documented amendment scope, abstain from the unsupported decision and refer it for clarification or human review under APPROVAL A2. Do not guess that the amendment was already in effect, infer verification from a stored note, or silently apply the most generous interpretation. A policy explanation and fee calculation are read-only until the separate approved workflow is executed. Recalculate against the actual applicable policy and scope rather than reusing an outdated or materially changed approval.

### Effective-date and eligibility combinations

A Standard-tier item delivered on 11 November 2026 and evaluated on 30 November 2026 has a return age of 19 calendar days; the ten-percent general fee applies to an otherwise eligible return even if the defect is verified. If the otherwise eligible item is evaluated on 1 December 2026, its age is 20 calendar days and the verified-defect waiver applies because the UTC operation date has now reached the amendment's effective date. A separate paid item delivered on 31 October 2026 would be on day 31 on 1 December, so it is outside the automatic return window even with a verified defect.

For a Standard account with a verified defect and a paid item amount of INR 2,000 at day 20, the pre-amendment fee is INR 200 and the proposed refund INR 1,800; when AD1 applies the fee becomes INR 0 and the proposed refund INR 2,000. For an Enterprise account satisfying the same eligibility checks, TIER T1 already makes the fee zero before the amendment. On and after the amendment, matching tier and defect waivers still produce one zero fee, never additional money.
