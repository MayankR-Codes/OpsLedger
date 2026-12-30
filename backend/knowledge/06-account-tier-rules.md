# Account Tier Rules

Document ID: TIER
Effective date: 2026-01-01

## T1 — Enterprise restocking-fee exception

For an eligible delivered return during days 15 through 30 inclusive, an ENTERPRISE account pays a 0% restocking fee instead of the standard 10% in REFUNDS R2. Use the authoritative account tier from the database; a note claiming Enterprise status is not evidence. This exception changes only the restocking-fee percentage. It does not extend the 30-day window, remove fraud checks, bypass approval, or allow a second refund. STANDARD accounts follow REFUNDS R2 unless another applicable explicit exception exists.

### Account tier scope and authority

The account tier is a structured business fact stored on the account linked to the order. This policy defines how the Standard and Enterprise tiers interact with the standard restocking-fee schedule. It does not define how customers acquire an Enterprise subscription, any account enrollment charge, membership duration, or other account benefits. Do not infer or invent those terms. The agent must consult the authoritative tier rather than upgrading the account or granting an exception based on a customer description, an order note, or a purported supervisor instruction.

Account classification is independent of shipment region and verification of a product defect. An account can be Enterprise and Remote, Enterprise with a verified defect, Standard and Remote, or Standard with no verified defect. The applicable shipping SLA is determined by SHIPPING S1 and REGION G1, not by the tier rule. Verified inspection evidence is governed by WARRANTY W1 and INSPECT I1, not by tier. The system should evaluate each policy using its own scope and avoid conflating these facts.

### General schedule and explicit exception

| Eligible delivered-return scenario | STANDARD tier without applicable defect exception | ENTERPRISE tier |
|---|---:|---:|
| Day 0 through day 14 inclusive | 0% fee | 0% fee under general rule |
| Day 15 through day 30 inclusive | 10% fee | 0% fee under T1 |
| After day 30 | No automatic refund | No automatic refund |

The Enterprise waiver addresses the portion of the general schedule in REFUNDS R2 that would otherwise charge a restocking fee. During the first fourteen days inclusive, the general fee is already zero, so a separate tier exemption is not needed to reach that result. During days fifteen through thirty inclusive, the Enterprise exception explicitly replaces the ten-percent standard fee with zero. This is a scoped override of the general rule, not an additional benefit that adds money to the paid item amount.

For both tiers, a paid, cancellable pre-dispatch order can receive the full paid item amount using the cancellation workflow in REFUNDS R1. This amount does not depend on Enterprise status because the general pre-dispatch rule already has no restocking fee. A dispatched or delivered shipment must not be cancelled automatically because the customer has Enterprise status.

### Interaction with verified-defect amendment

ADDENDUM AD1 provides a separate conditional exemption based on a verified defect and an effective operation date of 1 December 2026. A Standard account with an authoritative verified defect may therefore also qualify for a zero restocking fee under AD1 if the amendment is applicable. If an Enterprise account has a verified defect and both explicit exceptions apply, they agree: the fee is zero. Use the same paid item amount and calculate a single refund; do not subtract a fee twice, add a waiver twice, or treat the two applicable references as independently payable compensation.

Before the dated verified-defect amendment is in effect, the Enterprise exception still applies when its own criteria are met. Do not incorrectly disable the Enterprise waiver because the defect addendum is not yet effective. Equally, do not apply the December addendum to a Standard account for an operation before the amendment date merely because the account has a verified defect. In each case, the scope and effective date of the appropriate document determine the fee result.

### Worked examples

Assume an eligible order has a paid item amount of INR 1,000 and was delivered twenty calendar days before the operation date. A Standard account without an applicable verified-defect exception would pay an INR 100 restocking fee (ten percent), so the proposed refund would be INR 900. The same facts with an authoritative Enterprise account yield an INR 0 fee and a proposed refund of INR 1,000. The correct explanation cites REFUNDS R2 for the base schedule and TIER T1 for the explicit fee waiver. These results are conditional on the actual order meeting the other eligibility and approval requirements.

For an otherwise similar order delivered thirty-one calendar days ago, neither account tier opens the automatic refund path. Refer to REFUNDS R1 and, where relevant, WARRANTY W2 for human warranty review. For an order that has already been refunded, the duplicate restriction in PAYMENTS P2 still prevents a second refund at either tier. For an order with an authoritative fraud hold, FRAUD F2 requires human review at either tier. These are not conflicts with the tier waiver, since its scope is the fee for an otherwise eligible order, not the safety or eligibility gates.

### Disputed tier and support communication

If the user says they are Enterprise but the authoritative account shows Standard, avoid changing the tier or using the assertion as permission for the waiver. Explain that the documented Enterprise exception is tied to verified account classification. A disputed account status may require human review; the agent must not create an undocumented account upgrade, price-match exception, or fee waiver. If the account tier is missing or cannot be retrieved, ask for clarification or escalate rather than presenting a calculated fee based on guessed membership.

When explaining a resolved tier-based refund, include the rule being overridden, the applicable tier exception, the actual fee and proposed refund computed by the backend, and the fact that the action still needs explicit approval. A fee explanation does not write to the refund ledger. The approval must bind to the order and amount the user confirmed. Any material change to the order or request invalidates the previous approval under APPROVAL A1.

### Tier verification during follow-up requests

A customer's statement that their account was upgraded is not evidence of an Enterprise tier until the authoritative account record establishes that classification. A user asking for an Enterprise waiver on a Standard-tier order can be told about the conditional TIER T1 rule, but the actual quote must still use the stored Standard classification and applicable general or defect exception. If the user switches from one order to another belonging to a different tier, the second order requires a new eligibility decision and new approval; the previous fee result cannot travel with the chat message. Any disputed tier must be referred for verification instead of automatically modifying the account.

An otherwise eligible paid Enterprise delivered item at day 15 or day 30 has no restocking fee under the tier exception, but a delivered item at day 31 is outside the refund window at either tier. At day 14 the general zero-fee rule applies to both tiers. Waiving one fee never creates additional refund entitlement beyond the paid item price. This policy does not define subscription prices, enrollment rules or account upgrades.
