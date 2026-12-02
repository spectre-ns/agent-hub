# Design inputs you can trace: the matrix nobody has to build

- slug: plm
- length: about 270 s (narration at about 150 words a minute)
- pack: medical-device
- audience: design, quality and regulatory leads at small device makers who keep design inputs in a spreadsheet
- promise: a design input in Schooner says who approved it and who verified it, because its workflow wrote that down as the work was done; the trace matrix is a view of the records, never a document someone builds.
- story: STORY.md, video 3, its first half. The walk is one requirement (plm-requirement) from Draft to Verified, with its verification (plm-verification) from Planned to Passed. Its second half, the same requirement changed by a change order, is scripts/plm-change.md.
- before recording: a fresh demo install of its own, in a state folder nothing has used (an earlier hub's anchors left there make the track fail to verify). Set the passphrases of Omar Haddad and Paul LeBlanc, who sign on camera (June signs nothing). No agent acts, so nothing waits on a model. On a fresh install the keys are REQ-5 and VER-2. The browser's address bar stays out of frame; switching person is a cut. Two stage strips, changed at each hand-over: the requirement's (Draft, In review, Approved, Verified) and the verification's (Planned, Executed, Passed).

## Scene 1: The problem

- sign in as: none (a story card)
- page: a story card (problem)
- shots:
  1. Problem card. Title: "The week before the audit." Three lines build as they are named: "Who approved this requirement?" "Was it ever tested?" "What has changed since?"
  2. The foot line comes up under them on "by hand": "One spreadsheet. One trace matrix, built by hand."
- callouts:
- narration: "It's the week before the audit. Your design inputs are in a spreadsheet... a row for everything the device has to do. The auditor can point at any row and ask three things. Who approved this? Was it ever tested? What's changed since? The spreadsheet can't say. So somebody builds a trace matrix by hand. What if nobody had to?"
- backed by: the series' framing of work done by hand; no product claim. The three questions are the three things the two halves show the hub recording: the approval's signature (modules/plm/workflows/plm-requirement.toml, work `approve`) and the verification and its sign-off (modules/plm/workflows/plm-verification.toml) in this one, and the change (modules/plm/workflows/plm-change.toml) in scripts/plm-change.md. Tracing inputs to their outputs and verification: docs/medical-device.md, clause table, row "7.3.2 e) (traceability)".

## Scene 2: The same job, as records with a workflow

- sign in as: june (June Pyke, Design engineer)
- page: Practice > Requirements (/records/Requirement)
- shots:
  1. The Requirements list: the SpiroLite Mini's four design inputs, each with its key and its status (three Approved, one Draft), in the order the list gives them (latest change first).
  2. Hold on the Status column.
- callouts:
  - [Automation] "Status: where its workflow has it" on the Status column
- narration: "Here's the same job in Schooner. Each design input is a record, not a row... and a workflow carries it, from draft to verified."
- backed by: modules/plm/types/Requirement.toml (`workflow = { id = "plm-requirement", ... }`, lifecycle field `status`: draft, in-review, approved, verified, obsolete); the four demo requirements: packs/medical-device/pack.py `_requirements()`; design inputs are requirements: docs/medical-device.md, clause table, row 7.3.3.

## Scene 3: The path

- sign in as: none (a story card)
- page: a story card (map)
- shots:
  1. Map card. Title: "A design input, written to verified". Four stages build as they are named: "Write" (person: "the requirement, as a draft"), "Approve" (person: "the change board signs"), "Verify" (person: "one runs it, another signs"), "Trace" (hub: "kept as the work is done"). No stage is an agent's, and the change is not on it: it has a video of its own.
  2. The line between comes up on the last sentence: "Schooner routes each step, numbers the revision and keeps the trace."
  3. The stage strip comes up as the next scene opens: Draft, In review, Approved, Verified, Draft lit.
- callouts:
- narration: "A requirement is written, approved, then verified: one person runs the test, another signs it. And when it has to change, that's a change order... with a video of its own. There's no AI in this one. The automation is the workflow itself."
- backed by: the states and edges of plm-requirement.toml and plm-verification.toml; one runs, another signs: plm-verification.toml work `review` (`not_by = ["execute", "record.executed_by"]`); a change order: plm-change.toml, the walk of scripts/plm-change.md; no AI: no work in these workflows names a skill, and every gate is `signer = "person"` (an agent takes only work with a skill: `Engine.eligibility`, practicehub/engine.py); each `[[edge.do]]` is an automation written in the workflow (docs/workflows.md, "States and edges").

## Scene 4: Draft, then In review

- sign in as: june (June Pyke, Design engineer)
- page: Practice > Requirements > Create (/records/Requirement/new), then the new requirement's page (/REQ-5)
- shots:
  1. The stage strip lights Draft. The empty "Create a requirement" form.
  2. Typed at speed: Title "Runs a day of visits on one charge"; Requirement "The device shall complete at least 30 tests on one battery charge."; Kind: Product; Derived from: Carried on a home visit; Why "On home visits there is nowhere to recharge between patients."; Acceptance criteria "Five prototypes each complete 30 tests from a full charge."; Verified by: Test; Product: SL-200 SpiroLite Mini; Of: DP-1; Satisfies it: SL-200 SpiroLite Mini and SPEC-301; Owner: June Pyke.
  3. Click Create. The page reads "REQ-5 DRAFT at Write the requirement and send it for review".
  4. Click "Send for review…". The dialog: "Runs a day of visits on one charge: from DRAFT to IN REVIEW." Under "Who does “Approve the requirement” (Approve a requirement)" she picks Omar Haddad (Ruth Comeau is the other name); the line under it reads "It goes to this person, not to everyone who holds Change board." Click "Send for review".
  5. The page reads "REQ-5 IN REVIEW at Approve the requirement, Omar Haddad given, not yet taken, Due in 4d". The stage strip lights In review.
- callouts:
  - [Rule] "It says how it will be verified" on "Acceptance criteria" and "Verified by" in the form
  - [Rule] "Work goes to a named person" on the "Who does “Approve the requirement”" picker
  - [Automation] "In Omar's work, with a due date" on "Approve the requirement, Omar Haddad … Due in 4d"
- narration: "June's designing the SpiroLite [SPY-roh-lite] Mini, a spirometer for home visits. It has to last a day on one charge... so she writes that down: thirty tests, and how it'll be checked. When it's ready she sends it for review, and picks who on the change board gets it. Now it's in Omar's work... with a due date."
- backed by: June leads the Mini's design and writes its requirements: packs/medical-device/pack.py `demo()`, `_requirements()`; Requirement.toml fields `acceptance` ("what a verification of it must show for it to pass") and `method` ("Verified by"), lifecycle `initial = "draft"`; plm-requirement.toml `[start]` to = "draft" and the draft's work `write` (it waits until the requirement is sent); the type's transition "Send for review" (`requires = ["statement"]`); the picker: docs/workflows.md "Work goes to a person, chosen where it is set going" and practicehub/web/server.py `_assign_fields`; work `approve` (`role = "change-board"`, `due = "5d"`); Omar and Ruth hold change-board: packs/medical-device/pack.toml `[[members]]`.

## Scene 5: Approved: signed, numbered and locked

- sign in as: omar (Omar Haddad, Regulatory and quality manager): the switch from June is a cut
- page: Your work (/), then the requirement (/REQ-5) > "Approve…", then its Signatures tab
- shots:
  1. Omar's Your work, Ready for you: the row "REQ-5, Approve a requirement, Due in 4d … Change board, Omar Haddad given, not yet taken".
  2. Open it. Under Decide: "Approve…" and "Return to its author…". Click "Approve…".
  3. The dialog. What follows: "Number the approved revision", "Move to Approved". "Deciding is your electronic signature: “I approve this requirement”, over exactly what this step shows you." He types "Clear, and it can be tested.", then his passphrase, and clicks "Approve: sign and decide".
  4. The page reads "REQ-5 APPROVED". "After “Approve”, Omar Haddad, 1 automation ran": "Number the approved revision: ✓ done". Details: "Revision 1". No Edit button; the box under the text reads "A Requirement that is Approved is not edited. It changes once a workflow reopens it: Held for revision by a change order." The stage strip lights Approved.
  5. Click the Signatures tab: Omar Haddad, “I approve this requirement”, Covers "This version", his comment. (The requirement's own page is next in frame in scene 9, on this tab: see UI gaps 1.)
- callouts:
  - [Automation] "Already waiting in Omar's work" on the REQ-5 row
  - [Person decides] "Omar's signature, and what it means" on the dialog's signature line
  - [Automation] "Schooner numbered it revision 1" on "Number the approved revision: ✓ done"
  - [Rule] "Approved: locked" on the "is not edited" box
- narration: "It's waiting for Omar when he opens his work. He's on the change board, and he didn't write it, so the approval's his. He signs with his passphrase... and the signature says what it means. The moment he does, Schooner numbers it revision one, and locks it. Nobody edits an approved requirement. Not even June."
- backed by: plm-requirement.toml work `approve` (a gate: `role = "change-board"`, `signer = "person"`, `not_by = ["record.editors"]`, `meaning = "I approve this requirement"`); edge `approve`, its automation `approved` "Number the approved revision" (`increment` revision); Requirement.toml `locked = ["in-review", "approved", "verified", "obsolete"]` and the `locked` check in `Hub.update_record` (practicehub/hub.py); the box's words: `schema.reopened_words` (practicehub/schema.py); the signature asks for the passphrase again and is a person's: practicehub/web/server.py `_sign_prompt`, `_confirm_signer`; docs/workflows.md "gate" ("The decision is an electronic signature").

## Scene 6: Planned: the test names itself on the requirement

- sign in as: june (June Pyke, Verification engineer): the switch from Omar is a cut
- page: Practice > Verifications > Create (/records/Verification/new), then the new verification's page (/VER-2), then Views > Requirements (/views/plm-requirements)
- shots:
  1. The stage strip changes to the verification's (Planned, Executed, Passed) and lights Planned. The "Create a verification" form, filled in a cut: Title "Count tests on one charge, five prototypes"; Requirement verified: "Runs a day of visits on one charge" ticked; Method: Test; Steps (three lines: charge each unit fully, run tests until it shuts down, record the count); Acceptance criteria "Each of the five completes 30 tests or more."; To be run by: June Pyke. Click Create.
  2. The page reads "VER-2 PLANNED at Run the verification and record the result, June Pyke given, not yet taken, Due in 13d". "After “Planned”, June Pyke, 1 automation ran": "Name it on each requirement it verifies, as planned: ✓ done".
  3. Cut to Views > Requirements, scrolled to "Trace": the row "Runs a day of visits on one charge" now reads Verification "VER-2 Count tests on one charge, five prototypes", Result "Planned", Status "Approved".
- callouts:
  - [Automation] "In June's work, with its due date" on "Run the verification and record the result, June Pyke … Due in 13d"
  - [Automation] "Schooner wrote it onto the requirement" on "Name it on each requirement it verifies, as planned: ✓ done"
  - [Automation] "The trace is already filling in" on the row's Verification and Result cells
- narration: "Approved isn't verified. So June plans the test: five prototypes, each run from a full charge until it stops. Schooner does two things by itself. It puts the test in her work, with a due date. And it writes the test onto the requirement... planned. That's the trace, starting to fill in."
- backed by: modules/plm/types/Verification.toml (`requirements`, `acceptance` and `executor` "To be run by" are required); plm-verification.toml `[start]` to = "planned" and its automation `trace-planned` "Name it on each requirement it verifies, as planned" (sets the requirement's `verification` and `verification_result = "planned"`); work `execute` (`assign_to = "{{record.executor}}"`, `due = "14d"`); Requirement.toml fields `verification` and `verification_result` (`by = "workflow"`); modules/plm/views/plm-requirements.toml widget "Trace" (columns title, parent, product, satisfied_by, method, verification, Result, status).

## Scene 7: Executed: one person runs it

- sign in as: june (June Pyke, Verification engineer)
- page: the verification (/VER-2) > "Record the result…"
- shots:
  1. Click "Record the result…". The dialog: "Count tests on one charge, five prototypes: from PLANNED to EXECUTED."
  2. Result: she clicks Pass. In "What was found" she types "Five prototypes ran 44, 46, 45, 47 and 44 tests on one charge."
  3. The dialog scrolls to "Who does “Review the verification” (Verify requirements)": Paul LeBlanc is the only name offered. Under it: "Not June Pyke: whoever did 'Run the verification and record the result' does not also do this." She picks him and clicks "Record the result".
  4. The page reads "VER-2 EXECUTED at Review the verification, Paul LeBlanc given, not yet taken, Due in 4d". "After “Record the result”": "Mark it on each requirement it verifies as run, waiting for review: ✓ done". Details: Result "Pass", "Run by June Pyke", "Run on" today's date. The stage strip lights Executed.
- callouts:
  - [Person decides] "June records what she found" on Result and "What was found"
  - [Rule] "Whoever ran it can't review it" on the "Not June Pyke" line
  - [Automation] "Stamped: who ran it, and when" on "Run by" and "Run on"
  - [Automation] "Sent on to Paul" on "Review the verification, Paul LeBlanc"
- narration: "She runs it, and records what she found: every unit passed thirty, with room to spare. Then she picks who reviews it... and the only name Schooner offers is Paul's. June ran the test, so she can't sign it off. Schooner stamps who ran it, and when, and sends it on."
- backed by: plm-verification.toml work `execute` (fields Result, "What was found", Deviation) and edge `execute` "Record the result" with its automation `trace-executed`; work `review` (`not_by = ["execute", "record.executed_by"]`, `role = "verification-engineer"`, `due = "5d"`); Verification.toml transition "Record the result" (`stamp = ["executed_by", "executed_on"]`, labelled "Run by" and "Run on"; a stamp is written by its move alone: `Hub.stamped`, practicehub/hub.py); June and Paul are the two verification engineers: packs/medical-device/pack.toml `[[members]]`.

## Scene 8: Passed: another signs it, and the requirement is verified

- sign in as: paul (Paul LeBlanc, Verification engineer): the switch from June is a cut
- page: Your work (/), then the verification (/VER-2) > "Passed…", then Views > Requirements (/views/plm-requirements)
- shots:
  1. Paul's Your work, Ready for you: the row "VER-2, Verify requirements, Due in 4d … Paul LeBlanc given, not yet taken".
  2. Open it. Details: Result "Pass", "What was found", "Run by June Pyke". Under Decide: "Passed…", "Failed…", "Run it again…". Click "Passed…".
  3. The dialog. What follows, first line: "Mark each approved requirement it verifies as verified". "Deciding is your electronic signature: “I confirm this verification passed”". He types "Counts match the bench log; all five over 30.", then his passphrase, and clicks "Passed: sign and decide".
  4. The page reads "VER-2 PASSED". "After “Passed”, Paul LeBlanc, 3 automations ran": "Mark each approved requirement it verifies as verified: ✓ done", "Write the reviewer's note on the verification: ✓ done", "Mark it on each requirement it verifies as passed: ✓ done". The stage strip lights Passed.
  5. Cut to Views > Requirements, "Requirements by status": the card "Runs a day of visits on one charge, Product · Revision 1" is under Verified. The stage strip changes back to the requirement's, all four ticked, Verified lit.
- callouts:
  - [Automation] "Waiting in Paul's work" on the VER-2 row
  - [Person decides] "Paul signs that it passed" on the dialog's signature line
  - [Automation] "Schooner marked the requirement verified" on "Mark each approved requirement it verifies as verified: ✓ done"
- narration: "Paul finds it in his work. He checks her numbers against the acceptance criteria, and signs that it passed. That one signature runs three automations. The one that matters: Schooner marks the requirement verified. Written, approved, verified... and nobody went back to update a spreadsheet."
- backed by: plm-verification.toml work `review` (a gate: `signer = "person"`, `meaning = "I confirm this verification passed"`) and edge `pass` with its three automations (`verify`: each approved requirement to verified; `passed`: the reviewer's note; `trace-passed`); Requirement.toml transition "Verified" (`by = "workflow"`, checked: `count(linked.Verification.requirement.*, 'I confirm this verification passed' in it.signed) > 0`); plm-requirements.toml widget "Requirements by status" (a board grouped by status, columns title, kind, revision).

## Scene 9: The matrix nobody built

- sign in as: june (June Pyke, Design engineer): the switch from Paul is a cut
- page: Views > Requirements (/views/plm-requirements), then the requirement's Signatures tab (/REQ-5, Signatures), then the view, then the verification's Signatures tab (/VER-2, Signatures), then the view again
- shots:
  1. The Requirements view, "Requirements by status": the card "Runs a day of visits on one charge, Product · Revision 1" under Verified. The stage strip is still the requirement's, every chip ticked.
  2. Scroll to "Trace", far enough that its first rows are clear of the "Talk to an agent" button (UI gaps 4). The requirement's row: Parent "REQ-1 Carried on a home visit"; Product "PART-5 SL-200 SpiroLite Mini"; Satisfied by "PART-5 SL-200 SpiroLite Mini, DOC-7 SPEC-301 …"; Method "Test"; Verification "VER-2 Count tests on one charge, five prototypes"; Result "Passed"; Status "Verified".
  3. A cut to the requirement's Signatures tab: Omar Haddad, “I approve this requirement”, decided "Approve", his comment "Clear, and it can be tested." (Its Covers reads "Signed version 2, before VER-2 was linked": UI gaps 1.)
  4. A cut back to the view, at "Verifications": "Count tests on one charge, five prototypes", Executed by June Pyke, Result "Pass", Passed.
  5. A cut to the verification's Signatures tab: Paul LeBlanc, "I confirm this verification passed". (The view's "Verification sign-offs" shows the same row, but at the page's foot, where any label sits under the burned captions.)
  6. A cut back to the view's Trace. The stage strip comes down. Lower third from "The pack's written to": "You validate it for your own use."
- callouts:
  - [Automation] "The trace: a view nobody built" on the Trace table
  - [Person decides] "Approved, and signed by Omar" on Omar's row of the Signatures tab
  - [Automation] "Run by June" on the verification's row in "Verifications"
  - [Person decides] "Signed off by Paul, who didn't run it" on Paul's row of the verification's Signatures tab
- narration: "Back to the auditor's questions. Here's the trace: each requirement, where it comes from, what satisfies it, which test verified it, and how that ended. Who approved it? It's signed. Was it tested? Passed... and signed by someone who didn't run it. Nobody built this. It's what the work left behind. The pack's written to ISO 13485 [I-S-O thirteen four eighty-five] and 21 CFR 820 [twenty-one C-F-R eight-twenty]."
- backed by: modules/plm/views/plm-requirements.toml (widgets "Requirements by status", "Trace", "Verifications", "Verification sign-offs"); a view's numbers and rows are worked out from the records the reader may read (`Pipeline`, practicehub/views_query.py), and its sign-offs are people's signatures (`signature_rows`, practicehub/views.py); the record's Signatures tab lists each signature with its meaning, the decision it signed and the version it covers (`_signatures_panel`, practicehub/web/records_pages.py); approved and signed: plm-requirement.toml work `approve` (`meaning = "I approve this requirement"`); signed by someone who didn't run it: the verification's Signatures tab (`_signatures_panel`) and the view's "Verification sign-offs"; plm-verification.toml work `review` (`not_by = ["execute", "record.executed_by"]`) and Verification.toml's stamp `executed_by`; docs/medical-device.md, clause table, row "7.3.2 e) (traceability)": "the plm Requirements view's Trace shows each"; written to ISO 13485 and 21 CFR 820: docs/medical-device.md, its opening paragraphs, which also say it is not regulatory advice and that a company validates the hub for its own use.

## Scene 10: Who did what

- sign in as: none (a story card)
- page: a story card (recap)
- shots:
  1. Recap card. Title: "One design input, written to verified". Three columns build in turn. People: "1 engineer, 2 reviewers", "2 signatures". Agents: "None in this one". The hub: "Routed 3 steps, each with a due date", "Numbered the approved revision", "Wrote the test onto the requirement", "Kept the trace".
  2. The line under them: "The matrix was never built. It was just there."
- callouts:
- narration: "So, who did what? June did the engineering. Omar approved it. Paul signed off the test. Schooner did the rest: it sent every step to the right person, numbered the revision, wrote the test onto the requirement... and kept the trace. The matrix was never built. It was just there."
- backed by: counted from the walk as recorded (walk.md, "The recap card's counts", this half's part). 1 engineer, 2 reviewers: June wrote the requirement, planned and ran the test, and signed nothing; Omar and Paul each decided and signed. 2 signatures: Omar's (REQ-5 approved) and Paul's (VER-2 passed). 3 steps routed, each with a due badge on its page: approve REQ-5 (scene 4), run VER-2 (scene 6), review VER-2 (scene 7). The approved revision numbered: REQ-5 revision 1 ("Number the approved revision", scene 5). The test written onto the requirement: plm-verification.toml automations `trace-planned`, `trace-executed` and `trace-passed` (scenes 6 to 8). No agent: no step of these workflows is an agent's (scene 3).

## Scene 11: Close

- sign in as: none (end card)
- page: a story card (close)
- shots:
  1. End card: "Schooner" / "Agents prepare. People decide. Schooner does the rest." Under it: [CTA line: owner supplies; blank until then]
- callouts:
- narration: "Schooner. Agents prepare. People decide... Schooner does the rest."
- backed by: the series' close; no new claim.

## UI gaps

1. From the moment a verification is planned for it, a requirement's page reads "Signatures: 0 on this version, 1 on earlier ones" in its side column (the hub's own note of the verification makes a new version), and its Signatures tab reads "Signed version 2, before VER-2 was linked …". The side column stays in frame however the page is scrolled. Right after the approval they read "1 on this version" and "This version" (scene 5, shot 5). Scene 9 shows the Signatures tab for "Who approved it? It's signed.": Omar's row is boxed, and the side column is in frame beside it.
2. A due date reads a day short the moment its work is routed ("Due in 4d" for five days, "Due in 13d" for fourteen). The narration says "a due date", never a number of days.
3. The "Record the result" dialog is taller than the frame: the "Who does “Review the verification”" picker is reached by scrolling the dialog (scene 7, shot 3), and the "Not June Pyke" line then sits at the dialog's foot, in the burned captions' band; its label is placed to the right of the dialog.
4. Every page carries the "Talk to an agent" button at its bottom right, in a video that says there is no AI in this walk; on the Requirements view it covers the end of the Trace's third row when the Trace is at the bottom of the frame. Scene 9 scrolls the Trace up, so the rows it talks about are clear of it.

## Open questions

1. **"Who approved it?" is not on the Requirements view.** The view's sign-offs are the verifications' only, so scene 9 answers the approval from the requirement's own Signatures tab, in a cut, and comes back to the view. A view widget of the requirements' approvals (a `signatures` table on Requirement, like "Verification sign-offs") would let the proof stay on the view; the tab's Covers line also reads "Signed version 2, before VER-2 was linked" (UI gaps 1).
2. **The recap card's middle column** has no agent to describe. Decided: the card keeps three columns, and the agent's reads "None in this one".
3. **The demo's own change order, ECO-1,** stays in Review in Omar's list through the walk and is never opened (its Why names a real spirometry standard's authors).
