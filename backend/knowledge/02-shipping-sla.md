# Shipping SLA

Document ID: SHIPPING
Effective date: 2026-01-01

## S1 — Standard SLA and shipment cancellation

The standard shipping SLA is 5 business days. REGION G1 explicitly overrides this SLA for the Remote region. Cancellation is permitted only before dispatch, when the shipment status is PENDING and the order has not already been cancelled. A dispatched or delivered shipment must not be cancelled automatically. A business-day SLA is a policy target, not a guaranteed arrival date.

### Scope and terminology

Shipping queries include requests about delivery targets, order tracking, delayed or undelivered items, dispatch, cancellation, and the shipping side of a refund operation. The standard shipping service-level agreement (SLA) is a target measured in business days. Do not confuse it with the separate refund window, which is expressed in UTC calendar days in REFUNDS R1. A delivery target does not establish that a package has been delivered and is not itself proof of a delayed order. The actual shipment state comes from the shipping record.

For a Standard region account, explain the five-business-day target. For a Remote region account, retrieve and apply REGION G1; its scoped eight-business-day target overrides this general number. Neither policy states an exact arrival date for a particular order. The support agent must distinguish a published service target from a tracking event or carrier promise. The account's authoritative region is required when the customer is asking which target applies to a particular account.

### Shipment states and action scope

| Shipment status | Meaning for automated operations |
|---|---|
| PENDING | Pre-dispatch state; a paid order may be evaluated for cancellation under REFUNDS R1 |
| DISPATCHED | The shipment is no longer in the automated pre-dispatch cancellation scope |
| DELIVERED | Do not cancel the completed delivery; evaluate a delivered-item return using the verified delivery date where applicable |
| CANCELLED | Do not automatically cancel it again or treat the cancelled state as a fresh refundable order |

The order delivery status and shipment record should tell a coherent story. A paid order alone is not evidence that cancellation is still possible. If the order appears pending but the shipment is recorded as dispatched, do not use merely the more convenient state to authorize a cancellation. Verify or escalate conflicting records. The same applies when a user says the shipment has not left the warehouse but the authoritative status does not establish that fact. A customer note is not a shipping-state update.

### Support workflow for a cancellation request

1. Obtain the order ID and retrieve the current shipment and order details. A request like “cancel it” does not identify the correct order until the session or user provides an unambiguous ID.
2. Determine whether the shipment is actually pending and before dispatch. Do not offer an automatic cancellation when the latest records show dispatch or delivery.
3. If the user also requests a refund, apply REFUNDS R1, PAYMENTS P2, and FRAUD F2. Cancellation eligibility and refund eligibility are related but distinct.
4. Show the intended shipment effect, paid amount, fee and proposed refund in the approval preview as required by APPROVAL A1. A statement that cancellation may be possible is not a completed shipment operation.
5. Only after explicit confirmation may the backend execute the approved workflow, following its idempotency and recovery protections. Do not issue a second refund when the earlier operation already succeeded or remains uncertain.
6. Report the actual known shipment and refund states. If cancellation succeeded but refund status is unresolved, say which part is confirmed and which part requires reconciliation or human review.

### Service-level examples

When a customer with a Standard-region account asks, “What is the shipping SLA?”, the supported answer is a five-business-day target [SHIPPING S1], without promising a particular date. A Remote-region query instead uses eight business days [SHIPPING S1; REGION G1]. If the customer only says that they live somewhere remote but the classified account region is not known, explain the two scoped policies or request the authoritative region; do not assign the Remote exception based on that description alone.

An order that is delivered can still be the subject of an eligible return. This does not mean its shipment should be cancelled. An order that is already cancelled cannot simply be sent down the same pre-dispatch path again. If it is part of a recorded operation that cancelled a shipment and subsequently failed, handle the failure through reconciliation or escalation under APPROVAL A2 rather than making a new unrelated cancellation.

### Distinguishing the delivery state from the service target

An order's delivery status SHIPPED corresponds to a DISPATCHED shipment, so the documented automatic cancellation path is no longer available. A status of PENDING is only suitable for a cancellation preview when the authoritative shipment is also PENDING, the order is paid, and the other refund gates are satisfied. A DELIVERED shipment remains delivered when an eligible delivered-return refund is recorded; a return does not automatically reverse the delivery status. A CANCELLED shipment associated with an unfinished refund operation must be reconciled using that operation's existing identity rather than cancelled again.

The five-business-day standard shipping target and eight-business-day Remote shipping target measure the service commitment, not the customer's refund window. A request for an exact arrival date cannot be answered from these generic targets alone.

## S2 — Delays and escalation

When the applicable shipping SLA has been exceeded, or tracking information cannot be verified, escalate to the support operations team. Do not invent tracking events or an exact arrival date.

### Delays and exceptions

A query such as “Where is my order?” should first be answered using the shipment record, if the information is available. Do not supply invented carrier scans, a fictional transport location, a delivery confirmation, or a guaranteed arrival time. If the applicable SLA has been exceeded according to verified information, the case belongs with the support operations team for review. A delay alone does not automatically prove eligibility for a refund outside the conditions in REFUNDS R1.

A shipment that has no verifiable tracking information may still have an authoritative high-level status. Explain only the facts that are present. If the records disagree or do not establish whether the package was dispatched, the agent cannot safely authorize a pre-dispatch cancellation. A case may need clarification or human review. No undocumented service level, extra compensation rate, or carrier-specific rule may be assumed from the customer’s message.

### Escalation handover and communication

In a handover, preserve the order reference, current known shipment state, applicable service target and whether it has been exceeded if established, customer’s request, and any existing operation reference. Identify evidence that remains missing. Avoid declaring a specific delivery ETA when only a generic target is documented. Do not claim that an escalation completed a carrier action, and do not claim a cancelled shipment or completed delivery unless the backend confirms it.

For a case in which the shipment cancellation is confirmed but the refund response times out, distinguish the known cancellation from the uncertain payment effect. The recovery workflow must reconcile using the existing operation identity, not infer that a timeout means failure. PAYMENTS P2 governs duplicate protection and APPROVAL A2 governs review of unresolved partial outcomes. A customer asking again while recovery is pending should receive the latest known state, not a newly issued refund or a promise that the original operation did not occur.

### Handling tracking evidence and partial state

If a customer reports that a parcel is missing, distinguish the complaint from the stored shipment status and the applicable SLA. When a tracking event cannot be verified, provide the known high-level shipment status if available and refer the tracking gap to support operations rather than making up a carrier scan. If a service target was exceeded using verified information, escalate the delay without promising a refund, cancellation or compensation that is not authorized. A cancelled shipment followed by an uncertain refund response is a partial-operation case, not a shipping ETA question; communicate the observed cancellation and reconcile payment status in the existing operation.
