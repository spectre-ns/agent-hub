# Inventory: from the supplier to the shelf

- slug: inventory
- length: 418 s planned, 433 s rehearsed (narration at about 150 words a minute)
- pack: medical-device (Fundy Medical Instruments, with its demo's supply chain)
- audience: quality and operations leads at small regulated manufacturers
- promise: every lot on the shelf can say who approved its supplier, who approved its order, how it was tested and who released it. People decide and sign; the workflow checks every move against one signed policy.
- story: STORY.md, video 4, its first half (the second is scripts/inventory-hold.md, "Inventory: one bad lot, held and accounted for"). One job: a mouthpiece from lot BM-2409 cracked (complaint CMP-1); what is left of the lot is held on NC-1 (the other video's story), and its replacement is bought from a second source. The walk is supplier approval (inventory-supplier: Listed, Proposed, Approved), the order (inventory-purchase: Draft, In approval, Ready to place, Placed, Complete) and its delivery (inventory-receive: Draft, In inspection, Released, with each test result judged as it is recorded, inventory-result). The walk log is out/v3/inventory/walk.md; Ken records the tests, as in its third run.
- before recording: a fresh demo install of its own, with a fresh state folder (the track's anchors are kept there: with the anchors of an earlier install the Track page says the track does not verify). Set the passphrase of Ines Doucet, who signs three times on camera; Ken Boudreau signs nothing; Omar Haddad is seen only on the Track page. No agent acts in the walk. The recorder attaches three fictional PDFs from out/v3/inventory/files/ (written by walk.py). Script order is recording order. The browser's address bar stays out of frame; switching person is a cut. Each submit (a form's Create, a move's or decision's own button), and each page or dialog the hub is slow to open (a link followed from a list, a record's tab, the release dialog), is made in a cut: under load the hub takes seconds to answer one, so the viewer sees the cursor on it, or the form or dialog filled, then the page after it. Three stage strips, each named at its left, changed at each hand-over. Supplier: Listed, Proposed, Approved. Order: Draft, In approval, Ready to place, Placed, Complete. Delivery: Draft, In inspection, Released.

## Scene 1: The problem

- sign in as: none (a story card)
- page: a story card (problem)
- shots:
  1. Problem card. Title: "A part fails in the field." Four lines build as they are asked: "Which lot was it?" "Who approved that supplier?" "Was the lot ever tested?" "Who let it onto the shelf?"
  2. The foot line comes up under them: "A spreadsheet. A binder. Somebody's memory."
- callouts:
- narration: "A patient blows into a spirometer... and the mouthpiece cracks, and cuts their lip. Back at its maker, the questions start. Which lot was it? Who approved that supplier? Was the lot ever tested... and who let it onto the shelf? At a small manufacturer, the answers are in a spreadsheet, a binder... and somebody's memory."
- backed by: the complaint is the demo's own, CMP-1 "Mouthpiece cracked during a test; patient's lip cut" (packs/medical-device/pack.py `demo`: "During a forced exhalation the mouthpiece cracked. The patient's lip was cut and needed two stitches at the clinic."). The four questions are what the walk answers for the lot that replaces it: the supplier in scenes 4 and 5, the tests in scene 10, the release in scene 11, all of them again in scene 12; for the cracked lot itself, scene 2 shows it has no answers on record. The spreadsheet, the binder and the memory are the series' framing of work done by hand; no product claim.

## Scene 2: The lot from the old system

- sign in as: ines (Ines Doucet, Quality engineer)
- page: "Nonconformance of SL-120, found in complaint" (/NC-1), for a few seconds; then its lot, "SL-120 lot BM-2409" (STK-1), and the move that brought the lot in (MOVE-1)
- shots:
  1. The nonconformance's page, NC-1: the lozenge Open. No stage strip.
  2. The block "After “Reported”", "2 automations ran": "Read the inventory policy in force: ✓ done", "Hold the stock it names: ✓ done".
  3. The cursor on Lot held, "SL-120 lot BM-2409"; a cut to the lot's page, STK-1, the lozenge Quarantined; "Test results 0", "None recorded"; no "Received by" row.
  4. Under "Linked here", Stock moves: the cursor on "receive 120 SL-120 lot BM-2409"; a cut to the move's page, MOVE-1: Reason "opening stock, from the old system"; Posted under "module default (basic)". Hold on the Reason.
- callouts:
  - [Automation] "Held the moment it was reported" on the block "After “Reported”"
- narration: "Here's the same morning in Schooner. What's left of that lot is already on hold: that story has a video of its own. But the lot came over from the old system: no order, no receipt, no test on record. So watch how its replacement comes in."
- backed by: the demo opens NC-1 from CMP-1, reported by Ines, on what is left of BM-2409 (packs/medical-device/pack.py `_contain`). Held at once: modules/inventory/workflows/inventory-nonconformance.toml `[start]` "Reported" (`policy` "Read the inventory policy in force", `contain` "Hold the stock it names"); modules/inventory/pack.py `_nc_contain`; tests/test_medical_device.py `test_the_cut_lip_complaints_mouthpiece_lot_is_held_and_its_disposition_is_signed_by_someone_who_did_not_report_it` (BM-2409, quarantined, 120). Its own video: scripts/inventory-hold.md. From the old system: packs/medical-device/pack.py `_supply` (the 120 of BM-2409 came in as a stock move, reason "opening stock, from the old system", before the regulated policy was signed: the move's page says "Posted under: module default (basic)"); the lot has no goods receipt and no test results, so no order either (walk log, step 1).

## Scene 3: Three workflows, one chain

- sign in as: none (a story card)
- page: a story card (map)
- shots:
  1. Map card. Title: "Stock, in three workflows". Three stages build in turn, each a person's (teal): "Supplier", "approved, and signed"; "Order", "approved, then placed"; "Delivery", "tested, then released".
  2. The line between comes up, in the hub's blue: "No AI. Schooner reads the policy in force, and checks every move against it."
- callouts:
- narration: "Three workflows, end to end. A supplier is approved. An order is approved, and placed. A delivery is tested, and released. There's no AI in this one: the automation is the workflow itself. It reads the policy in force, and checks every move against it."
- backed by: modules/inventory/workflows/inventory-supplier.toml, inventory-purchase.toml and inventory-receive.toml (with inventory-result.toml): each person's work in them is a gate with `signer = "person"` and a `meaning`, or a task for a people's role. No AI: no work in any modules/inventory/workflows/*.toml names a `skill`, so no agent may take one (practicehub/engine.py `Engine.eligibility`); each workflow's page says "Agents may do: nothing". Reads the policy and checks each move: the automation `policy` "Read the inventory policy in force" (action `inventory.policy`, modules/inventory/pack.py `act_policy`, `policy_in_force`) is first on the supplier's proposal, the order's Submit and the receipt; the checks are `act_supplier_check`, `act_order_check`, `act_order_place`, `act_receive` (`receipt_check`) and `act_judge`, each of which reads `policy_in_force` again. docs/workflows.md "States and edges" (states hold work, edges carry automations).

## Scene 4: Supplier: listed, then proposed

- sign in as: ken (Ken Boudreau, Production lead)
- page: All records > Suppliers > Create (/records/Supplier/new); then Parts > "SL-120 Mouthpiece, single patient" > Sources > Add source; then the new supplier's page (SUP-3)
- shots:
  1. The stage strip comes up with the supplier's stages (Listed, Proposed, Approved), named "Supplier". "Create a supplier", filled in a cut: Name "Saltmarsh Plastics Ltd"; Contact person "Quality desk"; Phone; Approved for "Injection-moulded mouthpieces (SL-120), to Fundy's drawing"; Approved until, a year from the day; Notifies changes: Yes. The cursor goes to Approved for and Approved until; Evaluation: "Saltmarsh first article report.pdf" is attached on camera. Click Create.
  2. The supplier's page, SUP-3: the lozenge Listed; the buttons "Propose for approval…", "Suspend…", "Disqualify…". The strip lights Listed.
  3. A cut: Parts > "SL-120 Mouthpiece, single patient" > "Add source": Supplier "Saltmarsh Plastics Ltd"; Supplier's code "SP-MP-07"; Lead time 14; Unit price 0.45. Add. The part's Sources now list "SP-MP-07" above "BM-MP-22".
  4. A cut back to the supplier: click "Propose for approval…". The dialog, "from Listed to Proposed": Approved for and Approved until, as written; the person box is filled, and the dialog sent, in a cut (see UI gaps).
  5. The page: the lozenge Proposed. The strip lights Proposed. The block "After “Proposed”", Ken Boudreau, "2 automations ran": "Read the inventory policy in force: ✓ done", "Check the proposal and list the parts it covers: ✓ done". In Details, Approved parts: "SL-120 Mouthpiece, single patient", "SP-MP-07".
  6. The status line: "at Approve the supplier", "Waiting for Stock quality", "Due in 9d".
- callouts:
  - [Rule] "Listed: nothing is ordered from it yet" on the lozenge "Listed"
  - [Automation] "Policy read, proposal checked" on the block "After “Proposed”"
  - [Automation] "Schooner wrote in the parts" on "Approved parts"
  - [Automation] "Sent to quality, with a due date" on the status line, "Approve the supplier"
- narration: "Ken, who runs production, lists a second supplier for the mouthpiece: what it would supply, until when, and how it was evaluated. Listed is all it is: nothing can be ordered from it yet. So he names it as a source of the part, and proposes it. That move has its own automations: Schooner reads the policy in force, checks the proposal, and writes in the parts it would cover. Then it sends the approval to quality, with a due date... not to Ken, who wrote it."
- backed by: modules/inventory/types/Supplier.toml (it starts as `listed`; the move "Propose for approval" requires `scope` and `approved_until`; `approved_parts` is written `by = "workflow"`). Nothing ordered from a supplier that is only listed: modules/inventory/pack.py `supplier_problem` ("is not an approved supplier: under the policy in force stock is ordered only from a supplier quality has approved"), `PRESETS["regulated"]` (`approved_suppliers_only`); tests/test_inventory_levels.py `test_at_regulated_an_order_goes_only_to_an_approved_supplier_in_date_and_another_person_approves_it`. The source: modules/inventory/types/SupplierPart.toml (part of the part). What the proposal sets off: modules/inventory/workflows/inventory-supplier.toml `[start]` "Proposed" (`policy`, then `check` "Check the proposal and list the parts it covers"); `act_supplier_check` (it says what it is approved for and until a day not yet past; the parts its active sources list are written on it). To quality, with a due date, never its writer: the same workflow's work `approve` (a gate: role stock-quality, `signer = "person"`, `not_by = ["record.editors"]`, `due = "10d"`); Ken holds production, stock-keeper and purchaser, not stock-quality (packs/medical-device/pack.toml `[[members]]` ken); tests/test_inventory_levels.py `test_at_regulated_quality_approves_a_supplier_for_its_scope_parts_and_date_never_its_writer`. The supplier is made up for the walk (walk log, step 2); its report is a fictional PDF the walk writes.

## Scene 5: Supplier: approved

- sign in as: ines (Ines Doucet, Quality engineer): the switch from Ken is a cut
- page: Your work (/), then the supplier's page (SUP-3) > "Approve…"
- shots:
  1. Ines's Your work, Ready for you: the row SUP-3, "Approve a supplier", "Due in 9d". A cut to it.
  2. The supplier's page: Evaluation "Saltmarsh first article report.pdf"; Approved parts. Under Decide: "Approve…" and "Send back…".
  3. Click "Approve…". The dialog: What follows, "Note the day it was approved"; "Deciding is your electronic signature: “I approve this supplier for the scope and parts listed, until the date given”". She types her passphrase in "Your passphrase, to sign" and clicks "Approve: sign and decide".
  4. The page: the lozenge Approved. The strip lights Approved, every chip ticked. The block "After “Approve”", Ines Doucet, "1 automation ran": "Note the day it was approved: ✓ done". In Details: Approved on, the day; Approved until.
- callouts:
  - [Automation] "In her list, with its due date" on the row "Approve a supplier" in Ready for you
  - [Person decides] "Ines approves, with her passphrase" on the signature line, "Deciding is your electronic signature"
  - [Automation] "Schooner noted the day" on "Note the day it was approved"
- narration: "Ines [ee-NESS] finds it waiting in her work. She reads the evaluation... and approves. That's her signature, given with her passphrase: for this scope, these parts, until this date. And from now on, Schooner checks every order, and every delivery, against that approval."
- backed by: inventory-supplier.toml work `approve` (meaning "I approve this supplier for the scope and parts listed, until the date given") and edge `approve` "Approve" (`approved-on` "Note the day it was approved"). The passphrase is asked again at every signature on a page, and an agent never signs: practicehub/web/server.py `_sign_prompt`, `_confirm_signer`; `signer = "person"`. Every order and delivery checked against the approval: modules/inventory/pack.py `supplier_problem` (approved, in date, for each part), called by `act_order_check`, `act_order_place` and `receipt_check`; tests/test_inventory_levels.py `test_an_order_from_a_supplier_whose_approval_lapsed_is_refused`, `test_a_receipt_from_a_supplier_whose_approval_lapsed_or_that_was_suspended_is_refused`. In her list: Ines holds stock-quality (packs/medical-device/pack.toml `[[members]]` ines); the row is in her Ready for you (walk log, step 4).

## Scene 6: Order: written, checked, sent for approval

- sign in as: ken (Ken Boudreau, Production lead): the switch from Ines is a cut
- page: Purchase orders > Create (/records/PurchaseOrder/new), then the order's page (PO-2) > "Submit…"
- shots:
  1. The stage strip changes to the order's (Draft, In approval, Ready to place, Placed, Complete), named "Order". "Create a purchase order", filled in a cut: Supplier "Saltmarsh Plastics Ltd"; one line: Part "SL-120", Ordered 300, Unit price 0.45; Purchasing requirements "Moulded to Fundy's SL-120 drawing in medical-grade polypropylene. A certificate of conformance with each lot." The cursor goes to the quantity and the requirements. Click Create.
  2. The order's page, PO-2: the lozenge Draft, "at Write the order and submit it". The strip lights Draft.
  3. Click "Submit…". The dialog, "from Draft to In approval"; the person box is filled, and the dialog sent, in a cut (see UI gaps).
  4. The page: the lozenge In approval. The strip lights In approval. The block "After “Submit”", Ken Boudreau, "2 automations ran": "Read the inventory policy in force: ✓ done", "Check the order and freeze its lines: ✓ done".
  5. In Details: Purchasing requirements; the line "SL-120 Mouthpiece, single patient", Ordered 300, Received 0, Accepted 0; Total 135.00; and under them the note "A Purchase order that is In approval is not edited."
- callouts:
  - [Automation] "Checked before anyone signs" on "Check the order and freeze its lines"
  - [Automation] "Lines frozen, total worked out" on the row "Total"
  - [Rule] "No edits while it is being approved" on the note "A Purchase order that is In approval is not edited"
- narration: "Now Ken can write the order: three hundred mouthpieces, and what the supplier must meet. He submits it... and before anyone signs, Schooner checks it. Is the supplier approved, and in date, for this part? Are the requirements written? Then it freezes the lines, and sends it for approval."
- backed by: modules/inventory/types/PurchaseOrder.toml (`lines`, `requirements` "Purchasing requirements"; `locked = ["in-approval", "approved", "placed"]`); modules/inventory/workflows/inventory-purchase.toml state `draft` (a wait, "Write the order and submit it") and edge `submit` (`policy`, then `check` "Check the order and freeze its lines"); modules/inventory/pack.py `act_order_check` (at least one line, each part in use; the supplier approved in date for each part, `supplier_problem`; "under the policy in force an order says its purchasing requirements"; then the lines written with nothing received or accepted, the total and the supplier's name); tests/test_inventory_levels.py `test_at_regulated_an_order_goes_only_to_an_approved_supplier_in_date_and_another_person_approves_it` ("its lines are frozen while it is approved"). Sent for approval: the work `approve` (role inventory-manager, `due = "3d"`, `escalate_to = "inventory-manager"`).

## Scene 7: Order: approved, then placed

- sign in as: ines (Ines Doucet, Quality engineer), then ken: each switch is a cut
- page: Your work (/), then the order's page (PO-2) > "Approve…"; then, as Ken, Your work > the order > "Done…"
- shots:
  1. Ines's Your work: the row PO-2, "Order stock", "Due in 2d". A cut to it; click "Approve…". The dialog: "Who does “Place the order with the supplier”": she picks Ken Boudreau; "Deciding is your electronic signature: “I approve this order: the supplier, the parts, the quantities and the purchasing requirements are right”". She types her passphrase and clicks "Approve: sign and decide".
  2. The page: the lozenge Ready to place, "at Place the order with the supplier", "Ken Boudreau given, not yet taken", "Due in 1d". The strip lights Ready to place.
  3. Cut to Ken's Your work, Ready for you: the row PO-2, "Ken Boudreau given, not yet taken". A cut to it; click "Done…": Supplier's reference: he types "SP-SO-0193" and clicks Done.
  4. The page: the lozenge Placed, "at Receive what was ordered". The strip lights Placed. The block "After “Placed”", Ken Boudreau, "1 automation ran": "Check the supplier again and note the order placed: ✓ done". In Details: Supplier's reference "SP-SO-0193"; Placed on, the day.
- callouts:
  - [Person decides] "Approved by Ines, not its author" on the signature line, "Deciding is your electronic signature"
  - [Automation] "In Ken's list, by name" on Ken's row "Ken Boudreau given, not yet taken"
  - [Automation] "The supplier checked again at placing" on "Check the supplier again and note the order placed"
  - [Automation] "It waits for its deliveries itself" on the status line, "Receive what was ordered"
- narration: "Ines didn't write this order, so she can approve it. She names Ken to place it... and signs. So it's in Ken's list, as his. He sends it to the supplier, and records their reference. As he does, Schooner checks the supplier again: an approval can lapse after an order is signed. Then the order waits, by itself, for what it ordered."
- backed by: inventory-purchase.toml work `approve` (a gate: role inventory-manager, `signer = "person"`, `not_by = ["record.editors"]`, meaning as shown); Ines is the one inventory manager and did not write the order (packs/medical-device/pack.toml `[[members]]`; the order is Ken's, walk log step 6). A named person, chosen where the work is set going: docs/workflows.md "Work goes to a person, chosen where it is set going"; practicehub/engine.py `Engine.assignments_needed`, `Engine.assignable`. The work `place` (a task: role purchaser, field "Supplier's reference", `due = "2d"`) and edge `place` "Placed" (`placing` "Check the supplier again and note the order placed"); modules/inventory/pack.py `act_order_place` ("its supplier may have been suspended, or its approval lapsed, since the order was approved"); tests/test_inventory_levels.py, the same test ("approved, but its supplier suspended before it was placed: it goes back, never to the supplier"). Waits by itself: state `placed`, work `receive` (a wait, `until = "record.open_lines == 0 or record.status != 'placed'"`); after it the order is in nobody's list (walk log, step 9).

## Scene 8: The shortcut the hub sends back

- sign in as: ken (Ken Boudreau, Production lead)
- page: Stock moves > Create (/records/StockMove/new)
- shots:
  1. The strip stays on the order's, at Placed: the order is still waiting. Lower third, held until the testing starts (scenes 8 to 10): "Demonstration: ordered and delivered on the same day." "Create a stock move": Kind: Receive (picked on camera); Part: "SL-120 Mouthpiece, single patient"; Quantity: 300; To: Stores (filled in a cut). Click Create.
  2. The draft "receive 300" (MOVE-6): he clicks "Submit for posting"; the box "Move it to submitted?" is confirmed in a cut.
  3. The page comes back with the lozenge Sent back. The block "After “Submit for posting”": "Read the inventory policy in force: ✓ done", "Check the move against the stock: ✓ done", "Send the move back: it cannot post: ✓ done". In Details, Why it was sent back: "under the policy in force a delivery comes in only on a goods receipt (against a placed purchase order; from an approved supplier; inspected before it is used): receive it on one". Hold on it.
- callouts:
  - [Rule] "Only on a goods receipt" on the row "Why it was sent back"
- narration: "When the cartons arrive, the quick way is to book them straight into stock. Ken tries it: a plain receive, with no order behind it. Schooner sends it back, and says why. Here, a delivery comes in one way."
- backed by: modules/inventory/workflows/inventory-post.toml edge `submit` "Submit for posting" (`policy`, `check` "Check the move against the stock", `refused` "Send the move back: it cannot post"); modules/inventory/pack.py `_plan_receive` (the `Refused` "under the policy in force a delivery comes in only on a goods receipt …"); modules/inventory/types/StockMove.toml `reject_reason` ("Why it was sent back"); tests/test_inventory_levels.py `test_at_regulated_stock_comes_in_only_on_a_receipt_against_a_placed_order_line_and_never_over_it`; tests/test_medical_device.py `test_mouthpieces_come_in_only_on_an_inspected_receipt_and_someone_other_than_their_receiver_releases_them`. Nothing was posted: the part's On hand is unchanged (walk log, step 10).

## Scene 9: Delivery: received, and in inspection

- sign in as: ken (Ken Boudreau, Production lead)
- page: Goods receipts > Create (/records/GoodsReceipt/new), then the receipt's page (GR-3) > "Receive…"
- shots:
  1. The stage strip changes to the delivery's (Draft, In inspection, Released), named "Delivery". "Create a goods receipt", filled in a cut: Part "SL-120 Mouthpiece, single patient"; Purchase order "Order from Saltmarsh Plastics Ltd"; Quantity 300; Received into Stores; Lot number "SP-1001"; Condition on arrival. On camera, the cursor goes to the Quantity, the Packing slip and the Certificate of conformance are attached, and the cursor goes to the Purchase order. Create.
  2. The receipt's page, GR-3: the lozenge Draft, "at Record what came in and receive it". The strip lights Draft.
  3. Click "Receive…". The dialog, "from Draft to In inspection": "Who does “Release or reject the lot”": Ines Doucet or Omar Haddad are offered; he picks Ines Doucet, and the dialog is sent.
  4. The page: the lozenge In inspection, "at Release or reject the lot", "Ines Doucet given, not yet taken", "Due in 4d". The strip lights In inspection. The block "After “Receive”", Ken Boudreau, "1 automation ran": "Check the delivery and post its lot into stock: ✓ done".
  5. In Details, what the hub wrote: Order line 1; Supplier "Saltmarsh Plastics Ltd"; Stock received "SL-120 lot SP-1001"; Stock move "receive 300 SL-120 lot SP-1001"; Every required test passed: No.
- callouts:
  - [Automation] "Checked against its order line" on "Check the delivery and post its lot into stock"
  - [Automation] "Posted into stock: in inspection" on the lozenge "In inspection"
  - [Automation] "The release is in Ines's list" on "Ines Doucet given, not yet taken"
- narration: "That way is a goods receipt: what came, how many, which lot... against which order. Ken receives it, and Schooner checks it against its order line: the order placed, the right part, nothing over, the supplier still approved. Then it posts the lot into stock... in inspection. It's counted, but nobody can use it. And its release is already in Ines's list: whoever received a lot doesn't release it."
- backed by: modules/inventory/types/GoodsReceipt.toml (one lot against an order line; the move "Receive" stamps `received_by`); modules/inventory/workflows/inventory-receive.toml state `draft` (a wait), edge `receive` "Receive" (`receiving` "Check the delivery and post its lot into stock"); modules/inventory/pack.py `act_receive` and `receipt_check` (the order placed, a line of it for this part, nothing over what the line ordered across all its receipts, the supplier approved in date for the part), `_plan_receive` (under a policy that inspects, the stock's status is inspection), `totals` (stock in inspection is on hand, not available); tests/test_inventory_levels.py `test_at_regulated_stock_comes_in_only_on_a_receipt_against_a_placed_order_line_and_never_over_it` ("on hand, never available while it waits"; "nothing in inspection is used"). Released by someone other than its receiver: the work `release` (a gate: role stock-quality, `signer = "person"`, `not_by = ["record.editors"]`, `due = "5d"`, `escalate_to = "stock-quality"`); the dialog offers only Ines and Omar (walk log, step 12).

## Scene 10: Inspection: tested, and judged

- sign in as: ines (Ines Doucet, Quality engineer), then ken: each switch is a cut
- page: Your work (/), then the receipt's page (GR-3); then, as Ken, its lot (STK-4) > "Add test result"; the result (TR-4); the receipt again
- shots:
  1. The strip stays at In inspection. Ines's Your work: the row GR-3, "Receive a delivery", "Ines Doucet given, not yet taken", "Due in 4d". The cursor on it; a cut to it.
  2. The receipt: under Decide, only "Reject…". In Details, Tests: "Certificate of conformance (required): not yet recorded; Wall thickness (required): not yet recorded".
  3. Cut to Ken, on the lot, "SL-120 lot SP-1001" (STK-4), the lozenge Inspection, its "Add test result" dialog open, Test "Wall thickness" picked (all in the cut); the lower third comes down with it; Measured value "1.26"; Equipment: he types "caliper" and the box takes "Digital caliper (FMI-EQ-003)".
  4. A cut to the result's own page, "Wall thickness: pass" (TR-4), the lozenge Recorded. The block "After “Entered”", Ken Boudreau, "1 automation ran": "Judge the result against its test's limits: ✓ done". In Details: Measured value 1.26; Equipment "Digital caliper"; Result Pass; How it was judged "1.26 mm: within 1.1 to 1.4 mm".
  5. A cut to the second result's dialog, on the lot: Test "Certificate of conformance"; Seen: Pass; the certificate, "SP-1001 certificate.pdf", attached as its Evidence on camera.
  6. A cut to the receipt, as Ines: Every required test passed: Yes; Tests "Certificate of conformance (required): passed; Wall thickness (required): passed".
- callouts:
  - [Rule] "No release until its tests pass" on the button "Reject…" under Decide
  - [Automation] "Judged against its limits" on the row "How it was judged"
  - [Rule] "Only with equipment in calibration" on the row "Equipment"
  - [Automation] "Counted: every required test passed" on the row "Every required test passed"
- narration: "Ines opens it. For now, all Schooner offers her is Reject. The part says what a lot must pass: a wall thickness, within limits... and the supplier's certificate. Ken records the measurement, and the caliper he used. Schooner judges it against the limits. And it checked that caliper too: out of calibration, the reading would have been refused. Then the certificate, attached. Two required tests... two passes."
- backed by: the part's tests are the demo's (packs/medical-device/pack.py `_supply`: "Wall thickness", required, 1.1 to 1.4 mm; "Certificate of conformance", required, evidence attached); modules/inventory/types/TestTemplate.toml (`required`, `min`, `max`, `needs_attachment`), TestResult.toml (`value`, `instrument` "Equipment", `evidence`, `judged` "How it was judged"; a recorded result is locked). Reject is all that is offered: inventory-receive.toml edge `release` "Release for use" has `when = "record.tests_passed"`; the walk log, step 13, lists what Ines is offered before and after. Judged as it is recorded: modules/inventory/workflows/inventory-result.toml `[start]` (`judge` "Judge the result against its test's limits"); modules/inventory/pack.py `act_judge`, `judge` ("1.26 mm: within 1.1 to 1.4 mm"). The caliper: `equipment_problem` (the record it names is equipment kept with a calibration due date, in service, its calibration not due before the day tested; under a policy that inspects, a measured value names it); packs/medical-device/types/Equipment.toml (`calibration_due`); tests/test_medical_device.py `test_a_measured_value_is_recorded_only_with_equipment_in_service_and_calibrated_through_the_day_it_was_tested`. Counted: `receipt_tests`, `lot_tests` (every required test has a recorded pass and no recorded result failed). Ken records the results, Ines releases: walk log, "Ken testing instead of Ines (third run)": the same pages, with Ken's name on the two results' blocks, and Ines offered the release afterwards.

## Scene 11: Released, and the order completes

- sign in as: ines (Ines Doucet, Quality engineer): the switch from Ken is a cut
- page: the receipt's page (/GR-3) > "Release for use…"; then its order (PO-2) and the order's History tab
- shots:
  1. The receipt: under Decide, "Release for use…" now stands beside "Reject…".
  2. A cut to the "Release for use…" dialog. "Deciding is your electronic signature: “I release this lot for use: its identity, quantity and condition were checked and every required test passed”". The person box above it is filled in a cut (see UI gaps). She types her passphrase and clicks "Release for use: sign and decide".
  3. The page: the lozenge Released. The strip lights Released, every chip ticked. The block "After “Release for use”", Ines Doucet, "1 automation ran": "Release the lot into stock: ✓ done".
  4. The cursor on Purchase order, "Order from Saltmarsh Plastics Ltd"; a cut to PO-2, the lozenge Complete. The strip changes back to the order's, with Complete lit and every chip ticked. Its line: Ordered 300, Received 300, Accepted 300; Lines still to come 0.
  5. The cursor on History; a cut to that tab: "Everything came in → Complete", and the stage Complete with the automation mark ⚙︎, "where it is now".
- callouts:
  - [Automation] "Offered once every required test passed" on the button "Release for use…"
  - [Person decides] "Ines releases the lot, and signs" on the signature line, "Deciding is your electronic signature"
  - [Automation] "Schooner released the lot" on "Release the lot into stock"
  - [Automation] "The order completed by itself" on the History row "Everything came in"
- narration: "And now Schooner offers the release. Ines signs for it: identity, quantity, condition, and every required test passed. Schooner releases the lot, and counts it against the order. And since everything ordered has now come in, and been accepted... the order completes. By itself."
- backed by: inventory-receive.toml edge `release` (`when = "record.tests_passed"`; `releasing` "Release the lot into stock"), work `release` (meaning as shown); modules/inventory/pack.py `act_release_receipt` (its tests counted again, then a posted release move with the receipt as its authority), `refresh_order` (received and accepted counted from the order's goods receipts; a line is still to come until accepted reaches what was ordered); inventory-purchase.toml state `placed`, work `receive` (`until = "record.open_lines == 0 …"`) and edge `complete` "Everything came in"; tests/test_inventory_levels.py `test_at_regulated_a_lot_waits_in_inspection_until_its_required_tests_pass_and_someone_else_releases_it` (released, the lot available, the order complete with no line still to come). The order's History shows the stage Complete "Moved here by automation" (walk log, step 16).

## Scene 12: Ask the questions again

- sign in as: ines (Ines Doucet, Quality engineer), then omar: the switch is a cut
- page: Stock (/views/inventory-stock); then the receipt's Signatures tab (GR-3); then, as Omar, Settings > Track (/track)
- shots:
  1. The stage strip comes down. The Stock view, Lots: under Available, "SP-1001 · Quantity 300", beside BM-2410; the cracked lot, BM-2409, is still under Quarantined (the other video's story), and the demo's waiting delivery, BM-2411, under Inspection. The cursor rests on SP-1001.
  2. The receipt, "Receipt of SL-120 lot SP-1001 from Saltmarsh Plastics Ltd" (GR-3), opened on its Signatures tab, which shows the details too. One frame holds every answer: Lot number "SP-1001"; Tests "Certificate of conformance (required): passed; Wall thickness (required): passed"; Purchase order "Order from Saltmarsh Plastics Ltd"; Supplier "Saltmarsh Plastics Ltd"; Received by Ken Boudreau; and under them the signature row: Ines Doucet, "I release this lot for use: its identity, quantity and condition were checked and every required test passed", its version and its time. The cursor goes to each as it is asked.
  3. Cut to Omar: Settings > Track. The banner: "The track verifies: … events, each chained to the one before, every signature valid."
- callouts:
  - [Automation] "A trail the work left behind" on the receipt's row "Tests"
  - [Person decides] "Released by Ines: signed" on the signature row, "I release this lot for use"
  - [Rule] "Each event chained to the one before" on the banner "The track verifies"
- narration: "So ask those questions again... of the lot on the shelf now. Which lot? Was it tested? Who released it, on which order, from which supplier? Every answer is on its record... and every decision behind it is signed. Nobody built that trail: it's what the work left behind, every event chained to the one before."
- backed by: modules/inventory/views/inventory-stock.toml (Parts; Lots by status); after the walk SP-1001 and BM-2410 are available, BM-2409 quarantined on NC-1 and BM-2411 in inspection on GR-2 (walk log, steps 1 and 20). The receipt names its order, its supplier, who received it and its tests (modules/inventory/types/GoodsReceipt.toml; `act_receive`, `receipt_tests`); its signature and the order's and supplier's are on their Signatures tabs (walk log, steps 5, 8, 15). The track: practicehub/track.py (`append`: each event's hash covers the one before; `verify`); the Track page's banner, read by a policy owner (Omar holds regulatory-affairs, a policy owner: packs/medical-device/pack.toml `[grants.regulatory-affairs]`).

## Scene 13: One policy, and what comes round by itself

- sign in as: ines (Ines Doucet, Quality engineer): the switch from Omar is a cut
- page: All records > Inventory policies > "Inventory policy: regulated" (/IPOL-1); then Settings > Workflows > "Hold stock past its expiry" (/workflows/inventory-expiry) and "Review a supplier before its approval lapses" (/workflows/inventory-supplier-review)
- shots:
  1. The policy in force, IPOL-1: the lozenge In force. Its Details: Level: Regulated; under it, Receive only against a purchase order: Yes; Approved suppliers only: Yes; Deliveries inspected and released: Yes; Held stock leaves only by a nonconformance: Yes. Lower third, from the second sentence: "You validate it for your own use."
  2. Settings > Workflows > "Hold stock past its expiry": its first line, "Each morning, a lot still available after its expiry date is held where it stands…"; in its Details, On schedule: "every day at 06:00"; Agents may do: nothing.
  3. "Review a supplier before its approval lapses": On schedule: "every day at 07:00".
- callouts:
  - [Rule] "Each check is a switch" on the row "Deliveries inspected and released"
  - [Rule] "One signed policy sets the level" on the row "Level"
  - [Automation] "Every morning, by itself" on "every day at 06:00"
- narration: "Every check you just watched is a switch in one signed policy. This one's set to regulated: written to ISO 13485 [I-S-O thirteen four eighty-five] and 21 CFR 820 [twenty-one C-F-R eight-twenty]. A level lower, the same module runs a clinic's stockroom: suppliers just listed, deliveries straight into use. And each morning, by itself, Schooner holds any lot past its expiry... and sends a supplier whose approval is about to lapse for review."
- backed by: modules/inventory/types/InventoryPolicy.toml (`level`: basic, tracked, regulated; each switch); modules/inventory/pack.py `PRESETS` and `policy_in_force`; the demo's policy is signed by Ines (packs/medical-device/pack.py `_supply`; inventory-policy.toml gate `sign-own`, meaning "I put this inventory policy into force") and shows every control its level turns on (`act_policy_fill`; tests/test_medical_device.py `test_the_policy_signed_shows_every_control_its_level_turns_on_and_each_part_in_use_was_approved_under_it`). Written to: docs/inventory.md, its compliance map ("Clauses are ISO 13485:2016 unless marked; 21 CFR 820 (QMSR) incorporates ISO 13485 by reference") and "What the software does not satisfy alone" ("The practice … validates the hub for its intended use"); the header of packs/medical-device/pack.toml. A clinic's stockroom a level lower: docs/inventory.md, the levels table (suppliers listed; "a receipt brings its lot straight into use") and "A corner store or a clinic at basic or tracked never sees a supplier approval, an inspection or a nonconformance unless its own policy turns one on"; the module's own demo is a clinic's supply room under the basic policy (modules/inventory/pack.py `demo`), and the clinic overlay installs it (packs/harbourview/pack.toml `modules`); tests/test_inventory_levels.py `test_at_basic_a_goods_receipt_brings_its_lot_straight_into_use_and_a_move_still_receives`, `test_at_tracked_an_order_needs_no_approval_and_any_listed_supplier_will_do`. Each morning: modules/inventory/workflows/inventory-expiry.toml (`schedule = "daily 06:00"`, "Hold the expired lot"; `act_expire`; tests/test_inventory_levels.py `test_at_regulated_the_morning_check_opens_a_nonconformance_for_stock_it_holds_as_expired`) and inventory-supplier-review.toml (`schedule = "daily 07:00"`, sixty days before the approval lapses; `test_a_supplier_is_reviewed_before_its_approval_lapses_and_renewed_or_suspended`). Neither is shown happening: the demo has no lot with an expiry date and no approval within sixty days of lapsing.

## Scene 14: Who did what

- sign in as: none (a story card)
- page: a story card (recap)
- shots:
  1. Recap card. Title: "From the supplier to the shelf". Three columns build in turn. People: "Ken: bought, received, tested", "Ines: 3 decisions, each signed". Agents: "None in this one". The hub: "Ran 7 checks", "Routed 4 steps, each with a due date", "Posted 2 stock moves", "Completed 1 order".
  2. The line under them: "Every question has an answer."
- callouts:
- narration: "So, who did what? Ken bought, received and tested. Ines approved the supplier, the order and the release... and signed each one. No agent, this time. Schooner did the rest: it checked every move against the policy, sent each step on with its due date, posted the stock... and completed the order by itself. A part failed in the field... and for the lot on the shelf now, every question has an answer."
- backed by: counted from the walk as walked (out/v3/inventory/walk.md and walk-run.json, scenes 4 to 11 here), with Ken recording the tests (third run). Ken: wrote and proposed the supplier, wrote, submitted and placed the order, tried the plain receive, received the delivery and recorded both test results. 3 signed decisions, all Ines's: the supplier approved, the order approved, the lot released. 7 checks: the automations named "Check …" or "Judge …" on the pages (the proposal; the order; the supplier again at placing; the plain move, refused; the delivery; two results). 4 steps routed, each with a due date: Approve the supplier, Approve the order, Place the order with the supplier, Release or reject the lot. 2 stock moves posted: MOVE-7, the receipt's receive into inspection, and MOVE-8, its release (MOVE-6 was refused, never posted). 1 order completed by the hub: PO-2. No agent: scene 3.

## Scene 15: Close

- sign in as: none (end card)
- page: a story card (close)
- shots:
  1. End card: "Schooner" / "Agents prepare. People decide. Schooner does the rest." Under it: [CTA line: owner supplies; blank until then]
- callouts:
- narration: "Schooner. Agents prepare. People decide... Schooner does the rest."
- backed by: the series' close; no new claim.

## UI gaps

- The person box on a move names the wrong work where the next work depends on the policy. On the supplier's "Propose for approval…" and the order's "Submit…", "Who does “Approve the supplier”" (and "… “Approve the order”") is the box for the one-person alternative (`approve-own`), so the name Ken picks is dropped and the page then reads "Waiting for Stock quality" (or "Waiting for Inventory manager"). Scenes 4 and 6 fill it in a cut, neither box nor name the choice, and say "sends it to quality" and "sends it for approval". Fixed, the status lines would read "Ines Doucet given, not yet taken" and scene 5 could say she was named.
- The "Release for use" dialog asks "Who does “Release or reject the lot”": the work the record would go back to if the hub refused the move. It is required. Scene 11 fills it in a cut and boxes the signature line. Its "What follows" also lists the refusal ("Keep it in inspection: it can no longer be released").
- A list draws a record's flag in red whatever it says: a lot's "Test results" list shows "PASS" in red, and a part's or a receipt's "Stock items" list shows "AVAILABLE" in red. Scene 10 cuts from the Add form to the result's own page, and from the second Add straight to the receipt; scene 12 uses the receipt's Tests row and the Stock view. Scene 4 points at PART-2's Sources: its Stock items list (with the red AVAILABLE) is just below.
- The supplier's History reads "Proposed → Proposed" (the entry edge and the state share a name). Its History tab is not shown.
- The refused stock move's status line reads "Sent back · Post a stock move, 2nd time · at Revise the move that was sent back", and its block ends "Then, “Written”: Walk it from rejected: ✓ done". Scene 8 boxes "Why it was sent back".
- The order's create form offers Received and Accepted columns to type in, beside Ordered. They are left empty (the form is filled in a cut). In its Part cell a part's code or name is typed ("SL-120"): a record's key typed there picked another part ("PART-2" gave "SL-200 SpiroLite Mini").
- The Equipment box on a test result suggests every record its writer may read (69 of them), not only equipment. Ken types "caliper", which leaves one.
- A due badge counts whole days left: "Due in 9d" for work due in ten days. The narration says "with a due date", never a number.
- The completed order's page still shows "After “Placed”" as its last move; only its History says "Everything came in". Scene 11 goes to the History tab.

## Open questions

- "Saltmarsh Plastics Ltd" is made up for the walk: the demo has no moulder waiting to be listed (kept, as decided).
- Order and delivery happen on the same day on camera. The lower third over scenes 8 to 10 says so ("Demonstration: ordered and delivered on the same day.").
