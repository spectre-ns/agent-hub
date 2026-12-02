# When an approved requirement has to change

- slug: plm-change
- length: about 290 s (narration at about 150 words a minute)
- pack: medical-device
- audience: design, quality and regulatory leads at small device makers who keep design inputs in a spreadsheet
- promise: an approved requirement in Nova is changed only by a change order, and that one record carries everything that has to change with it: Nova holds the requirement, reopens its document, moves the change on the moment the document is approved and numbers each revision, while people decide and sign, so nothing ends up out of step.
- story: STORY.md, video 3, its second half (its first is scripts/plm.md). The walk is a change order to an approved, verified requirement (plm-change) from Raised to Implemented, with the changed document's own revision through document control (dms-review) from Draft to Approved; then the requirement verified again at its new revision (plm-verification).
- before recording: a fresh demo install of its own, in a state folder nothing has used (an earlier hub's anchors left there make the track fail to verify). The pack as merged (medical-device 4, plm 10) gives Paul LeBlanc Product owner and says "wireless link" in the demo's text (Open questions 1 and 2). Set the passphrases of Omar Haddad, Paul LeBlanc and Ruth Comeau, who sign on camera (June signs nothing). Off camera, before scene 2, the first half's moves are made as its walk made them (scripts/plm.md, scenes 4 to 8), so the requirement is approved, tested and signed off: June writes REQ-5 and sends it to Omar; Omar approves it and signs; June plans VER-2, records Pass and picks Paul; Paul signs that it passed. No agent acts, so nothing waits on a model. On a fresh install the keys are REQ-5, VER-2, ECO-2 and VER-3, and DI-301 is DOC-6. The browser's address bar stays out of frame; switching person is a cut. Four stage strips, changed at each hand-over: the requirement's (Draft, In review, Approved, Verified), the change order's (Draft, Review, Approved, To release, Implemented), the document's (Draft, In review, Approved) and the verification's (Planned, Executed, Passed).

## Scene 1: The problem

- sign in as: none (a story card)
- page: a story card (problem)
- shots:
  1. Problem card. Title: "The requirement has to change." Three lines build as they are named: "Someone types over the number." "The document still says thirty." "The test proved thirty."
  2. The foot line comes up under them: "Who changed it, and why?"
- callouts:
- narration: "A requirement's approved, tested, signed off. Then the pilot clinics come back: a day of home visits isn't thirty tests... it's forty. In a spreadsheet, someone just types over the number. And now nothing matches: the document says thirty, the test proved thirty, and nobody can say who changed it, or why. So how do you change something that's locked... without losing track?"
- backed by: the series' framing of work done by hand; no product claim. Approved, tested and signed off is where the first half leaves the requirement (scripts/plm.md, scenes 4 to 8, made off camera before scene 2). The clinics' forty tests are this walk's own story (the change order's Why, typed in scene 4). The three lines are the three things the walk keeps in step: the requirement (plm-change.toml `hold` and `release-parts`), its document (`revise-documents`, and dms-review.toml) and its test (plm-verification.toml, run again in scene 9). Changing an approved design input under control: docs/medical-device.md, clause table, row 7.3.9.

## Scene 2: Locked

- sign in as: june (June Pyke, Design engineer)
- page: the requirement (/REQ-5)
- shots:
  1. The requirement's page: "REQ-5 VERIFIED", "Runs a day of visits on one charge", Revision 1. The stage strip comes up, the requirement's, every chip ticked, Verified lit.
  2. No Edit button; the box under the text reads "A Requirement that is Verified is not edited. It changes once a workflow reopens it: Held for revision by a change order."
- callouts:
  - [Rule] "Locked: nobody edits it" on the "is not edited" box
- narration: "In Nova, an approved requirement is locked. Nobody edits it."
- backed by: Requirement.toml `locked = ["in-review", "approved", "verified", "obsolete"]` and the `locked` check in `Hub.update_record` (practicehub/hub.py); the box's words: `schema.reopened_words` (practicehub/schema.py); only a change order reopens it: the transition "Held for revision by a change order" (`from = ["approved", "verified"]`, `by = "workflow"`), made by plm-change.toml's `hold`; the requirement as it stands, approved and verified: the first half's moves, made before the scene (scripts/plm.md, scenes 4 to 8).

## Scene 3: The path

- sign in as: none (a story card)
- page: a story card (map)
- shots:
  1. Map card. Title: "Changing an approved requirement". Six stages build as they are named: "Raise" (person: "a change order: why, and what changes"), "Approve" (person: "the change board signs"), "Hold" (hub: "holds the requirement, reopens its document"), "Revise" (person: "the requirement and its document"), "Release" (person: "someone who did neither signs"), "Verify" (person: "tested again, at the new revision"). No stage is an agent's.
  2. The line between comes up on the last sentence: "Nova routes each step, moves the change on and numbers each revision."
- callouts:
- narration: "To change it, you raise a change order... and the workflow carries everything that has to change with it. The board approves. Nova holds the requirement and reopens its document. And someone who did neither releases the new revision. There's no AI in this one. The automation is the workflow itself."
- backed by: the states and edges of plm-change.toml, modules/dms/workflows/dms-review.toml and plm-verification.toml; it carries everything that has to change: ChangeOrder.toml `requirements` and `documents`; holds and reopens: plm-change.toml edge `approve` (`hold`, `revise-documents`); moves on: the wait `documents-approved` and edge `documents-done`; someone who did neither releases: work `release` (`not_by = ["review", "record.parts.editors", "record.requirements.editors"]`); no AI: no work in these workflows names a skill, and every gate is `signer = "person"` (an agent takes only work with a skill: `Engine.eligibility`, practicehub/engine.py); each `[[edge.do]]` is an automation written in the workflow (docs/workflows.md, "States and edges").

## Scene 4: Raised, then Review

- sign in as: june (June Pyke, Design engineer)
- page: Practice > Change orders > Create (/records/ChangeOrder/new), then the new change order's page (/ECO-2)
- shots:
  1. The stage strip changes to the change order's (Draft, Review, Approved, To release, Implemented) and lights Draft. The "Create a change order" form, typed at speed: Title "Raise the Mini's battery life to 40 tests"; Why "Home-visit teams at two pilot clinics run up to 40 tests a day. The approved requirement asks for 30."; Raised: today; Owner: June Pyke; Requirement changed: "Runs a day of visits on one charge" ticked; Document changed: "DI-301 SpiroLite Mini SL-200: design inputs" ticked; Impact "The requirement and DI-301. Every prototype ran 44 or more, so no part changes."
  2. Click Create. The page reads "ECO-2 DRAFT at Write the change and send it for review".
  3. Click "Send for review…". Under "Who does “Review the change” (Make a change)" she picks Ruth Comeau. Click "Send for review".
  4. The page reads "ECO-2 REVIEW at Review the change, Ruth Comeau given, not yet taken, Due in 5d". The stage strip lights Review.
- callouts:
  - [Rule] "It names what it changes" on "Requirement changed" and "Document changed" in the form
  - [Automation] "In Ruth's work, with a due date" on "Review the change, Ruth Comeau … Due in 5d"
- narration: "June raises one. She says why, names the requirement it changes... and the document that has to change with it. Then she sends it to the change board. This time she picks Ruth, the company's president. It's waiting in Ruth's work, with its due date. Let it sit, and Nova tells the rest of the board."
- backed by: modules/plm/types/ChangeOrder.toml (`reason` "Why" is required; `requirements` "Requirement changed"; `documents` "Document changed"; `impact`); plm-change.toml `[start]` to = "draft", label "Raised", and the draft's work `submit` (it waits until the change is sent); the type's transition "Send for review"; work `review` (`role = "change-board"`, `due = "5d"`, `escalate_to = "change-board"`); overdue work is escalated to that role, never only to whoever is late: `Engine._tick` (practicehub/engine.py), docs/workflows.md "Timing: due dates, deadlines and schedules"; Ruth is President and on the change board: packs/medical-device/pack.toml `[[members]]`.

## Scene 5: Approved: what one signature sets off

- sign in as: ruth (Ruth Comeau, President): the switch from June is a cut
- page: Your work (/), then the change order (/ECO-2) > "Approve…"
- shots:
  1. Ruth's Your work, Ready for you: the row "ECO-2, Make a change, Due in 5d … Change board, Ruth Comeau given, not yet taken".
  2. Open it and click "Approve…". The dialog: "Deciding is your electronic signature: “I approve this change order”". She types "It matches what the pilot clinics do, and no part changes.", then her passphrase, and clicks "Approve: sign and decide". Its "What follows" reads "Hold each part and requirement for its next revision", "Record the approval", "Open each approved document for revision", "Note that the documents are open", "Move to Approved", "Wait until every changed document is approved" (UI gaps 1, fixed). Nothing points at it.
  3. The page reads "ECO-2 APPROVED at Wait until every changed document is approved". "After “Approve”, Ruth Comeau, 4 automations ran": "Hold each part and requirement for its next revision: ✓ done", "Record the approval: ✓ done", "Open each approved document for revision: ✓ done", "Note that the documents are open: ✓ done". Hold on the first and the third as they are named. The stage strip lights Approved.
  4. The line above them: "DI-301 SpiroLite Mini SL-200: design inputs, Draft, Write the revision and send it for review …, due …".
  5. Scroll to "Linked here": Requirements 1: "Runs a day of visits on one charge", Draft.
- callouts:
  - [Person decides] "Ruth approves, and signs" on the dialog's signature line
  - [Automation] "Nova held the requirement" on "Hold each part and requirement for its next revision: ✓ done"
  - [Automation] "And opened its document for revision" on "Open each approved document for revision: ✓ done"
  - [Automation] "Now it waits for that document" on "Wait until every changed document is approved" and the DI-301 line
- narration: "Ruth reads why, and signs. Now watch what that one signature sets off. Nova takes the requirement back to draft, and holds it for this change alone. It opens the design input document for its next revision. Then it waits... for that document to come back approved. Four automations. Nobody forwarded a thing."
- backed by: plm-change.toml work `review` (a gate: `signer = "person"`, `not_by = ["record.editors"]`, `meaning = "I approve this change order"`); edge `approve` and its automations `hold` (`action = "plm.hold"`), `approve` "Record the approval", `revise-documents` "Open each approved document for revision" (`for_each = "{{record.documents}}"`, each approved one set to draft) and `mark-opened`; modules/plm/pack.py `act_hold` (each requirement to draft with `held_by` this change; refused when another change holds it: "one change at a time"); the state `approved` and its work `documents-approved` "Wait until every changed document is approved" (a wait over each document); the document's revision is numbered by its own workflow: dms-review.toml edge `revised`, automation `next-revision` "Number the new revision".

## Scene 6: The requirement and its document are revised

- sign in as: june (June Pyke, Design engineer and document author): the switch from Ruth is a cut
- page: the requirement's edit form (/REQ-5 > Edit), then Your work (/), then DI-301 (/DOC-6)
- shots:
  1. A cut to the requirement's edit form (it is a draft again, so it has one). She changes 30 to 40 in "Requirement", then, further down the form, in "Acceptance criteria", and clicks Save. Cut before its page comes back (see UI gaps 2).
  2. The stage strip changes to the document's (Draft, In review, Approved) and lights Draft. June's Your work, Ready for you: the row "DOC-6 | Write the revision and send it for review, Due in 14d | Control a document: DI-301 SpiroLite Mini SL-200: design inputs | Document author | June Pyke given, not yet taken".
  3. A cut over her edit: DI-301's page reads "DOC-6 DRAFT Control a document, 2nd time at Write the revision and send it for review, June Pyke given, not yet taken, Due in 14d". "After “Revise”, automation, Moved on by itself, 1 automation ran": "“In force until revised or made obsolete” was over when it moved to Draft by the work on Raise the Mini's battery life to 40 tests." and "Number the new revision: ✓ done". Details: "Revision 2", "What changed: Battery life added: at least 40 tests on one charge (ECO-2)." In the text, the new line: "At least 40 tests on one charge."
  4. Click "Send for review…". The required pick "Who does “Approve the document for use” (Control a document)" is set to Omar Haddad, the only name: "It goes to this person, not to everyone who holds Document controller." Click "Send for review".
  5. The page reads "DOC-6 IN REVIEW … at Approve the document for use, Omar Haddad given, not yet taken, Due in 3d". The stage strip lights In review.
- callouts:
  - [Person decides] "June changes thirty to forty" on the "Requirement" field of the edit form
  - [Automation] "Already in her work, already revision 2" on the DOC-6 row, then on "Number the new revision: ✓ done"
  - [Automation] "Sent to document control" on "Approve the document for use, Omar Haddad … Due in 3d"
- narration: "Now June does the engineering. In the requirement, thirty becomes forty. The document's revision is already in her work, already numbered revision two. She adds the line, says what changed... and sends it to document control. That's Omar: he approves documents, and he didn't write this one."
- backed by: a held requirement is a draft, and a draft is not in Requirement.toml's `locked`; it is not sent for review on its own (the transition's check "a change order holds it: it is approved again when that change is released"); dms-review.toml state `draft`, work `revise` "Write the revision and send it for review" (`role = "document-author"`, `due = "14d"`) and edge `revised` with `next-revision` "Number the new revision"; work `approve` "Approve the document for use" (`role = "document-controller"`, `not_by = ["record.editors"]`, `due = "3d"`); June holds document-author and Omar is the document controller: packs/medical-device/pack.toml `[[members]]`; the field "What changed" is the Document type's `change_summary` (modules/dms/types/Document.toml).

## Scene 7: The document is approved, and the change moves on by itself

- sign in as: omar (Omar Haddad, Document controller): the switch from June is a cut
- page: Your work (/), then DI-301 (/DOC-6) > "Approve…", then the change order (/ECO-2)
- shots:
  1. Omar's Your work, Ready for you: the row "DOC-6, Control a document, Due in 3d … Document controller, Omar Haddad given, not yet taken".
  2. Open it. The box "What changed since the version in use": Revision "− 1, + 2"; Body "+ - At least 40 tests on one charge."; What changed "+ Battery life added: at least 40 tests on one charge (ECO-2)." Hold on the Body line.
  3. Click "Approve…". "Deciding is your electronic signature: “I approve this document for use”". He types "Matches the change order.", then his passphrase, and clicks "Approve: sign and decide".
  4. The page reads "DOC-6 APPROVED … at In force until revised or made obsolete". "After “Approve”, Omar Haddad, 2 automations ran": "Publish the approved document: ✓ done", "Ask whoever must read it: ✓ done". Details: "Effective from" today, "Review by" a year from today. The stage strip lights Approved.
  5. Cut to the change order: "ECO-2 TO RELEASE at Release the new revisions, Waiting for Product owner, Due in 7d". The stage strip changes back to the change order's, To release lit.
- callouts:
  - [Automation] "Nova shows what changed" on the "What changed since the version in use" box
  - [Person decides] "Omar approves the revision" on the dialog's signature line
  - [Automation] "In force today, review in a year" on "Publish the approved document: ✓ done", "Effective from" and "Review by"
  - [Automation] "The change moved on by itself" on ECO-2's "TO RELEASE at Release the new revisions"
- narration: "Omar sees exactly what changed since the version in force: one line. He signs it. Nova publishes it: in force today, due for review in a year. And the change order? It was waiting for exactly this. The moment the document's approved, it moves on by itself... to release."
- backed by: the box is the record page's comparison with the version in use: `Hub.in_use_version` (practicehub/hub.py); dms-review.toml work `approve` (`signer = "person"`, `meaning = "I approve this document for use"`) and edge `approve`, automation `publish` "Publish the approved document" (`effective = "{{run.today}}"`, `review_by = "{{run.today + 1y}}"`); DI-301 names nobody who must read it, so the narration does not say anyone was asked; plm-change.toml wait `documents-approved` (`until = "each_record.status == 'approved' or each_record.status == 'obsolete'"`) and edge `documents-done` "Documents approved" to `releasing`; a wait is checked whenever a record changes (docs/workflows.md "wait"; `Engine.on_record` calls `recheck_waits`, practicehub/engine.py); seen on the scratch hub: the change order read To release on the first page read after the approval, with no tick between (walk.md, step 12).

## Scene 8: Implemented: released by someone who did neither

- sign in as: june, then paul (Paul LeBlanc, Product owner): the switch is a cut
- page: the change order (/ECO-2) as June; then, as Paul, Your work (/), the change order > "Release…", then Views > Requirements (/views/plm-requirements)
- shots:
  1. As June, on ECO-2: open "What you may not do here, and why". It reads "Release: you wrote or changed Runs a day of visits on one charge: whoever wrote or changed Runs a day of visits on one charge (in its requirements) does not also do this".
  2. As Paul: Your work, Ready for you: the row "ECO-2 | Release the new revisions, Due in 7d | Make a change: Raise the Mini's battery life to 40 tests | Product owner | Waiting for Product owner | To do". Open it and click "Release…" (the other choice is "Return to its author…").
  3. The dialog. What follows: "Put the parts back in use, and the requirements back to approved, at their next revision", "Move to Implemented". "Deciding is your electronic signature: “I release the new revisions this change order makes”". He types "The requirement and DI-301 agree at the new revision.", then his passphrase, and clicks "Release: sign and decide".
  4. The page reads "ECO-2 IMPLEMENTED". "After “Release”, Paul LeBlanc, 1 automation ran": "Put the parts back in use, and the requirements back to approved, at their next revision: ✓ done". The stage strip lights Implemented, every chip ticked.
  5. Cut to Views > Requirements, "Requirements by status": the card "Runs a day of visits on one charge, Product · Revision 2" is under Approved, and Verified is empty.
- callouts:
  - [Rule] "Not released by whoever revised it" on June's "Release: you wrote or changed …" line
  - [Person decides] "Paul checks the new revision, and signs" on the dialog's signature line
  - [Automation] "Back to approved, at revision 2" on the "✓ done" line, then on the card under Approved
- narration: "Release is a second check, so Nova sends it to someone who did neither job. Not June, who rewrote the requirement... and not Ruth, who approved the change. That's Paul. He checks the new revision, and signs. Nova puts the requirement back: approved, at revision two. Approved... not verified. What was tested was revision one."
- backed by: plm-change.toml work `release` (a gate: `role = "product-owner"`, `signer = "person"`, `not_by = ["review", "record.parts.editors", "record.requirements.editors"]`, `meaning = "I release the new revisions this change order makes"`, `due = "7d"`); who a `not_by` keeps off, and June's line: `Hub.not_by_refusal` and `Hub.revision_authors` (practicehub/hub.py), `Engine.eligibility`; edge `release`, automation `release-parts` (`action = "plm.release"`); modules/plm/pack.py `act_release` (each requirement it holds: status approved, revision up by one, `held_by` cleared); the work's instructions: releasing "approves each requirement at its new revision (to be verified again)"; Paul holds product-owner: packs/medical-device/pack.toml `[[members]]` (Open questions 1); the release clears the verification of the earlier revision: `act_release`, so the requirement's Trace row has empty Verification and Result cells.

## Scene 9: Verified again, at revision 2

- sign in as: june, then paul: each switch is a cut
- page: a new verification (/VER-3), as June and then as Paul; then Practice > Requirements (/records/Requirement)
- shots:
  1. The stage strip changes to the verification's and lights Planned. A cut: June has planned "Count tests on one charge, at revision 2" (Acceptance criteria "Each of the five completes 40 tests or more."): "VER-3 PLANNED at Run the verification and record the result, June Pyke".
  2. A cut: she has recorded Pass ("Five prototypes ran 45, 46, 44, 47 and 45 tests on one charge.") and picked Paul: "VER-3 EXECUTED at Review the verification, Paul LeBlanc". The strip lights Executed.
  3. A cut, as Paul: he has signed "Passed": "VER-3 PASSED"; "After “Passed”": "Mark each approved requirement it verifies as verified: ✓ done". The strip lights Passed.
  4. Cut to the Requirements list: "REQ-5 Runs a day of visits on one charge, VERIFIED". The stage strip changes back to the requirement's, Verified lit.
- callouts:
  - [Automation] "Verified again, at revision 2" on "Mark each approved requirement it verifies as verified: ✓ done"
- narration: "June runs the count again, against forty this time. Paul signs it. And the requirement's verified again... at revision two."
- backed by: a second run of plm-verification.toml, the moves of scripts/plm.md, scenes 6 to 8, made in cuts (walk.md, steps 14 and 15: the same forms, dialogs and signature); the release left the requirement approved, so edge `pass`'s automation `verify` (`where = "each_record.status == 'approved'"`) marks it verified again.

## Scene 10: What changed, and who decided

- sign in as: june (June Pyke, Design engineer): the switch from Paul is a cut
- page: the change order's History tab (/ECO-2, History), then Views > Requirements (/views/plm-requirements)
- shots:
  1. ECO-2's History tab, scrolled to its stages: DRAFT › REVIEW › APPROVED › TO RELEASE › IMPLEMENTED. The stage strip changes to the change order's, every chip ticked, Implemented lit.
  2. Under the stages, in one frame: "Send for review, by hand, June Pyke"; "Ruth Comeau, Review the change, decided: “Approve”, signed" with its automations; "Wait until every changed document is approved"; "Documents approved → TO RELEASE"; "Paul LeBlanc, Release the new revisions, decided: “Release”, signed".
  3. A cut to the Requirements view, scrolled to "Trace", far enough that its first rows are clear of the "Talk to an agent" button (UI gaps 10). The requirement's row: Verification "VER-3 Count tests on one charge, at revision 2"; Result "Passed"; Status "Verified". The stage strip changes back to the requirement's, Verified lit.
  4. The stage strip comes down. Lower third from "The pack's written to": "You validate it for your own use."
- callouts:
  - [Automation] "Written as it happened" on ECO-2's History
  - [Automation] "Revision 2, verified again" on the requirement's Trace row
- narration: "So what changed, and who decided? The change order keeps its own history: who raised it, who approved it, who released it... and every automation that ran in between. And the trace shows the requirement at revision two, verified again. Nobody reconciled anything. The pack's written to ISO 13485 [I-S-O thirteen four eighty-five] and 21 CFR 820 [twenty-one C-F-R eight-twenty]."
- backed by: the record's History is written from its moves, work, signatures and automations: practicehub/journey.py (`record_journey`), docs/workflows.md "What the record page shows of a move"; modules/plm/views/plm-requirements.toml widget "Trace" (columns title, parent, product, satisfied_by, method, verification, Result, status); a view's rows are worked out from the records the reader may read (`Pipeline`, practicehub/views_query.py); verified again at revision 2: plm-verification.toml edge `pass`, automation `verify`, after the release set the requirement to approved at its next revision (modules/plm/pack.py `act_release`); docs/medical-device.md, clause table, rows "7.3.2 e) (traceability)" and 7.3.9; written to ISO 13485 and 21 CFR 820: docs/medical-device.md, its opening paragraphs, which also say it is not regulatory advice and that a company validates the hub for its own use.

## Scene 11: Who did what

- sign in as: none (a story card)
- page: a story card (recap)
- shots:
  1. Recap card. Title: "One change, start to finish". Three columns build in turn. People: "1 engineer, 3 reviewers", "4 signatures". Agents: "None in this one". The hub: "Routed 6 steps, each with a due date", "Held 1 requirement, reopened 1 document", "Moved the change on by itself", "Numbered 2 revisions".
  2. The line under them: "One change. Nothing out of step."
- callouts:
- narration: "So, who did what? June raised the change, and did the engineering. Ruth approved it. Omar approved the document. Paul released it, and signed off the new test. Nova did the rest: it held the requirement, reopened the document, moved the change on the moment that document was approved, and numbered every revision. One change. Nothing out of step."
- backed by: counted from the walk as recorded (walk.md, "The recap card's counts", this half's part). 1 engineer, 3 reviewers: June raised the change, revised the requirement and DI-301, ran VER-3, and signed nothing; Ruth, Omar and Paul each decided and signed. 4 signatures, read off the records' Signatures tabs: Ruth 1 (ECO-2 approved), Omar 1 (DI-301 approved), Paul 2 (ECO-2 released; VER-3 passed). 6 steps routed, each with a due badge on its page: review ECO-2, revise DI-301, approve DI-301, release ECO-2, run VER-3, review VER-3. 1 requirement held and 1 document reopened: ECO-2's approval (scene 5). Moved on by itself: the wait `documents-approved` (scene 7). 2 revisions numbered: DI-301 revision 2 ("Number the new revision", scene 6) and REQ-5 revision 2 (the release, scene 8). No agent: no step of these workflows is an agent's (scene 3).

## Scene 12: Close

- sign in as: none (end card)
- page: a story card (close)
- shots:
  1. End card: "Nova" / "Agents prepare. People decide. Nova does the rest." Under it: [CTA line: owner supplies; blank until then]
- callouts:
- narration: "Nova. Agents prepare. People decide... Nova does the rest."
- backed by: the series' close; no new claim.

## UI gaps

1. Fixed (C4): the dialog lists the approve branch now (scene 5, shot 2). Was: a change order's Approve dialog listed the wrong branch under "What follows": after "Hold each part and requirement for its next revision" come "Write why on the change: a part or requirement it names is not free to change", "Return the change to its author" and "Revise the change, or cancel it" (what runs only when the hold is refused), and not "Record the approval" or "Open each approved document for revision". The list is in the dialog while Ruth signs (scene 5, shot 2) and cannot be cropped: nothing points at it, and it should be mended before the final recording.
2. Not checked on the fixed build (the script does not show the held requirement's own page). Was: a held requirement's own page still shows the block of its first approval ("After “Approve”, Omar Haddad … Number the approved revision: ✓ done") as its latest move, and its header reads "Approve a requirement, 2nd time at Write the requirement and send it for review", though a held requirement is not sent for review. The same block stays on the page after the release. So scene 5 shows the hold from the change order's page, scene 6 cuts straight to the edit form, and scene 8 shows revision 2 on the view's board.
3. Fixed after the release (P11): the release clears the earlier revision's verification, so the Trace row has empty Verification and Result cells, and the board shows revision 2 under Approved with Verified empty (scene 8, shot 5). Was: while it is held, and after the release, the requirement still names the verification of its earlier revision as "Passed": on its Details, and on its Trace row, which is at the bottom of the frame in scene 8, shot 5 ("VER-2 … Passed … Approved"). The narration says so in that scene ("what was tested was revision one") and scene 9 verifies it again.
4. Fixed (fx-reqsig): the approval stays on its version while its verification is planned, run and passed. Was: from the moment a verification is planned for it, a requirement's page reads "Signatures: 0 on this version, 1 on earlier ones" in its side column (the hub's own note of the verification makes a new version), and its Signatures tab reads "Signed version 2, before VER-2 was linked …". The side column stays in frame however the page is scrolled, so it is beside the lock box in scene 2. After that the script shows the requirement from the Requirements view, the list and the change order, and its own page only as an edit form.
5. Fixed (P12): the work reads "Make a change", and the release signs “I release the new revisions this change order makes”; its "What follows" still says "Put the parts back in use, and the requirements back to approved…" for a change with no part. Was: the work on a change order is named for its workflow, "Change parts": in Your work, in the dialogs ("Review the change · Change parts: …") and in its History. The release signs “I release these parts at their new revision”. This change names a requirement and a document, and no part.
6. Fixed (P4): DI-301 is June's now, and its revision is given to her ("June Pyke given, not yet taken"). Was: DI-301's revision is not sent to a person: its owner in the demo is Omar, who is not a document author, so it reads "Waiting for Document author" (and "with Document author" on the change order). It is in June's Ready for you list all the same, which is what scene 6 shows; it is in Paul's too, and open to Kayla.
7. Stands on the fixed build. Nobody is asked who releases when the change is approved, so it reaches To release as "Waiting for Product owner" (scene 7, shot 5; scene 8, shot 2), not as given to Paul by name.
8. Fixed on the fixed build: DI-301's page reads only "After “Revise” … Moved on by itself … Number the new revision: ✓ done", and the box has no "Revision asked for" line. Was: DI-301's page, opened for revision, lists "Walk it from in force: ✓ done" under "After “Taken under control”", above "Then, “Revise”: Number the new revision: ✓ done"; and the "What changed since the version in use" box ends with "Revision asked for by its review: + No". Scene 6 points at the "Number the new revision" line and scene 7 at the Body line.
9. Fixed (C1): the badge reads the full days (5d, 14d, 3d, 7d). Was: a due date reads a day short the moment its work is routed ("Due in 4d" for five days, "Due in 13d" for fourteen, "Due in 2d" for three, "Due in 6d" for seven). The narration says "a due date", never a number of days.
10. Stands on the fixed build. Every page carries the "Talk to an agent" button at its bottom right, in a video that says there is no AI in this walk; on the Requirements view it covers the end of the Trace's third row when the Trace is at the bottom of the frame. Scene 10 scrolls the Trace up, so the row it talks about is clear of it.

## Open questions

1. **Who releases.** Decided, and in the pack (medical-device 4): Paul LeBlanc holds Product owner (`packs/medical-device/pack.toml`, his `roles`). June also holds it, but she revised the requirement, so Paul is the only one who may release. The off-camera role change the directions made before is gone.
2. **The demo named a wireless standard by its trademark.** Decided, and in the pack: `packs/medical-device/pack.py` says "wireless link" in DI-301, SPEC-301 and REQ-4.
3. **Scene 9 goes one step past the brief** (the requirement is verified again after the change). It is there because the release leaves the requirement Approved, not Verified, and the Trace would otherwise end on a row that reads "Passed" for a test of the earlier revision (UI gaps 3). Decided: kept.
4. **The change board's two decisions go to two people** (Omar approves the requirement, off camera here, Ruth the change order), so the cast is four. Ruth is kept because a change to an approved input reads as the weightier decision.
5. **The recap card's middle column** has no agent to describe. Decided: the card keeps three columns, and the agent's reads "None in this one".
6. **The demo's own change order, ECO-1,** stays in Review in Ruth's and Omar's lists through the walk and is never opened (its Why names a real spirometry standard's authors).
