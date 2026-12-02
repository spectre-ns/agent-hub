# Inventory: one bad lot, held and accounted for

- slug: inventory-hold
- length: 262 s planned, 268 s rehearsed (narration at about 150 words a minute)
- pack: medical-device (Fundy Medical Instruments, with its demo's supply chain)
- audience: quality and operations leads at small regulated manufacturers
- promise: when a part fails in the field, Nova has already held the lot, and nothing moves it until people sign for what becomes of it; a delivery that fails inspection is held, and its nonconformance opened, by the same workflow. People decide and sign; the workflow checks every move against one signed policy.
- story: STORY.md, video 4, its second half (the first is scripts/inventory.md, "Inventory: from the supplier to the shelf"). One job: a mouthpiece from lot BM-2409 cracked (complaint CMP-1), and the lot is held on NC-1. On camera, Kayla rejects the demo's other waiting lot at inspection (GR-2, BM-2411, no certificate), and the hub holds it and opens NC-2 by itself; then NC-1 walks inventory-nonconformance from Open through its signed disposition (scrap) and its verification to Closed. The walk logs: out/v3/inventory/walk.md (NC-1, steps 1 and 17 to 20, and "Also tried": the rejection) and out/v3/inventory-hold/walk-run.txt (this script's order, walked on a fresh demo by walk_hold.py).
- before recording: a fresh demo install of its own, with a fresh state folder (the track's anchors are kept there). Set the passphrases of Kayla Doucet, who signs twice on camera, and Omar Haddad, who signs once. No agent acts in the walk. Script order is recording order: the rejection comes before NC-1's disposition. The browser's address bar stays out of frame; switching person is a cut. Each dialog's own button (the decision or the move), and each page or dialog the hub is slow to open (a link followed from a list or a record, a record's tab, a decision's dialog), is made in a cut: under load the hub takes seconds to answer one, so the viewer sees the cursor on it, or the dialog filled, then the page after it. Two stage strips, changed at each hand-over. Nonconformance: Open, Disposition, Verification, Closed. Delivery: Draft, In inspection, Rejected.

## Scene 1: The problem

- sign in as: none (a story card)
- page: a story card (problem)
- shots:
  1. Problem card. Title: "A part fails in the field." Three lines build as they are asked: "Where's the rest of that lot?" "How many are on the shelf?" "Who's stopped anyone using them?"
  2. The foot line comes up under them: "A walk to the stockroom. A note taped to a bin. Hoping everyone sees it."
- callouts:
- narration: "A patient blows into a spirometer... and the mouthpiece cracks, and cuts their lip. The first question at its maker isn't why. It's: where's the rest of that lot? How many are on the shelf... and who's stopped anyone using them? At a small manufacturer, that's a walk to the stockroom, a note taped to a bin... and hoping everyone sees it."
- backed by: the complaint is the demo's own, CMP-1 "Mouthpiece cracked during a test; patient's lip cut" (packs/medical-device/pack.py `demo`: "During a forced exhalation the mouthpiece cracked. The patient's lip was cut and needed two stitches at the clinic."). The three questions are what the walk answers: the lot and the hold in scene 2, what became of it in scenes 5 to 8. The walk, the note and the hope are the series' framing of work done by hand; no product claim.

## Scene 2: Held, the moment it was reported

- sign in as: kayla (Kayla Doucet, Quality engineer)
- page: "Nonconformance of SL-120, found in complaint" (/NC-1); then its lot, "SL-120 lot BM-2409" (STK-1)
- shots:
  1. The nonconformance's page, NC-1: the lozenge Open, "at Investigate and propose its disposition". The stage strip comes up with the nonconformance's stages (Open, Disposition, Verification, Closed) and lights Open.
  2. Its Details: Lot affected "SL-120 lot BM-2409"; Reported by Kayla Doucet.
  3. The block "After “Reported”", "2 automations ran": "Read the inventory policy in force: ✓ done", "Hold the stock it names: ✓ done".
  4. The cursor on Lot held, "SL-120 lot BM-2409"; a cut to the lot's page, STK-1, the lozenge Quarantined; Quantity 120.
- callouts:
  - [Automation] "Held the moment it was reported" on the block "After “Reported”"
  - [Rule] "Leaves only by a signed disposition" on the lot's lozenge "Quarantined"
- narration: "Here's the same morning in Nova. Kayla, in quality, traced the mouthpiece to one lot, and reported it. The moment she did, Nova held that lot: a hundred and twenty pieces, right where they stand. Nobody can issue them, or build with them, until someone signs for what becomes of them."
- backed by: the demo opens NC-1 from CMP-1, reported by Kayla, on what is left of BM-2409 (packs/medical-device/pack.py `_contain`). Held at once: modules/inventory/workflows/inventory-nonconformance.toml `[start]` "Reported" (`policy` "Read the inventory policy in force", `contain` "Hold the stock it names"); modules/inventory/pack.py `_nc_contain` (a posted hold move with the nonconformance as its authority, the lot held where it stands, Containment written, never rewritten); tests/test_inventory_levels.py `test_at_regulated_a_nonconformance_holds_its_stock_at_once_and_quality_signs_its_disposition_never_its_reporter`; tests/test_medical_device.py `test_the_cut_lip_complaints_mouthpiece_lot_is_held_and_its_disposition_is_signed_by_someone_who_did_not_report_it` (BM-2409, quarantined, 120). Not issued, not built with: modules/inventory/pack.py `plan` ("only available stock is issued") and `plan_build` ("only available stock goes into a build"). Leaves only by a signed disposition: `_nc_guard` (a lot a nonconformance holds is released, returned or written off only by that one's moves; under `nc_required`, held stock leaves quarantine only by a nonconformance's disposition) and the work `dispose` (a signed gate). Walk log, out/v3/inventory/walk.md step 1.

## Scene 3: One workflow

- sign in as: none (a story card)
- page: a story card (map)
- shots:
  1. Map card. Title: "Nonconforming stock". Four stages build as they are named: "Open", a person's (teal), "reported; the lot held"; "Disposition", a person's, "proposed, then signed"; "Verification", a person's, "carried out, then verified"; "Closed", the hub's (blue), "kept on the record".
  2. The line between comes up, in the hub's blue: "No AI. The automation is the workflow itself."
- callouts:
- narration: "A nonconformance is one workflow: reported, a disposition proposed, signed, carried out... verified, and closed. There's no AI in this one. The automation is the workflow itself."
- backed by: modules/inventory/workflows/inventory-nonconformance.toml (states open, disposition, verification, closed; the works `dispose` and `verify` are gates with `signer = "person"` and a `meaning`; the edges carry the automations: `contain` on Reported, `checking` on Disposition proposed, `disposing` on Approve the disposition, `closing` on Close). No AI: no work in modules/inventory/workflows/*.toml names a `skill`, so no agent may take one (practicehub/engine.py `Engine.eligibility`); the workflow's page says "Agents may do: nothing". docs/workflows.md "States and edges" (states hold work, edges carry automations).

## Scene 4: A delivery rejected, and held

- sign in as: kayla (Kayla Doucet, Quality engineer)
- page: Stock quality (/views/inventory-quality); then the receipt "Receipt of SL-120 lot BM-2411 from Bay Moulding Ltd" (GR-2) > "Reject…"; then its nonconformance (NC-2); then Stock (/views/inventory-stock)
- shots:
  1. Stock quality: "In inspection 1", the row BM-2411, 200, Bay Moulding Ltd, Tests passed No; its Test summary "Certificate of conformance (required): not yet recorded; Wall thickness (required): passed". The strip changes to the delivery's (Draft, In inspection, Rejected) and lights In inspection.
  2. The cursor on "Receipt of SL-120 lot BM-2411 from Bay Moulding Ltd"; a cut to GR-2, the lozenge In inspection; under Decide, only "Reject…". In Details, Tests: "Certificate of conformance (required): not yet recorded".
  3. A cut to the "Reject…" dialog. What follows, "Hold the lot", "Move to Rejected". A comment, filled in a cut: "No certificate of conformance came with lot BM-2411." The signature line: "Deciding is your electronic signature: “I reject this lot: it does not conform, and it is held”". She types her passphrase and clicks "Reject: sign and decide".
  4. The page: the lozenge Rejected. The strip lights Rejected. The block "After “Reject”", Kayla Doucet, "1 automation ran, 2 records started": "Hold the lot: ✓ done".
  5. Under "Linked here", Nonconformances 1: the cursor on "Nonconformance of SL-120, found in receiving"; a cut to NC-2, the lozenge Open. The strip changes to the nonconformance's and lights Open. The block "After “Reported”", made by the automation, "2 automations ran": "Read the inventory policy in force: ✓ done", "Hold the stock it names: ✓ done". In Details: Found in Receiving; What does not conform "Rejected at receiving inspection on GR-2: …"; Reported by Kayla Doucet; Containment "SL-120 lot BM-2411: already held, now held for it …".
  6. A cut to Stock: Parts, "SL-120": Available 300, On hand 620, Quarantined 320. Lots, Quarantined 2: "BM-2411 · Quantity 200" and "BM-2409 · Quantity 120".
- callouts:
  - [Rule] "Required: not yet recorded" on the receipt's row "Tests"
  - [Person decides] "Kayla rejects it, and signs" on the signature line, "Deciding is your electronic signature"
  - [Automation] "Nova held the lot" on the block "After “Reject”"
  - [Automation] "Opened by Nova, by itself" on NC-2's block "After “Reported”"
  - [Rule] "Two lots held: neither can be used" on the Lots column "Quarantined"
- narration: "It doesn't take a complaint to start one. Another delivery of the same part is sitting in inspection... and its certificate hasn't come. So Kayla rejects it. Watch what that sets off: Nova holds the lot, and opens its nonconformance by itself. Two lots on hold now... and neither can be used by mistake."
- backed by: the demo's lot BM-2411 (200 of SL-120 from Bay Moulding, on PO-1) waits in inspection with its wall thickness passed and no certificate ("BM-2411's has not come yet": packs/medical-device/pack.py `_supply`; GR-2's Certificate of conformance is "Not filled in"). Kayla may reject it: inventory-receive.toml work `release` (a gate: role stock-quality, `signer = "person"`, `not_by = ["record.editors"]`); Ken received it. The edge `reject` "Reject" (`rejecting` "Hold the lot", action `inventory.reject-receipt`, meaning "I reject this lot: it does not conform, and it is held"); modules/inventory/pack.py `act_reject_receipt` (the lot held where it stands; under `nc_required`, a nonconformance opened on it, found in receiving, reported by whoever rejected it, its source the receipt). NC-2 starts like NC-1 (`[start]` "Reported": `policy`, `contain`), its block made by the automation. Neither can be used: `plan` ("only available stock is issued"), `plan_build`, `_nc_guard`. Walked: out/v3/inventory-hold/walk-run.txt step 1 (GR-2 Rejected; STK-3 Quarantined, 200; NC-2 Open; Stock quality: Receipts rejected 1, Open nonconformances 2; Stock: SL-120 Available 300, On hand 620, Quarantined 320; Lots Quarantined 2).

## Scene 5: The bad lot: a disposition proposed

- sign in as: kayla (Kayla Doucet, Quality engineer)
- page: Stock quality (/views/inventory-quality) > Open nonconformances > "Nonconformance of SL-120, found in complaint" (NC-1) > "Propose the disposition…"
- shots:
  1. Stock quality, "Open nonconformances 2": the cursor on NC-1's row, "Complaint"; a cut to NC-1: the lozenge Open; Holds stock: Yes. The strip stays on the nonconformance's, Open lit.
  2. A cut to the "Propose the disposition…" dialog, "from Open to Disposition": Investigation, typed at speed: "Ten pieces measured 0.92 to 1.05 mm at the wall: under the 1.1 mm limit."; Disposition: she clicks Scrap.
  3. At its foot, "Who does “Sign the disposition”": Omar Haddad is the one name offered; under it, "Not Kayla Doucet: whoever reported it does not also do this." She picks him and clicks "Propose the disposition".
  4. The page: the lozenge Disposition, "at Sign the disposition", "Omar Haddad given, not yet taken", "Due in 5d". The strip lights Disposition. The block "After “Disposition proposed”", Kayla Doucet, "1 automation ran": "Hold what it names since, and check the disposition can be carried out: ✓ done".
- callouts:
  - [Rule] "Never signed by whoever reported it" on "Not Kayla Doucet: whoever reported it does not also do this."
  - [Automation] "Checked: it can be carried out" on the block "After “Disposition proposed”"
  - [Automation] "In Omar's list, with its due date" on the status line, "Omar Haddad given, not yet taken"
- narration: "Back to the lot that cut the patient. Kayla measured ten pieces: the walls are too thin. She proposes to scrap it. Who signs that? Not Kayla: she reported it, so Nova doesn't offer her. It goes to Omar, the quality manager... once Nova has checked the scrap can be carried out."
- backed by: modules/inventory/types/Nonconformance.toml (the move "Propose the disposition" asks for `investigation` and `disposition`; `reported_by`); inventory-nonconformance.toml state `open` (a wait, "Investigate and propose its disposition": it is in nobody's list, so she reaches it from the Stock quality view, modules/inventory/views/inventory-quality.toml), edge `propose` "Disposition proposed" (`checking` "Hold what it names since, and check the disposition can be carried out"); modules/inventory/pack.py `act_nc_check`, `_nc_plans` (the moves planned, refused in words when one cannot be carried out). Never its reporter: the work `dispose` "Sign the disposition" (a gate: role stock-quality, `signer = "person"`, `not_by = ["record.reported_by"]`, `due = "5d"`, `escalate_to = "stock-quality"`); the picker leaves out whoever a `not_by` keeps off and says why (practicehub/engine.py `Engine.assignable`; practicehub/hub.py `Hub.not_by_refusal`); Omar holds stock-quality (packs/medical-device/pack.toml `[[members]]` omar, "Regulatory and quality manager"); both tests named in scene 2. Walked: walk-run.txt step 2.

## Scene 6: Signed, and carried out

- sign in as: omar (Omar Haddad, Regulatory and quality manager): the switch from Kayla is a cut
- page: Your work (/), then NC-1 > "Approve the disposition…"; then the write-off, "scrap SL-120 lot BM-2409"
- shots:
  1. Omar's Your work, Ready for you: the row NC-1, "Sign the disposition", "Due in 5d", "Nonconforming stock: Nonconformance of SL-120, found in complaint", "Omar Haddad given, not yet taken". A cut to it: Investigation; Disposition: Scrap.
  2. A cut to the "Approve the disposition…" dialog: What follows, "Carry out the disposition", "Move to Verification", "Verify and close it"; "Who does “Verify and close it”" offers Kayla Doucet and Omar Haddad, and Kayla Doucet is picked in the cut. "Deciding is your electronic signature: “I approve this disposition of the nonconforming stock”". He types his passphrase and clicks "Approve the disposition: sign and decide".
  3. The page: the lozenge Verification, "at Verify and close it", "Kayla Doucet given, not yet taken", "Due in 14d". The strip lights Verification. The block "After “Approve the disposition”", Omar Haddad, "1 automation ran": "Carry out the disposition: ✓ done".
  4. In Details: Disposition signed: Scrap; Holds stock: No; Stock move: "scrap SL-120 lot BM-2409". The cursor on it; a cut to the move's page, the lozenge Posted: Reason "scrapped on NC-1"; Before 120, After 0; Posted for "NC-1 Nonconformance of SL-120, found in complaint".
- callouts:
  - [Person decides] "Omar signs the disposition" on the signature line, "Deciding is your electronic signature"
  - [Automation] "Nova carried it out" on the block "After “Approve the disposition”"
  - [Automation] "Written off by a posted move" on the row "After"
- narration: "Omar finds it in his list, reads what Kayla found... and signs. And one more automation carries out what he signed: Nova posts the write-off. A hundred and twenty pieces, gone from stock. Nobody adjusted a count... and no other move could have taken that lot off hold."
- backed by: inventory-nonconformance.toml work `dispose` (meaning "I approve this disposition of the nonconforming stock") and edge `dispose` "Approve the disposition" (`disposing` "Carry out the disposition"); modules/inventory/pack.py `act_nc_dispose` (the moves planned again, then posted with the nonconformance as their authority; `disposed`, `disposed_on`, `holds_stock`), `_nc_plans` (scrap: "scrapped on NC-1"), `_nc_guard` (no plain release, write-off, return or split moves a lot a nonconformance holds); tests/test_inventory_levels.py `test_a_return_needs_its_rma_a_scrap_writes_stock_off_and_one_holding_nothing_is_voided` and the test named in scene 2 ("nothing but its disposition moves it out of quarantine"). A lot's quantity is changed only by a posted move: modules/inventory/pack.py, the module's opening lines, and `post`. Walked: walk-run.txt step 3 (Disposition signed Scrap; Holds stock No; Stock move "hold …; scrap SL-120 lot BM-2409").

## Scene 7: Verified, and closed

- sign in as: kayla (Kayla Doucet, Quality engineer): the switch from Omar is a cut
- page: Your work (/), then NC-1 > "Close…"; then its Signatures tab
- shots:
  1. Kayla's Your work: the row NC-1, "Verify and close it", "Due in 14d", "Nonconforming stock: Nonconformance of SL-120, found in complaint", "Kayla Doucet given, not yet taken". A cut to it: the lozenge Verification; under Decide: "Close…", "Close with corrective action…", "Reopen…". The cursor goes to Details, Stock move: "hold SL-120 lot BM-2409; scrap SL-120 lot BM-2409".
  2. Click "Close…". The dialog: What follows, "Record the day it was closed", "Move to Closed"; it asks for no person. "Deciding is your electronic signature: “I verified this nonconformance: its disposition was carried out and the stock is as it says”". She types her passphrase and clicks "Close: sign and decide".
  3. The page: the lozenge Closed. The strip lights Closed, every chip ticked.
  4. The cursor on Signatures; a cut to that tab: the cursor on Omar Haddad, "I approve this disposition of the nonconforming stock" (the decision), then on Kayla Doucet, "I verified this nonconformance: its disposition was carried out and the stock is as it says" (the proof); each with its version and its time.
- callouts:
  - [Person decides] "Kayla verifies it was done" on the signature line, "Deciding is your electronic signature"
- narration: "One step left: someone checks it was really done. Kayla verifies the write-off against the lot... and signs it closed. Two signatures on the record: the decision... and the proof it was carried out."
- backed by: inventory-nonconformance.toml state `verification`, work `verify` "Verify and close it" (a gate: role stock-quality, `signer = "person"`, meaning as shown, `due = "14d"`, `escalate_to = "stock-quality"`), edge `close` "Close" (`closing`, action `inventory.nc-close`: `act_nc_close` writes `closed_on`); `closed` is final (modules/inventory/types/Nonconformance.toml `final`). The two signatures, each with its signer, time, meaning and the version it covers: the record's Signatures tab (practicehub/track.py `append(signed=…)`). Walked: walk-run.txt steps 3 and 4.

## Scene 8: Ask again

- sign in as: kayla (Kayla Doucet, Quality engineer), then omar: the switch is a cut
- page: NC-1's History tab; then Stock quality (/views/inventory-quality); then, as Omar, Settings > Track (/track)
- shots:
  1. The stage strip comes down. NC-1's History tab: the moves in order, "Reported" by Kayla Doucet; "Propose the disposition", by hand, Kayla Doucet, and "Disposition proposed" with its check under it; "Approve the disposition" by Omar Haddad, with "Carry out the disposition: ✓ done" under it; "Close" by Kayla Doucet, with "Record the day it was closed: ✓ done".
  2. A cut to Stock quality: "Receipts rejected 1", BM-2411, "No certificate of conformance came with lot BM-2411."; "Open nonconformances 1": found in Receiving, Held "STK-3 SL-120 lot BM-2411", Open.
  3. Cut to Omar: Settings > Track. The banner: "The track verifies: … events, each chained to the one before, every signature valid."
- callouts:
  - [Person decides] "The decision, signed" on the History move "Approve the disposition", Omar Haddad
  - [Person decides] "Checked by a second person, signed" on the History move "Close", Kayla Doucet
  - [Automation] "Held, with its own record" on the Open nonconformances row "Receiving"
  - [Rule] "Each event chained to the one before" on the banner "The track verifies"
- narration: "So ask again: where's the rest of that lot? Written off, by a signed decision... and checked by a second person. And the delivery that failed inspection? Held, with a record of its own, where quality will see it. Nobody taped a note to a bin. Every step is on the record, each entry chained to the one before."
- backed by: NC-1's History (each move with who made it, whether it was signed, and what it set going; walk-run.txt step 4) and its Signatures (scene 7). Quality's list is the Stock quality view (modules/inventory/views/inventory-quality.toml: Receipts rejected, Open nonconformances); NC-2's open state is a wait ("Investigate and propose its disposition"), in nobody's Your work. The track: practicehub/track.py (`append`: each event's hash covers the one before; `verify`); the Track page's banner, read by a policy owner (Omar holds regulatory-affairs, a policy owner: packs/medical-device/pack.toml `[grants.regulatory-affairs]`).

## Scene 9: Who did what

- sign in as: none (a story card)
- page: a story card (recap)
- shots:
  1. Recap card. Title: "One bad lot, held and accounted for". Three columns build in turn. People: "2 people", "3 decisions, each signed". Agents: "None in this one". The hub: "Held each lot when it was reported", "Opened 1 nonconformance", "Checked 1 disposition", "Posted 1 write-off", "Kept every step on the record".
  2. The line under them: "Nobody had to remember to stop anyone."
- callouts:
- narration: "So, who did what? Two people made the decisions, and signed them. No agent, this time. Nova did the rest: it held both lots the moment they were reported, checked the scrap could be carried out, posted the write-off... and wrote it all down. Nobody had to remember to stop anyone."
- backed by: counted from the walk as walked (out/v3/inventory-hold/walk-run.txt and walk-run.json, the same moves as the directions). 2 people: Kayla and Omar. 3 signed decisions: GR-2 rejected and NC-1 closed (Kayla), NC-1's disposition (Omar). Held 2 lots: BM-2409 by NC-1's "Hold the stock it names" (MOVE-5, posted when NC-1 was reported, at install, and shown in scene 2) and BM-2411 by GR-2's "Hold the lot" (on camera). Opened 1 nonconformance: NC-2, its block made by the automation. Checked 1 disposition: "Hold what it names since, and check the disposition can be carried out". Posted 1 write-off: "scrap SL-120 lot BM-2409" (Before 120, After 0). Every step on the record: the track. No agent: scene 3.

## Scene 10: Close

- sign in as: none (end card)
- page: a story card (close)
- shots:
  1. End card: "Nova" / "Agents prepare. People decide. Nova does the rest." Under it: [CTA line: owner supplies; blank until then]
- callouts:
- narration: "Nova. Agents prepare. People decide... Nova does the rest."
- backed by: the series' close; no new claim.

## UI gaps

- The "Reject" dialog on GR-2 lists what follows ("Hold the lot", "Move to Rejected") but not that a nonconformance will be opened; the page after it says so ("After “Reject”": "1 automation ran, 2 records started"). Scene 4 boxes the signature line, then shows NC-2.
- NC-1's History tab, the record's changes: the version where the write-off was posted reads "Stock moves: MOVE-5 hold SL-120 lot BM-2409 → MOVE-5 hold SL-120 lot BM-2409" (a change that reads as none: the scrap move added is not named), and the version table above reads "Stock move: hold SL-120 lot BM-2409" where Details reads "hold SL-120 lot BM-2409; scrap SL-120 lot BM-2409". Scene 8 shows the History tab's moves at its top; see the rehearsal sheet for whether these lines are in frame.
- NC-2, an open nonconformance, is a wait: it is in nobody's Your work, only in the Stock quality view. Scene 8 says "quality's list" and shows that view.
- Fixed since the first rehearsal, and filmed as fixed: "Approve the disposition…" lists "Carry out the disposition", "Move to Verification", "Verify and close it" and asks who verifies (Omar picks Kayla in the cut); the verification is in Kayla's list, "Due in 14d"; the work panel's "needs: corrective action" note is gone; the "Close" dialog asks for no person and its "What follows" and "After “Close”" read "Record the day it was closed"; due badges read the full days ("Due in 5d" for a five-day step).

## Open questions

- The recap's "Held 2 lots" counts BM-2409's hold, posted when NC-1 was reported (at install, shown in scene 2 as already done), with BM-2411's, posted on camera.
