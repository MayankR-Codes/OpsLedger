# Regional Shipping Exceptions

Document ID: REGION
Effective date: 2026-01-01

## G1 — Remote region SLA exception

For an account whose authoritative region is REMOTE, the shipping SLA is 8 business days instead of the 5-business-day standard SLA in SHIPPING S1. This scoped exception overrides only that SLA value; all shipment cancellation, tracking, and escalation rules stay unchanged. STANDARD region accounts retain the standard SLA. The target is not a guaranteed arrival date.

### Scope of the regional exception

This document is a targeted amendment to the general shipping service-level agreement. It addresses accounts classified in the authoritative order-support database as belonging to the REMOTE region. The regional classification is separate from the account tier, product category, shipment status, payment status, inspection outcome and refund eligibility. It does not define cities, postal codes, geographic boundaries or a method for classifying a new address. Do not infer a remote designation merely because a customer provides an address that sounds distant or rural. Use the account classification recorded by the support system.

The applicable shipping target is selected by matching the account's stored region to the policy scope. SHIPPING S1 provides the general five-business-day target. G1 explicitly replaces that target with eight business days when the account region is REMOTE. For a STANDARD region, the general policy continues to provide the applicable target. The specific exception only overrides the named numeric service target, which makes it a clear example of a scoped policy conflict. It is not an instruction to ignore the remainder of SHIPPING S1.

### Decision matrix

| Authoritative region | General target | Applicable target | Governing documents |
|---|---:|---:|---|
| STANDARD | 5 business days | 5 business days | SHIPPING S1 |
| REMOTE | 5 business days | 8 business days | SHIPPING S1 and REGION G1 |
| Missing or unresolved classification | 5 business days is the general rule | Account-specific target cannot be verified | Explain documented scopes or ask for authoritative clarification |

For the Remote-region row, the general and specific rules are not averaged or combined. The specific rule replaces the general number. The additional business-day scope does not apply to a Standard-region account. If the stored account classification is unavailable, do not assert that the specific customer qualifies for one or the other. A general educational answer may explain both documented targets and their applicability, but an account-specific answer requires the account's verified region.

### Unchanged policies and limitations

The refund return period in REFUNDS R1 is counted in UTC calendar days from verified delivery. That period is not modified by the shipping SLA. A Remote-region customer does not receive a longer automatic return period merely because the shipping target is longer. Their restocking fee, payment conditions and any applicable waiver are governed by REFUNDS R2, TIER T1 and ADDENDUM AD1, not by G1. An eight-business-day shipping target is not a promise that a refund can be issued automatically on a particular date.

The shipment cancellation rule also remains the same. Cancellation is permitted in the documented pre-dispatch pending state, not for a dispatched or delivered shipment regardless of region. A remote address or delay does not independently authorize cancellation, remove a fraud hold, override an existing refund, change account tier, or act as a human approval. Follow SHIPPING S1, FRAUD F2, PAYMENTS P2 and APPROVAL A1 for those actions.

This document does not establish a specific carrier, transport route, shipment surcharge, weekend service promise or guaranteed delivery date. The agent cannot infer such details from the number of business days. When explaining the target, avoid converting it to a specific arrival date without verified evidence. A claim that a package is delayed should be based on the applicable target and available shipment information; do not fabricate tracking events to justify a conclusion.

### Customer-support scenarios

- **Known Standard region:** A customer asks about the applicable delivery target for their account. State the five-business-day standard SLA with SHIPPING S1. Do not add an exception that does not apply.
- **Known Remote region:** A customer asks whether the normal five-business-day target applies. Explain that the general rule is five business days, but the stored Remote classification brings the order under G1, which specifies eight business days. Cite both the general and overriding sections.
- **Customer only claims to be Remote:** The user provides a descriptive location, but the account region is unknown. Explain the documented conditional exception and request verified classification before assigning a personalized SLA.
- **Remote account asks for a cancellation after dispatch:** Decline the automatic pre-dispatch cancellation path because the shipment has already dispatched. The Remote exception addresses the service target only, and does not change shipment-state restrictions.
- **Remote account asks for a refund after day 30:** Apply the delivered-return window from REFUNDS R1. Do not extend the window by the difference between the two shipping targets.
- **Delivery target exceeded or tracking unknown:** Escalate under SHIPPING S2 based on the verified information, rather than inventing a tracking update or promising a particular package arrival date.

### Handover and evidence requirements

When a regional case needs human review, include the order reference, authoritative region if available, current known shipment status, applicable SLA, and any unresolved discrepancy. If the exception was used, retain both policy references in the explanation so the reviewer can see why the general target was not selected. Explicitly distinguish the published policy target from a real tracked delivery estimate. Do not silently update account classification, create a refund, or change a shipment through a policy-only response. Actual data-changing actions require the separately documented workflow and explicit approval.

### Combining region with other verified account facts

For an Enterprise account in the STANDARD region, the general shipping SLA remains five business days; the Enterprise classification affects an eligible restocking fee, not a shipping target. For a Standard account in the REMOTE region, the shipping SLA is eight business days; the remote classification by itself does not waive a restocking fee. For a Remote-region Enterprise account, the scoped shipping target and the scoped tier fee exception are evaluated independently and neither replaces the other. A Remote account that receives a delivery has the same 30-calendar-day automatic return window as a Standard account, counted from its verified delivery date.

An account region missing from the authoritative facts cannot be derived from a user's address, postcode, claimed remoteness or an unverified note. If the question is general, explain the conditional five- and eight-business-day targets. If it is about a particular order, retrieve its actual region and shipment evidence. A delivery target does not authorize a cancellation after dispatch or establish a specific arrival date. The region document has no rule for regional shipping charges or a geographic eligibility list.
