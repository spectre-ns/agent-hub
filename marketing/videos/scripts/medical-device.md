# Medical devices: a quality system nobody has to carry in their head

- slug: medical-device
- length: 360 s (narration at about 150 words a minute)
- pack: medical-device
- audience: quality and regulatory leads at small medical device makers
- promise: the pack's own workflows do the routing a quality manual can only describe: each design phase goes to its lead and then to a reviewer who is not on the project, a lot is offered for release only once every acceptance test has passed, calibration comes round by itself, and the design history and the production record are written as the work is done.
- story: STORY.md, video 2. The walk is a design project (md-design) from Project opened, through six phases and their six signed reviews, to Transferred; a production record (md-dhr) from Built to Released; and the flow calibrator's calibration (md-calibration-due) from Calibration due to Recorded. Then a title card of the pack's other workflows and the video that walks each.
- before recording: a fresh demo install of its own, in a new state folder (`init --force` on a used one keeps the old track's anchors, and scene 13's Track page then says the track does not verify). Set the passphrases of Paul LeBlanc and Ines Doucet, who sign on camera (scenes 5 to 8 and 11). Before scene 3, as June Pyke, the device SpiroLite Filter (SL-150) is registered and its risk management file opened. The cuts inside scenes 6 to 8 (the input document, the requirements, the specification, the verification, the validation and transfer texts) are made in the directions through the hub's own forms and dialogs: real moves by the demo's people, which other videos walk. The recording hub's clock does not run by itself: scene 12 runs the morning's schedules by hand in a cut (`tick`), under the lower third "Today's morning checks, started by hand for the recording." Script order is recording order, and a re-take needs a fresh install. The browser's address bar stays out of frame; switching person is a cut. The stage strip changes with the workflow. For the design project it reads: Planning, Design inputs, Design outputs, Verification, Validation, Transfer, Transferred (a phase's chip stays lit through its work and its review; the page's own status says which of the two it is at). For the production record: Built, In production, Release review, Released. For the calibration: Calibration due, Recorded.

## Scene 1: The problem

- sign in as: none (a story card)
- page: a story card (problem)
- shots:
  1. Problem card. Title: "The audit is next week." Four lines build, each as its sentence starts: "Who reviewed each design phase?" "Who released last month's lot?" "Was the gauge in calibration?" "The manual says who. It can't hand anyone the work."
  2. The foot line comes up under them as the seventh sentence starts: "So a few people carry it in their heads."
- callouts:
- narration: "It's the week before the audit. Who reviewed each phase of your newest design? Who released last month's lot? Was the gauge in calibration? Your quality manual says who should have. It can't hand anyone the work. So a few people carry the system in their heads... and rebuild the history before every audit. What if the procedure did the legwork?"
- backed by: the three questions are the three workflows this video walks (packs/medical-device/workflows/md-design.toml, md-dhr.toml, md-calibration-due.toml); "the manual says who": each names the role that does each step and who is kept off it (their `role`, `assign_to` and `not_by`). The audit, the heads and the rebuilt history are the series' framing of work done by hand (STORY.md, video 2); no product claim.

## Scene 2: The same work, as a workflow you can read

- sign in as: june (June Pyke, Design engineer)
- page: Settings > Workflows > Design and development (/workflows/md-design)
- shots:
  1. The workflow's page: its title, and what it is for ("its lead writes each phase down on the project, and someone with no direct responsibility for it reviews it"). Lower third: "You validate it for your own use."
  2. The diagram, "Where it stops, and how it moves on": Planning (a task, Design engineer), the move "Submit for review", Planning review (a signed decision), the move "Approve" and, on it, the automation "Write the review into the project"; then Design inputs.
  3. Details, at the top right of the page: "Agents may do: nothing".
  4. The stage strip comes up across the top, nothing lit yet: Planning, Design inputs, Design outputs, Verification, Validation, Transfer, Transferred.
- callouts:
  - [Person decides] "A signed review ends every phase" on the Planning review box
  - [Automation] "Automations, written into the move" on "Write the review into the project" under "Approve"
- narration: "Here's the same work in Schooner, on its pack for device makers: written to ISO 13485 [I-S-O thirteen four eighty-five] and 21 CFR 820 [twenty-one C-F-R eight-twenty]. Design and development is a workflow you can read. Six phases... each the same two stops. Its lead does the work, then someone who isn't responsible for it reviews it, and signs. There's no AI in this one. The automation is written into the workflow."
- backed by: written to ISO 13485 and 21 CFR 820: packs/medical-device/pack.toml lines 1-5 and docs/medical-device.md lines 4-5; you validate it for your own use: docs/medical-device.md lines 11-13 (ISO 13485 4.1.6); six phases, each its lead's task and then a review: md-design.toml, states planning to transfer-review (each task `assign_to = "{{record.lead}}"`; each review a gate with `signer = "person"` and `not_by = ["record.lead", "record.editors", <the phase's task>]`, lines 130, 213, 294, 375, 455 and 535); the automation written into the move: each "Approve" edge's `[[edge.do]]` "Write the review into the project" (lines 143-150 and the five like it) and, on the last, "Mark the device's design transferred" (lines 557-564); no AI in this one: no work in md-design.toml, md-dhr.toml or md-calibration-due.toml names a skill and every task is `persons_only = true`, so the page's Details read "Agents may do: nothing" (practicehub/web/server.py `page_workflow`); states hold work and edges carry automations: docs/workflows.md "States and edges".

## Scene 3: Project opened

- sign in as: june
- page: Start work > Design project (/records/DesignProject/new), its create form
- shots:
  1. The empty "Create a design project" form. Lower third, up through this scene: "Demonstration. A fictional device; its phases walked in one sitting." (It goes down as scene 4 opens: held longer, it covers the signing dialogs' passphrase box and signature line.)
  2. Filled at speed: Title "SpiroLite Filter"; Device "SpiroLite Filter (SL-150)"; Design lead "June Pyke"; Started, today; the plan, one sentence ("Phases: plan, inputs, outputs, verification, validation, transfer. Each reviewed by an engineer not on the project and, from verification, by quality."); Risk management file "SpiroLite Filter SL-150 risk management file".
  3. Click Create: the project's page. DP-2, PLANNING, "at Write the design and development plan", "June Pyke given, not yet taken". The stage strip lights Planning.
- callouts:
  - [Automation] "Create starts its workflow" on the PLANNING status
  - [Automation] "The first phase is already June's" on "June Pyke given, not yet taken"
- narration: "June leads design, and she's starting a new device: a filter for the spirometer. She opens its design project, names herself lead... and clicks Create. From here, the workflow carries it. The first phase is already hers: write the plan."
- backed by: June is a design engineer: packs/medical-device/pack.toml member june; Create starts its workflow: packs/medical-device/types/DesignProject.toml line 18 (`workflow = { id = "md-design", … }`) and md-design.toml `[start]` (to = "planning", label "Project opened"); the first phase is its lead's: the planning task's `assign_to = "{{record.lead}}"` (line 97; practicehub/engine.py `Engine._route`); the device and its risk management file are June's own records, made before the scene (out/v3/medical-device/walk.md, "Before the first scene").

## Scene 4: Planning, and who reviews it

- sign in as: june, then paul (Paul LeBlanc, Design engineer): the switch is a cut
- page: the project's page (/DP-2), then Paul's Your work (/)
- shots:
  1. June clicks "Done…". The dialog asks one thing, "What the reviewer should look at". She types "Plan written; risk file opened." and clicks Done.
  2. The page: PLANNING REVIEW, "at Review the design and development plan", "Waiting for Design engineer", "Due in 13d".
  3. She opens "What you may not do here, and why": "Approve: you are its design lead: whoever is its design lead does not also do this".
  4. Cut to Paul's Your work, Ready for you: the row DP-2, "Design and development", "Due in 13d", "Waiting for Design engineer".
- callouts:
  - [Automation] "Offered to engineers not on the project" on "Waiting for Design engineer"
  - [Rule] "Its lead never reviews it" on June's line "you are its design lead"
  - [Automation] "In Paul's list, with its due date" on the DP-2 row in Ready for you
- narration: "She submits the plan for review... and Schooner puts it in front of the design engineers who aren't on the project. June's the lead, so it isn't offered to her. It's in Paul's list, with a due date. If that date passes, management is told."
- backed by: the dialog's one field: the planning task's `fields` in md-design.toml (summary, "What the reviewer should look at"); what the plan needs before its review: DesignProject.toml line 137 (`requires = ["plan", "risk_file"]`); offered to design engineers not on the project: the review's `role = "design-engineer"` (line 126) and `not_by = ["record.lead", "record.editors", "write-plan"]` (line 130), kept by `Engine.eligibility` (practicehub/engine.py) and `Hub.not_by_refusal` (practicehub/hub.py; who wrote a record: `Hub.revision_authors`), which also words June's line; June and Paul are the design engineers (pack.toml `[[members]]`); the due date: `due = "14d"` (line 132; `Engine._route`), which the badge shows as the days left; management is told when it is late: `escalate_to = "management"` (line 133; `Engine._tick`); tests/test_medical_device.py `test_a_design_phase_is_reviewed_by_someone_not_directly_responsible_for_it`.

## Scene 5: Planning review: Paul signs

- sign in as: paul
- page: the project's page (/DP-2), then its "Approve…" dialog
- shots:
  1. Paul opens DP-2. Decide offers "Approve…" and "Needs more work…". He clicks "Approve…".
  2. The dialog, What follows: "Write the review into the project", "Move to Design inputs", "Define the design inputs". He types a comment: "The plan covers each phase and its review."
  3. "Deciding is your electronic signature: “I have reviewed the design and development plan and approve it”". He types his passphrase in "Your passphrase, to sign" and clicks "Approve: sign and decide".
  4. The page that follows: the block "After “Approve”", Paul LeBlanc, "1 automation ran": "Write the review into the project: ✓ done". The strip ticks Planning and lights Design inputs.
  5. Details, Design reviews: the line the hub wrote, with the day's date: "Paul LeBlanc: the design and development plan approved. The plan covers each phase and its review."
  6. Back at the top, the status: DESIGN INPUTS, "at Define the design inputs", "June Pyke given, not yet taken".
- callouts:
  - [Person decides] "Paul reviews the plan, and signs" on "Approve: sign and decide", under the signature line
  - [Automation] "Schooner wrote the review in" on "Write the review into the project", marked ✓ done
  - [Automation] "The next phase: already June's" on "June Pyke given, not yet taken"
- narration: "Paul reads the plan and approves it. That's his electronic signature, so Schooner asks for his passphrase. Now watch what the approval sets off. An automation runs: Schooner writes the review into the project... the date, his name, what he found. And the next phase is already in June's list. One phase done. Five more work the same way."
- backed by: a signed decision: md-design.toml work `review-plan` (lines 122-135: `kind = "gate"`, `signer = "person"`, the meaning as shown); every signature asks for the passphrase again: practicehub/web/server.py `_sign_prompt`, `_confirm_signer`; the review written into the project: edge "Approve", `note-planning-approved` (`record.update`, appending to `reviews` "{{run.today}}, {{review-plan.by_name}}: the design and development plan approved. {{review-plan.comment}}", lines 143-150); the next phase goes to its lead: the inputs task's `assign_to = "{{record.lead}}"` (line 178); the "After “Approve”" block: `Hub.record_activity` (practicehub/activity.py; docs/workflows.md "What the record page shows of a move").

## Scene 6: Design inputs and design outputs

- sign in as: june, then paul: each switch is a cut
- page: the project's page (/DP-2)
- shots:
  1. From here to scene 8 each submit and each signature is shown by its last click: the cut comes in with the dialog already filled (the summary typed, the passphrase in), then the click, then the page that follows. A cut first: June has written the input document DI-401 and named it on the project, and written the inputs as three requirements, each sent to the change board. June's DP-2 at DESIGN INPUTS, "Linked here": Requirements 3, each IN REVIEW. She opens "What you may not do here, and why": "Submit the inputs for review: … every requirement of this project is approved before its inputs are reviewed".
  2. A cut: Omar, on the change board, approves each requirement and signs (the product lifecycle video walks that). The same list: each APPROVED. June clicks "Done…", types "DI-401 and its three requirements." and clicks Done: DESIGN INPUTS REVIEW.
  3. Cut to Paul: "Approve…", a comment, his passphrase, "Approve: sign and decide". The page: DESIGN OUTPUTS, "at Produce the design outputs", June Pyke; "After “Approve”": "Write the review into the project: ✓ done". The strip lights Design outputs.
  4. A cut: June has written the specification SPEC-401, approved in document control, and named it on the project. June: "Done…", "SPEC-401: the filter's specification.", Done: DESIGN OUTPUTS REVIEW.
  5. Cut to Paul: "Approve…", his passphrase, "Approve: sign and decide". The page: VERIFICATION, "at Verify the design", June Pyke. The strip lights Verification.
- callouts:
  - [Rule] "No review until every requirement's approved" on the line "Submit the inputs for review"
  - [Person decides] "Paul signs the inputs" on the first "Approve: sign and decide"
  - [Person decides] "And the outputs" on the second
- narration: "Design inputs. June writes them as requirements, and the change board approves each one: that's the product lifecycle video. Until every one's approved, Schooner won't send the inputs for review. Then she submits... and Paul signs. Design outputs go the same way: the specification, submitted... and signed."
- backed by: the inputs are requirements of the project: md-design.toml lines 182-187 (the task's instructions) and DesignProject.toml lines 140-154 (the checks on "Submit the inputs for review": its documents named, its requirements written, none a draft or in review; the message as shown); a move's checks are kept by whoever makes it: `Hub.move_check_refusal` (practicehub/hub.py); each requirement approved by the change board, never by its author: modules/plm/workflows/plm-requirement.toml lines 78-79 (`not_by = ["record.editors"]`, "I approve this requirement"); Omar is on the change board (pack.toml); Paul's two reviews: `review-inputs` (lines 205-218) and `review-outputs` (lines 286-299); the outputs named before their review: DesignProject.toml lines 161-163; each review written in: `note-inputs-approved`, `note-outputs-approved`; the cuts are the walk's own, by June and Omar (walk.md, "Design inputs" and "Design outputs"); tests/test_medical_device.py `test_the_design_inputs_are_requirements_each_approved_and_the_verification_waits_for_each_to_be_verified`.

## Scene 7: Verification and validation

- sign in as: june, then ines (Ines Doucet, Quality engineer): each switch is a cut
- page: the project's page (/DP-2), then Ines's Your work (/)
- shots:
  1. A cut first: the verification VER-2 of the three requirements was run by June and passed in review by Paul, who did not run it. June's DP-2 at VERIFICATION, "Linked here": Requirements 3, each VERIFIED. She clicks "Done…", types "Every requirement verified: see VER-2." and clicks Done.
  2. The page: VERIFICATION REVIEW, "at Review the design verification", "Waiting for Quality manager".
  3. Cut to Ines's Your work, Ready for you: the row DP-2, "Quality manager". She opens it: "Approve…", a comment, her passphrase, "Approve: sign and decide". The page: VALIDATION, "at Validate the design", June Pyke. The strip lights Validation.
  4. A cut: June has written what the validation did and found. June: "Done…", "Clinic evaluation on first-build filters.", Done: VALIDATION REVIEW.
  5. Cut to Ines: "Approve…", her passphrase, "Approve: sign and decide". The page: TRANSFER, "at Transfer the design to production", June Pyke. The strip lights Transfer.
- callouts:
  - [Rule] "Verified first, then reviewed" on the three VERIFIED statuses
  - [Automation] "From here, the review is quality's" on "Waiting for Quality manager"
  - [Person decides] "Ines reviews, and signs" on "Approve: sign and decide"
- narration: "Verification. Here Schooner checks first: nothing goes for review until every requirement is verified. And from this phase on, the review is quality's... so it goes to Ines [ee-NESS], not to Paul. She signs. Validation: June's work... Ines's signature. Five phases reviewed, and nobody has chased anybody."
- backed by: nothing reviewed until every requirement is verified: DesignProject.toml lines 165-174 (the check on "Submit the verification for review" and its message); a requirement is verified by a verification that passed, reviewed by someone who did not run it: modules/plm/workflows/plm-verification.toml lines 102-103 (`not_by = ["execute", "record.executed_by"]`, "I confirm this verification passed"); the review is quality's from verification on: md-design.toml `role = "quality-manager"` on `review-verification` (line 371), `review-validation` (line 451) and `review-transfer` (line 531); Ines holds quality-manager and Paul does not (pack.toml `[[members]]`); the validation written before its review: DesignProject.toml line 180; the risk file's acceptance is management's signature, not its owner's: packs/medical-device/types/RiskFile.toml lines 161-163; the cuts are the walk's own (walk.md, "Verification").

## Scene 8: Transfer, and Transferred

- sign in as: june, then ines: each switch is a cut
- page: the project's page (/DP-2)
- shots:
  1. A cut first: June has written what was done to transfer the design. June: "Done…", "Process validated; first build made and inspected.", Done: TRANSFER REVIEW.
  2. Cut to Ines: "Approve…". The dialog, What follows: "Write the review into the project", "Mark the device's design transferred", "Move to Transferred". Her passphrase, "Approve: sign and decide".
  3. The page: TRANSFERRED. "After “Approve”", Ines Doucet, "2 automations ran": "Write the review into the project: ✓ done", "Mark the device's design transferred: ✓ done". The strip lights Transferred, every chip ticked.
  4. Details, Design reviews: six lines, each a date, a reviewer and what they found. Under the Details: "A Design project that is Transferred is not edited. It is kept as it is."
- callouts:
  - [Person decides] "The last review is signed too" on "Approve: sign and decide"
  - [Automation] "Schooner marked the design transferred" on "Mark the device's design transferred", marked ✓ done
  - [Automation] "Six reviews, written as they happened" on the Design reviews lines
- narration: "Last, transfer to production. June submits... Ines signs... and this approval carries a second automation. Schooner marks the design as transferred, on the device's own record. Regulatory can't release the device for sale without that. And on the project: six reviews, each with its date, its reviewer and what they found. Nobody compiled that."
- backed by: the transfer written before its review: DesignProject.toml line 187; the last approval's two automations: md-design.toml edge `approve-transfer`, `note-transfer-approved` (lines 548-555) and `mark-transferred` (lines 557-564: `record.update` of `{{run.subject}}`, `design_transferred = true`); only the workflow writes that field: packs/medical-device/types/Device.toml lines 108-113 (`by = "workflow"`); released for sale only once its design is transferred, by regulatory affairs' signature: Device.toml lines 141-149 (the check "its design is not yet transferred to production…") and its `[[signature]]` "Released for sale" (roles regulatory-affairs); tests/test_medical_device.py `test_a_device_is_released_for_sale_only_once_its_design_is_transferred_and_it_is_cleared`; a transferred project is not edited: DesignProject.toml lines 128-129 (`locked`); six reviews: the walk's moves 3, 5, 7, 9, 11 and 13 (walk.md).

## Scene 9: Built

- sign in as: ken (Ken Boudreau, Production lead): the switch is a cut
- page: Start work > Production record (/records/DeviceHistoryRecord/new), its create form
- shots:
  1. The lower third is down. The stage strip changes: Built, In production, Release review, Released. The empty "Create a production record" form.
  2. Filled at speed: Device "SpiroLite (SL-100)"; Lot or serial "SL-2611-003"; Built on, today; Quantity 25; Built by "Ken Boudreau"; Master record documents used: SPEC-201, WI-210, TP-220 and LBL-230 ticked; two acceptance tests, "Volume accuracy, 1/3/7 L | within 3 % or 50 mL | 25 of 25 within | FMI-EQ-001 | Yes" and "Display and battery | TP-220 3 and 4 | 24 of 25: one display dead | | No"; UDI on the label "(01)00876500010019(10)SL-2611-003"; Deviations "None.". The strip lights Built.
  3. Click Create: the page "DHR-2026-0003, lot SL-2611-003". DHR-3, IN PRODUCTION, "at Complete the production record", "Ken Boudreau given, not yet taken", "Due in 2d". The strip lights In production.
  4. Details, Master record documents used: the four documents, each with the version the hub pinned.
- callouts:
  - [Automation] "Numbered, and its work started" on the title "DHR-2026-0003" and the IN PRODUCTION status
  - [Automation] "Ken's to complete, with a due date" on "given, not yet taken" and the due badge beside it
  - [Automation] "Each document pinned as it stood" on the Master record documents used row
- narration: "Now the production floor. Ken's built a lot of the spirometer that's already on sale. He records it: the documents it was built to, each acceptance test, the UDI [U-D-I] on the label. Create starts this workflow too. Schooner numbers the record, puts completing it in Ken's list... and pins each document as it stood today."
- backed by: Ken holds production (pack.toml member ken), and production starts a production record: md-dhr.toml `[trigger] starters = ["production"]` and `[start]` (to = "in-production", label "Built"); Create starts its workflow: packs/medical-device/types/DeviceHistoryRecord.toml line 16; the hub numbers it: its `[number]` (lines 19-22, pattern "DHR-{year}-{seq:04}"; `Hub._take_number`); completing it is its builder's, with a due date: md-dhr.toml lines 28-35 (`assign_to = "{{record.builder}}"`, `persons_only = true`, `due = "3d"`); each document pinned: DeviceHistoryRecord.toml lines 68-76 (`pin = true`: "at the revision they were in when it was built") and `Hub._pinned` (the version and hash of each as it was when named; nobody writes a pin by hand); the SpiroLite is the device on sale: packs/medical-device/pack.py `demo()` (SL-100, released).

## Scene 10: In production: a failed test goes nowhere

- sign in as: ken
- page: the lot's page (/DHR-3)
- shots:
  1. Details, Acceptance tests: the row "Display and battery | TP-220 3 and 4 | 24 of 25: one display dead | — | No".
  2. Ken clicks "Done…", types "SL-2611-003: 25 built and tested." and clicks Done. The dialog answers in red: "That did not go through: Complete the production record is not done yet: to move a production record to release review: a lot with a failed acceptance test is not submitted for release: record the nonconformance and rework or reject it". Hold on it; then he clicks Cancel.
  3. A cut (the unit is reworked and retested), then Ken clicks Edit and, at speed: the row's Result "25 of 25: one display replaced, retested", Passed "Yes"; Deviations "One unit failed the display check: display replaced, unit retested to TP-220 and passed. Rework approved by Ines Doucet." Save.
  4. "Done…", "SL-2611-003: 25 built and tested; one display replaced.", Done. The page: RELEASE REVIEW, "at Review the lot for release", "Waiting for Quality manager", "Due in 2d". The strip lights Release review.
- callouts:
  - [Rule] "No release while a test has failed" on the red refusal
  - [Automation] "Now it goes to quality" on "Waiting for Quality manager"
- narration: "One unit failed its display check, and Ken recorded it that way. Watch what happens when he sends the lot for release. Schooner refuses: a lot isn't offered for release while any acceptance test has failed. So the unit's reworked and retested... the record says so... and now Schooner takes it."
- backed by: a lot with a failed acceptance test is not submitted for release: DeviceHistoryRecord.toml lines 137-151 (the checks on "Submit for release"; the message, line 148); kept by whoever makes the move: `Hub.move_check_refusal` and `Engine._refused_move`; the dialog's words ("That did not go through", "Nothing was saved"): practicehub/web/server.py `page_answer`; tests/test_medical_device.py `test_a_lot_with_a_failed_acceptance_test_is_not_submitted_and_a_released_lot_is_final`; the edit stays on the record's history: practicehub/journey.py ("Changed Acceptance tests, Deviations", Ken Boudreau).

## Scene 11: Release review, and Released

- sign in as: ines: the switch is a cut
- page: Your work (/), then the lot's page (/DHR-3) and its "Release…" dialog
- shots:
  1. Ines's Your work, Ready for you: the row DHR-3, "Production record", "Due in 2d", "Waiting for Quality manager".
  2. She opens it. Decide offers "Release…" and "Reject…". She clicks "Release…": What follows: "Move to Released"; "Deciding is your electronic signature: “I reviewed this lot's production record: it is complete, every acceptance test passed, and the lot is released for distribution”". She types her passphrase and clicks "Release: sign and decide".
  3. The page: RELEASED. Details: "Released by: Ines Doucet", "Released on", today. Under the Details: "A Production record that is Released is final: nothing changes it." The strip lights Released, every chip ticked.
- callouts:
  - [Automation] "In quality's list, not its builder's" on the DHR-3 row
  - [Person decides] "Ines releases the lot, and signs" on the signature line
  - [Automation] "Stamped: who released it, and when" on the Released by and Released on rows
  - [Rule] "Released is final" on "is final: nothing changes it"
- narration: "The lot lands in quality's list: Ines's, not Ken's. He built it, so Schooner doesn't offer him the release. Ines checks the record, and releases the lot with her signature. Schooner stamps who released it, and when. From here the record is final: nothing changes it."
- backed by: release is quality's signed decision, never its builder's: md-dhr.toml lines 59-73 (`kind = "gate"`, `signer = "person"`, `role = "quality-manager"`, `not_by = ["record.builder", "record.editors", "complete"]`, `due = "3d"`, `escalate_to = "management"`, the meaning as shown); Ines holds quality-manager and Ken does not (pack.toml `[[members]]`); the stamp: DeviceHistoryRecord.toml lines 154-159 (`stamp = ["released_by", "released_on"]`; `Hub.stamped`); final: line 133 (`final = ["released", "rejected"]`; `Hub._sealed_write`); docs/medical-device.md, the 8.2.6 row.

## Scene 12: Calibration comes round by itself

- sign in as: ken: the switch is a cut
- page: the lot's page (/DHR-3), then Your work (/), then the flow calibrator's page (/EQ-2)
- shots:
  1. DHR-3, Acceptance tests: "Equipment used: FMI-EQ-001".
  2. The stage strip changes: Calibration due, Recorded. Lower third: "Today's morning checks, started by hand for the recording." A cut: the hub's morning schedules are run by hand (`tick`), and Ken's Your work comes back. Ready for you: the row EQ-2, "Calibrate equipment that is due", "a person must do this", "Waiting for Production".
  3. The lower third is down. He opens it: "Flow calibrator", CALIBRATION DUE, "at Calibrate it" (the block the hub's own move left is not boxed). Details: "Calibration due", ten days from the recording. The strip lights Calibration due.
  4. He clicks "Done…": the dialog asks Calibrated on, As found, Against, Readings, Next due. Filled at speed: today; "In tolerance"; "Reference syringe RS-3 (certificate DEMO-5512)"; "As found 3.002 L; as left 3.002 L."; a year from today. Done.
  5. The page: "After “Calibrated”", Ken Boudreau, "2 automations ran, 1 record started": "Record the calibration: ✓ done", "Set its next calibration: ✓ done". Details: "Calibration due", a year on; "Last calibrated", today.
  6. History tab, the stages across its top: In service, Calibration due, Recorded. The strip lights Recorded. Under "Calibrated → Recorded" he opens "1 step not needed": "Out of tolerance: quality looks at what it accepted".
- callouts:
  - [Automation] "Put in production's list by Schooner" on the EQ-2 row
  - [Person decides] "Ken records what he found" on "As found"
  - [Automation] "Calibration filed, next date set" on "Record the calibration" and "Set its next calibration", each ✓ done
  - [Rule] "Out of tolerance goes to quality" on "Out of tolerance: quality looks at what it accepted"
- narration: "That lot was tested on a flow calibrator. Is it in calibration? Nobody has to remember. Every morning, Schooner looks for equipment due within two weeks... and puts it in production's list. Ken calibrates it and records what he found. Schooner files the calibration and sets the next date. Out of tolerance, and quality would be asked what that meant for everything it had accepted."
- backed by: the acceptance test names its equipment: DeviceHistoryRecord.toml lines 89-91 (the column "Equipment used"); FMI-EQ-001 is the demo's flow calibrator, due in ten days: pack.py `demo()`; every morning, equipment in service due within two weeks: packs/medical-device/workflows/md-calibration-due.toml lines 9-12 (`schedule = "daily 06:30"`, `for_each = "Equipment"`, `where … record.calibration_due <= run.today + 14d …`), fired by the hub's clock (practicehub/engine.py `Engine._tick`) and asked once for each due date (lines 18-25); to production: lines 32-39 (`role = "production"`, `persons_only = true`, `due = "14d"`, `escalate_to = "quality-manager"`); the hub files the calibration and sets the next date: edge "Calibrated", `record-calibration` (`record.create` of a Calibration, lines 79-93) and `next-due` (lines 94-103); out of tolerance goes to quality first: `to-impact` (lines 74-78) and the state "Out of tolerance", work "Assess what it accepted" (lines 105-127: "what it accepted since its last good calibration"); docs/medical-device.md, the 6.3, 7.6 row.

## Scene 13: The history wrote itself

- sign in as: omar (Omar Haddad, Regulatory and quality manager): the switch is a cut
- page: the project's History tab (/DP-2), then the lot's History tab (/DHR-3), then Settings > Track (/track)
- shots:
  1. The stage strip is down. DP-2, History tab, scrolled to its rail: PLANNING, PLANNING REVIEW, DESIGN INPUTS and on to TRANSFERRED, thirteen stages; under it, stage by stage, who did the work, and each review "decided: “Approve”, signed" with its reviewer's name.
  2. DHR-3, History tab: IN PRODUCTION, RELEASE REVIEW, RELEASED; "Changed Acceptance tests, Deviations", Ken Boudreau; "Review the lot for release decided: “Release”, signed", Ines Doucet.
  3. The track: the banner "The track verifies: … events, each chained to the one before, every signature valid."
- callouts:
  - [Automation] "Every stage, written as it happened" on the History rail
  - [Person decides] "Each review signed by its reviewer" on a line "Review the design and development plan", decided “Approve”, signed
  - [Rule] "Each event chained to the one before" on the banner
- narration: "So when the auditor asks... it's already written. Every phase of the design: who did the work, who reviewed it, and their signature. The lot: what failed, what was done, who released it. Each entry went onto the audit trail as it happened, chained to the one before."
- backed by: Omar reads device, design and production records: pack.toml `[grants.regulatory-affairs]`; the History, stage by stage, with who did each piece of work and each move's automations: `Hub.record_journey` (practicehub/journey.py; docs/workflows.md "What the record page shows of a move"); each signature and each event on the track, every event's hash covering the one before: practicehub/track.py `append`, `verify`; the banner: practicehub/web/server.py (the Track page: "The track verifies: … events, each chained to the one before, every signature valid."); docs/medical-device.md, the 4.2.5 row.

## Scene 14: The rest of the pack

- sign in as: none (a story card)
- page: a story card (title)
- shots:
  1. Title card. Title: "The rest of the pack". Six lines build, one for each of sentences three to eight, each a part of the quality system and the video that walks it: "Complaints and reports: “One complaint, start to finish”"; "Field actions: in the pack"; "Documents and training: “Document control”, in two videos"; "CAPA and audits: “After the audit”"; "Suppliers and stock: “From the supplier to the shelf” and “One bad lot”"; "Requirements and changes: “Design inputs you can trace”".
- callouts:
- narration: "Those three workflows are the pack's own. Around them is the rest of the quality system. Complaints and reports, where an agent reads and drafts. Field actions. Documents and training. CAPA [KAP-uh] and audits. Suppliers and stock. Requirements and changes. Most have a video of their own."
- backed by: the pack's other workflows: packs/medical-device/workflows/md-complaint.toml and md-adverse-event.toml (the complaint agent reads and drafts: their work with skills complaint-triage and mdr-draft) and md-field-action.toml; the modules installed with the pack: pack.toml `[practice] requires = ["dms>=9", "qms>=9", "inventory>=12", "plm>=9"]` (modules/dms, qms, inventory and plm, each with its workflows); where each is walked: STORY.md "The eight videos" (1 complaints and reports, 6 documents and training, 5 CAPA and audits, 4 suppliers and stock, 3 requirements and changes); no video walks md-field-action, so its line says "in the pack" and the narration says "most".

## Scene 15: Who did what

- sign in as: none (a story card)
- page: a story card (recap)
- shots:
  1. Recap card. Title: "A design and a lot, start to finish". Three columns build in turn. People, as the second sentence starts: "8 pieces of work", "7 signatures". The agent, as the sixth starts ("No agent in these."): "None in these workflows". The hub, as the seventh starts: "Routed 15 pieces of work", "Set 9 due dates", "Ran 10 automations", "Refused 1 lot with a failed test", "Wrote the audit trail".
  2. The line under them, as the ninth sentence starts ("The manual still says who."): "Nobody carried it in their head."
- callouts:
- narration: "So, who did what? June did the engineering. Ken built the lot. Paul and Ines signed seven times... never for their own work. No agent in these. And Schooner did the rest: it routed fifteen pieces of work, set nine due dates, ran ten automations... and wrote it all down. The manual still says who. The workflow does the legwork."
- backed by: counted from the walk as recorded (out/v3/medical-device/walk.md, "Counted from the walk": `walk.py`'s tally reads the track and the work items of the three runs). 8 pieces of work: `item.completed` by a person (June 6, Ken 2). 7 signatures: `gate.decided`, signed (Paul 3, Ines 4), none by the lead, the builder or a writer of the record (each gate's `not_by`). No agent: no event of the three runs has an agent as its actor. 15 steps routed: `step.activated` for a task or a gate (12 on the project, 2 on the lot, 1 on the calibrator). 9 due dates: the work items' history rows with a due time (six reviews, the lot's two steps, the calibration). 10 automations: `action.ran` with an action (six reviews written into the project, the design marked transferred, the calibration asked for, the calibration recorded, its next date set). 1 refusal: scene 10. The automations are the workflows' own `[[edge.do]]` and `[[start.do]]` entries (docs/workflows.md).

## Scene 16: Close

- sign in as: none (end card)
- page: a story card (close)
- shots:
  1. End card: "Schooner" / "Agents prepare. People decide. Schooner does the rest." Under it: [CTA line: owner supplies; blank until then]
- callouts:
- narration: "Schooner. Agents prepare. People decide... Schooner does the rest."
- backed by: the series' close; no new claim.

## UI gaps

- **The lead's submit asks for no reviewer.** June's "Done…" dialog (scene 4) has one field and no "Who does “Review …”" choice, though the step's own Description on the page says "choose who reviews it" and docs/workflows.md says work set going in the same run is given to a named person. The review therefore reads "Waiting for Design engineer" (later "Waiting for Quality manager"), not a name. The script says the hub offers it to the engineers not on the project, which is what it does; the Description box is in frame in scene 3 shot 3 and is not held. The lot's "Submit for release" (scene 10) is the same.
- **Due badges show the days left, rounded down**: a review due in 14 days reads "Due in 13d", the lot's 3-day steps "Due in 2d". The narration says "a due date" and never the number.
- **A pinned document shows the hub's version of its record, not its revision**: "SPEC-201 … version 1" (scene 9 shot 4) where the document is revision 4. The narration says "as it stood today" and does not say "revision".
- **The device's page has no way to its own record.** /devices/… (where the key DEV-3 and every Devices list lead) shows the device's design projects and risk files, but not its fields or its moves; "Design transferred: Yes" (and "Release for sale") are on /records/Device/…, which nothing links to. Scene 8 therefore stays on DP-2: the automation "Mark the device's design transferred", ✓ done, is what it shows.
- **The calibration's flag is drawn as an alert.** On the calibrator's page after scene 12, "Linked here" lists "Calibration of 2026-11-30: in-tolerance" with the badge IN TOLERANCE in red, and its title carries the raw value "in-tolerance". Scene 12 holds on the top of the page (the "After “Calibrated”" block and the Details); at 1080 lines the red badge is still in frame at the bottom.
- **The calibration's work is due after the calibration is.** The work reads "Due in 13d" (14 days from when it was asked for) on a calibrator whose Calibration due is ten days away. Scene 12 does not box the badge.
- **"Recorded" is the run's state, not the equipment's**: after scene 12 the page's status reads IN SERVICE; Recorded shows only on the History tab's rail (shot 6).
- **The recording hub's clock does not run by itself**: scene 12 runs the morning schedules by hand in a cut, and its lower third says so. The block the hub's own move leaves ("After “Calibration due”") is not boxed.
- **The production record's Build is not filled in** ("Not filled in: Build" under its Details): the demo has no stock of the sensor or the board to build from, so the lot names no inventory build.
- **History shows how fast the walk went**: "PLANNING … for 2 min" on a phase that takes weeks. The lower third says the phases are walked in one sitting; scene 13 frames the rail and the signed lines, not the durations.
- **The Signatures tab's "Covers" column reads oddly** on a record that moved on ("Signed version 18, before Transfer to production and Design reviews changed and it moved to Transferred"), so the proof (scene 13) uses the History tab.
- **Wording on the page**: "A Design project that is Planning review is not edited." (scenes 4 and 5, under the Details); "Release: it needs the quality-manager role; you built it: whoever built it does not also do this" (Ken's folded "may not" list in scene 10: not opened).
- **The Track banner has a second sentence** after the one scene 13 boxes: "This view checked the events after 1407; the ones before were checked earlier (practicehub verify checks them all)."
- **There is no card kind for a list of parts and where each is walked**: scene 14 is a title card, one small line a part.
- **"View workflow" on DP-2 cuts its move labels short** ("Submit the verificati"): not used. The one on DHR-3 reads cleanly and could replace scene 13 shot 2.

## Open questions

- **Length.** The complete walk is nineteen moves on camera across three workflows; the plan runs past 6:15. If the recording runs past it, split at scene 9: part A, the design project (scenes 1 to 8, then its proof, recap and close: about 4 minutes); part B, the production record and the calibration (about 3 minutes, with its own problem card: "Who released this lot, and was the gauge in calibration?").
- **Should the lead choose the reviewer?** If the missing "Who does …" choice is fixed before recording, scene 4 changes for the better: June picks Paul in the dialog, the hub offers her only people who are not on the project and says why it is not her ("Not June Pyke: …"), and the page reads "Paul LeBlanc given, not yet taken".
- **Field actions** (md-field-action) are in the pack and in no video. The title card says "in the pack"; say if a video should walk them.
- **A failed lot has no way to Rejected.** The refusal tells Ken to "rework or reject" the lot, but Reject is quality's decision at Release review, which a failed test keeps the lot from. The script shows the rework. A panel reader may ask where the nonconformance is recorded: the pack's nonconformance record is for stock lots, and this lot names no build.
- **The recap's agent column** has nothing to count. It says "None in these workflows"; it could instead say where the pack's agent does work ("It reads complaints: see the overview").
