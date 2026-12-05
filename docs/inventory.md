# Inventory, purchasing, receiving and nonconformance

The inventory module (`modules/inventory`) keeps parts, the lots and serials that hold them, where they are kept, and
the ledger of stock moves and builds that change them. On top of the ledger it buys (suppliers, the sources a part is
bought from, purchase orders), receives (goods receipts, the tests a part's stock is put through and the results
recorded on each lot) and deals with stock that does not conform (nonconformances). This page says how much of that a
practice is asked to do at each level, and which clause of ISO 13485 and 21 CFR 820 (the QMSR) or Part 11 each control
answers. The README's inventory section describes the ledger itself.

## How much is asked: the policy

A signed inventory policy (`InventoryPolicy`) sets the level. With none signed Nova runs at **basic**.

| | basic | tracked | regulated |
|---|---|---|---|
| Who signs adjustments, write-offs, returns, releases | nobody | a second person, or the writer (`signoff = "self"`) | a second person |
| Suppliers | listed | listed | approved by quality for a scope, the parts listed and a date, and reviewed before it lapses |
| Purchase orders | placed as written | placed as written | checked, then approved by someone other than the author before they are placed |
| Receiving | a receipt brings its lot straight into use; a move can still receive | the same, with the over-receipt tolerance | only on a goods receipt against a placed order line, never over it, from a supplier approved in date |
| Inspection | none | none | the lot waits in inspection until its required tests pass and quality releases or rejects it |
| Nonconformance | none opened by Nova; one opened by hand still works | the same | held stock leaves quarantine only by a nonconformance's disposition; a rejected receipt or expired stock opens one |
| Issue order | as named | as named; the first to expire is suggested | the first to expire is issued first |

Each switch can be set on its own, stricter than its level but never looser: `approved_suppliers_only`,
`po_required` (orders approved before they are placed, and stock received only against them), `inspection`,
`nc_required`, `part_approval`, `exact_genealogy`, `fefo` and the tolerances. A corner store or a clinic at basic or tracked never sees a supplier
approval, an inspection or a nonconformance unless its own policy turns one on. A one-person shop sets
`signoff = "self"` and signs its own work: no second-person rule stops it.

A switch left empty takes its level's setting: its form and its page say "As its level sets" (the field's `empty`),
and each switch's help says what each level sets. As the policy is sent for signing, its workflow
(`inventory.policy-fill`) writes that setting into each empty switch, so what is signed, and the policy's page, says
every control in force. What is in force does not change: `effective` reads a switch set to its level's value as it
reads an empty one. The switches it wrote are kept in `from_level`. Revised or sent back, the policy's next pass
empties them again (`inventory.policy-unfill`), so a revision given another level takes that level's settings. A
switch its author set stays as set. Basic has no tolerances, so they stay empty there.

## Purchasing

- **Supplier** (`SUP`): what it supplies (its scope), the parts it is approved for, and until when. Under
  `approved_suppliers_only`, quality approves it, never whoever wrote it (`inventory-supplier`). Sixty days before the
  approval lapses, a purchaser evaluates the supplier and quality renews or suspends it (`inventory-supplier-review`).
  A lapsed or suspended supplier takes no order and no receipt.
- **Supplier part**: the supplier's code for a part, the manufacturer and its part number, the lead time.
- **Purchase order** (`PO`): its lines and the purchasing requirements the supplier must meet. Submitted, it is checked
  (each part's supplier approved and in date, the requirements written). Under `po_required`, someone other than its
  author approves it before a purchaser places it (`inventory-purchase`). It completes when every line has come in, or
  is closed short.

## Receiving and inspection

- **Goods receipt** (`GR`): one lot against an order line. It records the part, how many, the lot and the supplier's
  lot, the expiry, the packing slip and the certificate. Its Receive move names who received it (`received_by`), and
  a receipt against an order that names no supplier is given its order's. Under a policy that orders through placed orders, buys from
  approved suppliers or inspects, the receipt is checked against a placed line, a supplier approved in date for the part,
  and the line's quantity summed over all of its receipts (within the policy's tolerance).
- **Tests and results**: a part names the tests its received stock goes through, with their limits
  (`TestTemplate`). A result (`TestResult`) records the value or what was observed, the equipment, the evidence and
  the date. It is judged against its own test's limits (`inventory.judge`) and is never edited: a wrong one is voided
  and recorded again.
- **Equipment**: a result names the equipment it was measured with (`instrument`), as a record. Inventory keeps no
  equipment of its own, so it may name any record. It is recorded only when that record is equipment kept with a
  calibration due date (a date field `calibration_due`), is in service (in its type's in-use state, else the state it
  starts in), and its calibration was not due before the day it was tested. Under a policy that inspects deliveries, a
  measured value (a test with limits) must name its equipment wherever the practice keeps equipment as records. A
  practice without equipment records writes the instrument's identifier (`equipment`) instead; that cannot be checked.
- **Release or reject** (`inventory-receive`): under `inspection`, the lot waits in inspection. Quality releases it
  once every required test has passed, and the releaser is someone other than whoever received it (when a second
  person is asked for). Or quality rejects it, and it is held. A rejected lot is still to come on its order line.

## Nonconformance

A nonconformance (`Nonconformance`, key `NC`) is stock that does not conform, wherever it was found:

- `found_in`: receiving, production, a complaint, or other;
- the part, and the lots affected (`lots`);
- what was found (`description`), the investigation, and the disposition.

The `inventory-nonconformance` workflow walks it.

1. **Containment, at once.** Opening one holds every lot it names that is still in stock, by posted hold moves that
   name the nonconformance as their authority. No signature is needed. Stock already held is held for it as it stands.
   Stock used up, of another part, or held by another open nonconformance is noted in `containment`, not held. The
   person who opened it is `reported_by`. `containment` is the record of what was held, when and how: "held at once on
   (the day) by hold move (its key), where it stands in (the location)", or "already held, now held for it". Checking
   the disposition runs containment again, and so does reopening; each pass adds to `containment` ("held again") and
   never rewrites it.
2. **Open: investigate and propose.** Whoever investigates writes the investigation and proposes a disposition on
   the record (the move to `disposition`):
   - **use as is**: only with a written `concession`;
   - **rework**;
   - **return** to the supplier: only with its return authorisation (`rma`);
   - **scrap**;
   - **not nonconforming** after all.

   Stock released for use needs `release_to` when it sits in a quarantine location. A disposition that cannot be
   carried out (no concession, no RMA, a lot that expired, nowhere to release it) is sent back to open with the
   reason in `return_reason`.
3. **Disposition: quality signs.** Under a second-person policy (`dispose`), the signer is someone with stock quality
   other than `reported_by`. Under `signoff = "self"` (`dispose-own`), it can be the same person. The meaning signed is
   "I approve this disposition of the nonconforming stock". Once signed:
   - the held stock is released, returned or written off by posted moves that name the nonconformance as their
     authority;
   - reworked stock stays held;
   - sent back, it is investigated again.
4. **Rework** (only for rework). A stock keeper reworks the stock and says what was done. The stock stays held.
5. **Verification: quality closes it.** Under a second-person policy, this is someone other than whoever reworked it,
   in this pass or an earlier one. This is the re-inspection of reworked stock, which is released only when it closes.
   The outcomes are:
   - **close**;
   - **close with corrective action**: only once a corrective action is linked (`[[link]]` `corrective-action`, to
     any record, the core's Record: a qms CAPA, or whatever a practice keeps one in);
   - **reopen**: back to open, its stock held again.

   The disposition cannot be changed after it is signed.
6. **Void.** Only from open, with a reason, and only while it holds no stock. Its work cannot be cancelled while it
   holds stock either.

Held stock and its nonconformance:

- Stock a nonconformance holds is never released, returned or written off by a plain move, nor split.
- A nonconformance disposes only of the stock it holds.
- Under `nc_required` (regulated), any held stock leaves quarantine only by a nonconformance's disposition, and:
  - a receipt rejected at inspection opens one, found in receiving and reported by whoever rejected it;
  - stock the morning check finds expired opens one, found in other with no reporter, so any quality person signs it.
    Expired stock is never used as is.
- Another module can open one (a complaint process, for instance) by creating a `Nonconformance` in `open` with
  `part`, `lots`, `found_in` and `description`. Its workflow starts and holds the stock.

The **Stock quality** view (`inventory-quality`) lists the open nonconformances and the nonconformance work waiting on
someone, next to what is in inspection. Under Held, each lists only the stock it still holds (`held`): what its
disposition released, returned or wrote off leaves it, and reworked stock stays until the rework is verified. Its
containment and its moves still say what it held.

## Compliance map

What the module and the core enforce, clause by clause, and the tests that show it. Clauses are ISO 13485:2016
unless marked; 21 CFR 820 (QMSR) incorporates ISO 13485 by reference.

| Clause | Control | Enforced by | Shown by (tests) |
|---|---|---|---|
| 7.4.1 Purchasing process | Supplier approved by quality for a scope, the parts listed and a date; reviewed before it lapses; lapsed or suspended takes no order and no receipt | `inventory-supplier`, `inventory-supplier-review`, `inventory.post` | `test_at_regulated_quality_approves_a_supplier_for_its_scope_parts_and_date_never_its_writer`, `test_a_supplier_is_reviewed_before_its_approval_lapses_and_renewed_or_suspended`, `test_an_order_from_a_supplier_whose_approval_lapsed_is_refused`, `test_a_receipt_from_a_supplier_whose_approval_lapsed_or_that_was_suspended_is_refused` |
| 7.4.2 Purchasing information | Requirements written on the order; checked and approved by another person before it is placed | `inventory-purchase` | `test_at_regulated_an_order_goes_only_to_an_approved_supplier_in_date_and_another_person_approves_it` |
| 7.4.3 Verification of purchased product | Received only against a placed line, never over it; tests judged against their limits; release signed by someone other than the receiver once every required test passed | `inventory-receive`, `inventory.judge`, `inventory.post` | `test_at_regulated_stock_comes_in_only_on_a_receipt_against_a_placed_order_line_and_never_over_it`, `test_at_regulated_a_lot_waits_in_inspection_until_its_required_tests_pass_and_someone_else_releases_it` |
| 7.5.8 Identification | Part, lot, serial and status on every lot; status changes only by a posted move | StockItem, `inventory.post` | `test_a_lot_changes_only_when_a_move_posts_and_its_posted_moves_add_up` |
| 7.5.9 Traceability | Lot to receipt to order line to supplier lot; split parent; builds' genealogy; the ledger | StockItem, StockMove, Build | `test_a_posted_move_s_ledger_lines_link_the_lots_they_changed_and_its_quantities_are_exact`, `test_a_serial_traces_back_to_everything_in_it_and_a_component_lot_forward_to_every_unit` |
| 7.5.11 Preservation of product | Expired stock held each morning; expired or held stock never issued; first to expire issued first | `inventory-expiry`, `inventory.post` | `test_the_morning_check_holds_expired_stock_once_by_a_posted_move`, `test_expired_stock_is_never_issued_and_the_first_to_expire_goes_first_when_regulated` |
| 7.6 Control of monitoring and measuring equipment | A result names the equipment it was measured with; refused when it is out of service or was due for calibration before the day tested; under inspection a measured value names it | TestResult (`instrument`), `inventory.judge` | `test_a_measured_value_is_recorded_only_with_equipment_in_service_and_calibrated_through_the_day_it_was_tested` (test_medical_device.py) |
| 8.2.6 Monitoring and measurement of product | Result with who, when, equipment and evidence, never edited (voided); the releaser named | TestResult, the release gate | `test_a_result_is_judged_against_its_own_part_and_a_voided_one_no_longer_counts` |
| 8.3.1, 8.3.2 Nonconforming product | Held at once on identification; investigated; disposition signed by quality, never the reporter; held stock moves only by that disposition | `inventory-nonconformance`, `inventory.post` | `test_at_regulated_a_nonconformance_holds_its_stock_at_once_and_quality_signs_its_disposition_never_its_reporter`, `test_at_regulated_held_stock_leaves_quarantine_only_by_a_nonconformance_and_a_rejected_receipt_opens_one` |
| 8.3.2 Concession | Use as is only with a written concession, signed | `inventory-nonconformance` (transition check, `inventory.nc-check`) | `test_at_regulated_a_nonconformance_holds_its_stock_at_once_and_quality_signs_its_disposition_never_its_reporter` |
| 8.3.4 Rework | Reworked stock held until someone other than its reworker verifies it; released only then | `inventory-nonconformance` (`rework`, `verify`) | `test_reworked_stock_stays_held_until_someone_other_than_its_reworker_verifies_it` |
| 8.5.2 Corrective action | Linked before a close with corrective action | `requires_links` | `test_at_regulated_a_nonconformance_holds_its_stock_at_once_and_quality_signs_its_disposition_never_its_reporter` |
| 4.2.5; 21 CFR 820.35 Control of records | Versions, the hash-chained track, locks, voids, no deletion | Core | `test_the_track_detects_tampering`, `test_a_rewritten_track_does_not_verify_without_the_secret` |
| 21 CFR 11.10(e), 11.50, 11.70 | Audit trail; signer, time and meaning on every signature; signature bound to the record as signed | Core, gates | `test_a_signature_cannot_be_stripped`, `test_a_signature_stops_covering_a_record_that_changed` |
| 21 CFR 11.10(f), 11.100, 11.200(a) | Enforced sequence; signatures by named persons only (agents never sign); the passphrase asked again at each signature on a page | Core, gates (`signer = "person"`, `not_by`) | `test_a_signature_asks_for_the_passphrase_and_agents_never_sign`, `test_a_signature_is_not_given_by_whom_its_not_by_names` |

## What the software does not satisfy alone

The module keeps the records and enforces the sequence. These things are the practice's to do, or are outside what the
module covers:

- **The quality system around it (4.1.6, 4.2, 6.2).** The practice writes its own procedures, trains its people on
  them, and validates Nova for its intended use: its policy, its roles and its workflows as configured. The tests
  here are evidence for that validation, not a substitute for it.
- **Signing over the API (11.200).** A signature made over the API is authenticated by the call's bearer token. The
  passphrase is not typed again. A practice that signs through an API client needs its own controls over those
  tokens, or should sign on the page only.
- **Distribution records, UDI and nonconforming product after delivery (7.5.8, 7.5.9.2, 8.3.3).** The module does not sell or
  ship. It keeps no distribution records and assigns no UDI, so it cannot find where delivered product went. A
  complaint process can open a nonconformance for stock still on hand. Recall and advisory notices belong to the
  practice's own processes.
- **Calibration (7.6).** Inventory checks the equipment a result names against its calibration due date and its
  status. Calibrating it, judging what it measured once it is found out of tolerance, and keeping the equipment
  records belong to the practice (a practice that needs it keeps an `Equipment` type and asks for each calibration when it
  falls due). A result that names only an identifier is not checked.
- **Retention.** Records are never deleted, but Nova sets no retention period and never disposes of anything when
  one ends. The practice sets its own and keeps the database and its backups for that long.
- **Builds and inspection.** A build is signed before what it made is used when the policy inspects. It is not routed
  through receiving inspection, and no test results are recorded against a built lot.
- **Complaints and CAPA themselves.** A complaint record and a corrective-action process are not part of inventory.
  The nonconformance links to whatever record a practice keeps for them (the qms module's CAPA, for instance).
