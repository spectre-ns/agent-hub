# After the audit: nobody has to chase

- slug: qms
- length: 350 s (narration at about 150 words a minute)
- pack: medical-device
- audience: quality and regulatory managers who run audits, CAPAs and management reviews by hand
- promise: After an audit, Schooner carries the finding the rest of the way: it opens the corrective action, opens the procedure for revision, moves the CAPA on when the revision is approved, sends the effectiveness check to someone who did not do the work, and counts the management review's figures, while people investigate, decide and sign.
- story: STORY.md, video 5. The walk is three workflows as one job: an internal audit (qms-audit) from Planned to Closed; the CAPA its close opens (qms-capa) from Open to Closed, with the affected procedure's revision through document control (dms-review) in a cut, because the dms video walks it; and the management review (qms-management-review) from Preparing to Approved.
- before recording: a fresh demo install of its own, recorded on the day it is installed (the demo's review covers the period that ends that day: a CAPA closed a day later is outside it; installed from January to June it is the first half's review, and scene 14's first sentence changes). Use a state folder of its own: one that held an earlier install makes scene 17's Track page say it does not verify (UI gaps, 14). No agent acts in this walk; the demo's own agent reads its two complaints at install, so check that MR-1's figures read "now: Reportability 1" and "now: Investigation 1" before scene 14's cut, or word input 2 to match. Set the passphrases of Paul LeBlanc, Omar Haddad and Ruth Comeau, who sign on camera. Script order is recording order: the walk uses its records up (marketing/videos/out/v3/qms/walk.md is the walk, move by move). The browser's address bar stays out of frame; switching person is a cut. Three stage strips, changed at each hand-over: Planned, Fieldwork, Report, Closed; then Open, Actions, Verification, Closed; then Preparing, Approval, Approved. In a signing dialog, box the signature sentence, never the button or the passphrase box: a label sits above its box.

## Scene 1: The problem

- sign in as: none (a story card)
- page: a story card (problem)
- shots:
  1. Problem card. Title: "The audit is done." Four lines build as they are named: "Each finding goes into a tracker." "Someone chases the fix." "Someone else checks that it worked." "Someone builds the management review."
  2. The foot line comes up under them as the last sentence starts: "One spreadsheet. Five sources. Whoever remembers."
- callouts:
- narration: "The audit's done... and that was the easy part. Now each finding becomes a row in a tracker. Someone has to chase the fix. Someone else has to check that it worked. And twice a year, someone builds the management review by hand, from five different places. So what if nobody had to chase?"
- backed by:
  - the three jobs after an audit are the three workflows this video walks: a finding becomes a CAPA (`modules/qms/workflows/qms-audit.toml` edge `close`, `open-capas`), someone else checks it worked (`modules/qms/workflows/qms-capa.toml` work `verify`), and the review is built from the period's records (`modules/qms/workflows/qms-management-review.toml`).
  - twice a year: the demo's own review covers a half-year (`packs/medical-device/pack.py` `_audit_and_review`: "Management review, <year> second half").
  - five places: the five kinds of record a review's figures are counted from in this pack: CAPAs, internal audits, complaints, adverse event reports and the previous review's actions (`modules/qms/pack.py` `act_review_figures`: `_capa_rows`, `_audit_rows`, `_previous_rows`, `_other_rows`; `packs/medical-device/pack.toml` `[[practice.qms.review_figures]]`).
  - the tracker and the spreadsheet are the series' framing of work done by hand: no product claim.

## Scene 2: The same job, as workflows you can read

- sign in as: omar (Omar Haddad, Regulatory and quality manager)
- page: Settings > Workflows > Corrective or preventive action (/workflows/qms-capa)
- shots:
  1. The workflow page: its title, and the diagram "Where it stops, and how it moves on", from Open down to Verification. No stage strip yet.
  2. Hold on the move "Plan agreed" and the two automations drawn under it: "Write the plan into the CAPA" and "Open the affected documents for revision".
  3. Hold on the state Actions, marked "automated": "Wait until every affected…".
- callouts:
  - [Automation] "Automations, written into the move" on "Write the plan into the CAPA" and "Open the affected documents for revision", the two boxes under the move "Plan agreed"
  - [Automation] "A stage that moves on by itself" on the Actions state, marked "automated"
- narration: "Here's the same job in Schooner. Each part of it is a workflow you can read... and every move in a workflow carries its own automations, written here in plain words."
- backed by:
  - `modules/qms/workflows/qms-capa.toml`: states open, actions, verification, closed; edge `plan-agreed` with its two `[[edge.do]]`, `record-plan` "Write the plan into the CAPA" and `revise-documents` "Open the affected documents for revision"; state `actions`, whose only work is a wait.
  - states hold work, edges carry automations: `docs/workflows.md` "States and edges" ("Edge automations ... run as the record moves along the edge").
  - the page's diagram and its "automated" mark: `practicehub/web/server.py` `page_workflow`, `practicehub/web/flowmap.py`. Seen on the scratch hub: Open, "Plan agreed" with both automations, Actions "automated", Verification with "Did the action work?", all in one frame at 1920x1080.

## Scene 3: Three workflows, one thread

- sign in as: none (a story card)
- page: a story card (map)
- shots:
  1. Map card. Title: "After the audit". Three stages build, one as each is named, each marked as people's work: "Internal audit" (plan it, carry it out, report it: the lead auditor signs), "Corrective action" (find the cause, fix it, check it worked: someone else signs), "Management review" (prepare it, hold it: top management signs).
  2. The line between the stages comes up as the last sentence starts: "Schooner opens each record, sends each step on, and counts the figures."
- callouts:
- narration: "Three workflows, in a chain. An internal audit. The corrective action it opens. And the management review that looks back at both. There's no AI in this one: people do the work... and the workflow does the legwork in between."
- backed by:
  - the chain: closing an audit opens its CAPAs (`qms-audit.toml` edge `close`, `open-capas`); a review counts the period's CAPAs and audits (`qms-management-review.toml` `[[start.do]]` `count`; `modules/qms/pack.py` `_capa_rows`, `_audit_rows`).
  - people do the work and sign: every piece of work in the three workflows is a task or a gate with a `role` (prepare, fieldwork, report; investigate, verify; prepare, approve), and each gate is `signer = "person"`.
  - no AI in this one: no work in `modules/qms/workflows/*.toml` names a `skill`, and an agent is refused any step with no skill (`practicehub/engine.py` `Engine._refusals`); each workflow's page says "Agents may do: nothing" (`page_workflow`).
  - the legwork: the automations boxed in scenes 6, 9, 10, 14 and 15, and the engine's routing (`Engine._route`).

## Scene 4: Planned: Create starts the audit

- sign in as: omar (Omar Haddad, Regulatory and quality manager), then paul (Paul LeBlanc, Design engineer): the switch is a cut
- page: Start work > Internal audit, the create form (/records/Audit/new); then Paul's Your work
- shots:
  1. The stage strip comes up: Planned, Fieldwork, Report, Closed. Planned lights. The empty "Create an internal audit" form.
  2. Typed at speed: Title "Production and final test"; Scope "Assembly, final test and release of SpiroLite lots". Under "Document audited against" he clicks two: "WI-210 SpiroLite SL-100: assembly procedure" and "TP-220 SpiroLite SL-100: final test procedure". Planned for: today.
  3. Lead auditor: Paul LeBlanc. Auditee: Ken Boudreau.
  4. A quick scroll past the empty Findings table and the summary to "Next audit of this scope": a year from today. He clicks Create: the audit's page, AUD-3, Planned, at "Prepare the audit", "Paul LeBlanc given, not yet taken".
  5. Cut to Paul's Your work, Ready for you: the row AUD-3, "Internal audit: Production and final test", "Paul LeBlanc given, not yet taken".
- callouts:
  - [Automation] "Create starts its workflow" on the new audit's status line: Planned, at "Prepare the audit"
  - [Automation] "Already in Paul's list" on the AUD-3 row, "Internal audit: Production and final test"
- narration: "Omar runs quality. Today he's planning an audit of the production line, and the two procedures it's checked against. Paul will lead it; it's Ken's line. He clicks Create... and the audit's workflow is running. Its first job is in Paul's list. Omar didn't send it."
- backed by:
  - Omar may plan an audit: quality managers write quality records (`modules/qms/module.toml` `[grants.quality-manager]`; `packs/medical-device/pack.toml` member omar).
  - what an audit names: `modules/qms/types/Audit.toml` fields `scope`, `criteria` ("Document audited against"), `planned`, `lead_auditor`, `auditee`, `next_audit`.
  - Create starts its workflow: `Audit.toml` `workflow = { id = "qms-audit", ... }`; `qms-audit.toml` `[start]` to = "planned".
  - its first job is Paul's, unsent: work `prepare` "Prepare the audit" (role internal-auditor, `assign_to = "{{record.lead_auditor}}"`); the named member gets it when they hold the role (`practicehub/engine.py` `Engine._route`); Paul holds internal-auditor (`pack.toml` member paul).
  - seen on the scratch hub (walk.md, move 1): AUD-3, Planned, at "Prepare the audit", "Paul LeBlanc given, not yet taken"; Paul's Ready for you lists it.

## Scene 5: Fieldwork: the lead auditor, never the auditee

- sign in as: paul (Paul LeBlanc, Design engineer)
- page: AUD-3 "Internal audit: Production and final test" (/AUD-3), opened from his list: "Start the audit…", Edit, "Report the findings…"
- shots:
  1. AUD-3's page, as Paul (the row he clicked at the end of scene 4). He clicks "Start the audit…": the dialog "Start the audit", from Planned to Fieldwork, Lead auditor Paul LeBlanc, Auditee Ken Boudreau.
  2. The one refusal acted out, as "Suppose…" is said. He changes Auditee to Paul LeBlanc and clicks "Start the audit": the dialog stays, with the red banner "the internal audit has problems" and its reason, "Internal audit: the lead auditor is not the auditee: auditors do not audit their own work". Behind it AUD-3 is still Planned.
  3. He puts Auditee back to Ken Boudreau and clicks "Start the audit": the page reads Fieldwork, at "Carry out the audit and record its findings", "Paul LeBlanc given, not yet taken", "Due in 29d". The stage strip lights Fieldwork.
  4. A cut: he clicks Edit, fills two rows of the Findings table (1, 7.6, "Two of the five production records sampled do not name the torque driver used to close the housing (WI-210, step 2).", Minor nonconformity; 2, 4.2.4, "The bench copy of TP-220 is kept two benches from the test station.", Observation) and the Audit summary, and saves. The page shows both findings.
  5. He clicks "Report the findings…": the dialog shows the summary he wrote; he clicks "Report the findings". The page reads Report, at "Sign the audit report". The scene holds until it does.
- callouts:
  - [Rule] "The lead auditor is never the auditee" on the banner's reason, "auditors do not audit their own work"
  - [Automation] "A month on the clock" on the "Due in 29d" badge
  - [Person decides] "Paul records what he found" on the Findings table: "Minor nonconformity" and "Observation"
- narration: "Paul starts the audit. Suppose he names himself as the auditee too... Schooner refuses: auditors don't audit their own work, whoever writes the record. With Ken as the auditee, fieldwork begins, with a month on the clock. Paul writes up two findings: one nonconformity, one observation... and reports them."
- backed by:
  - starting it on its page: `Audit.toml` transition "Start the audit" (asks and requires `lead_auditor`, `auditee`); `qms-audit.toml` work `prepare`, `moves = ["in-progress", "cancelled"]`.
  - the refusal: `Audit.toml` `[[check]]` (`must = "record.lead_auditor != record.auditee"`, "the lead auditor is not the auditee: auditors do not audit their own work"); it holds whoever writes: `practicehub/hub.py` `Hub._check_record` (a type's checks are kept by every write).
  - a month on the clock: work `fieldwork` "Carry out the audit and record its findings" (`due = "30d"`, `escalate_to = "quality-manager"`, given to the lead auditor). The badge counts whole days left, so it reads "Due in 29d" (`practicehub/web/server.py` `_urgency`).
  - findings and grades: `Audit.toml` field `findings` (No., Clause, Finding, Grade: major, minor, observation, opportunity).
  - reporting them: transition "Report the findings" (requires `summary`); state `reporting`, label "Report".
  - seen on the scratch hub (walk.md, moves 2 to 5): the dialog answered 422 with that banner and AUD-3 stayed Planned; then Fieldwork with "Due in 29d"; then Report.

## Scene 6: Report: one signature, and what it sets off

- sign in as: paul (Paul LeBlanc, Design engineer)
- page: AUD-3 (/AUD-3) > Decide > "Report and close…"; then the audit's page, Closed
- shots:
  1. The stage strip lights Report. AUD-3: Report, at "Sign the audit report", "Paul LeBlanc given, not yet taken", "Due in 13d". Under Decide: "Report and close…" and "More fieldwork…".
  2. As the first sentence starts he clicks "Report and close…". The dialog: "Deciding is your electronic signature: “I report the findings of this audit”, over exactly what this step shows you." He types a comment, "Reported to Ken and Omar.", then his passphrase, and clicks "Report and close: sign and decide" as the sentence ends. Nothing boxes the dialog's "What follows" card (UI gaps, 1).
  3. The audit reads Closed. The stage strip lights Closed, every chip ticked. The block "After “Report and close”", Paul LeBlanc, "2 automations ran, 2 records started".
  4. Hold on "Open a CAPA for each nonconformity found: ✓ done" and the record under it: "Corrective action: AUD-3 finding 1: Production and final test", Open, "waiting for someone in Quality manager", "Due in 4d".
  5. Hold on "Plan the next audit of the same scope: ✓ done" and the record under it: "Internal audit: Production and final test", Planned.
- callouts:
  - [Person decides] "The lead auditor signs the report" on the signature sentence, "I report the findings of this audit"
  - [Automation] "Schooner opened the corrective action" on "Open a CAPA for each nonconformity found" and the CAPA under it
  - [Automation] "And planned next year's audit" on "Plan the next audit of the same scope" and the audit under it
- narration: "The report is Paul's to sign: he led the audit, and the auditee never signs it. Now watch what his signature sets off. Schooner opens a corrective action for the nonconformity... and none for the observation. And it plans next year's audit of the same line. Nobody copied a finding into a tracker."
- backed by:
  - Paul's to sign: `qms-audit.toml` work `report` "Sign the audit report" (gate, role internal-auditor, `assign_to = "{{record.lead_auditor}}"`, `signer = "person"`, meaning "I report the findings of this audit", `due = "14d"`, `escalate_to = "quality-manager"`).
  - never the auditee: the same work's `not_by = ["record.auditee"]` (`practicehub/hub.py` `Hub.not_by_refusal`; `practicehub/engine.py` `Engine.eligibility`).
  - his signature, with his passphrase: `practicehub/web/server.py` `_sign_prompt`, `_confirm_signer` (every signature asks for the passphrase again; agents never sign); what he signs is the audit as reported (`Audit.toml` lifecycle `locked = ["reporting", "closed", "cancelled"]`).
  - a corrective action for the nonconformity, none for the observation: edge `close`, `open-capas` (`for_each = "{{record.findings}}"`, `where = "each.grade in ['major', 'minor']"`; a CAPA, kind corrective, `source = "{{run.record}}"`).
  - next year's audit: `plan-next` "Plan the next audit of the same scope" (`when = "record.next_audit != null"`: same title, scope, criteria and auditee, planned for that date, `previous` this audit).
  - seen on the scratch hub (walk.md, move 6): "2 automations ran, 2 records started"; CAPA-2 Open, "waiting for someone in Quality manager", "Due in 4d"; AUD-4 Planned for a year on, Auditee Ken Boudreau, "Follows" AUD-3.

## Scene 7: The finding becomes a corrective action

- sign in as: none (a story card)
- page: a story card (chapter)
- shots:
  1. Chapter card. Title: "The corrective action". Line: "Opened by the audit's close. Nobody typed it."
- callouts:
- narration: "So the finding is now a corrective action... a CAPA [KAP-uh]."
- backed by: the CAPA is the one scene 6's close opened (`qms-audit.toml` `open-capas`); no new claim.

## Scene 8: Open: already in quality's list

- sign in as: ines (Ines Doucet, Quality engineer): the switch from Paul is a cut
- page: Your work (/), then CAPA-2 "Corrective action: AUD-3 finding 1: Production and final test": Edit, then Do it > "Done…"
- shots:
  1. The stage strip changes to the CAPA's: Open, Actions, Verification, Closed. Open lights. Ines's Your work, Ready for you: the row CAPA-2, "Corrective action: AUD-3 finding 1: Production and final test", "Due in 4d", "Waiting for Quality manager".
  2. She opens it. CAPA-2: Open, at "Investigate the root cause and plan the action". Details: the Problem, "Two of the five production records sampled do not name the torque driver used to close the housing (WI-210, step 2). (minor nonconformity against 7.6, found by internal audit AUD-3)", and "Raised from: Internal audit: Production and final test". At the right: "Started by “Report and close” on Internal audit: Production and final test".
  3. She clicks Edit, picks herself as Owner, clicks "WI-210 SpiroLite SL-100: assembly procedure" under "Document affected", and saves. Fast: two clicks and Save.
  4. She clicks "Done…": the dialog asks Root cause and Action plan. Typed at speed: "WI-210 gives the torque for the housing screws, but does not ask for the driver to be recorded." and "Revise WI-210: step 2 records the torque driver's asset tag on the production record." She clicks Done.
- callouts:
  - [Automation] "Already in quality's list, with its deadline" on the CAPA-2 row: "Waiting for Quality manager", "Due in 4d"
  - [Automation] "Written by Schooner, from the finding" on the Problem row and "Raised from"
  - [Person decides] "Ines finds the cause, plans the fix" on the dialog's "Root cause" and "Action plan"
- narration: "It's already in quality's list, with a deadline on it. Schooner wrote the problem from Paul's finding, and tied it back to his audit. Ines [ee-NESS], in quality, takes it. She names the procedure the fix will change... then records the root cause, and her plan: revise that procedure."
- backed by:
  - in quality's list, with a deadline: `modules/qms/types/CAPA.toml` `workflow = { id = "qms-capa", ... }` (making a CAPA starts it); `qms-capa.toml` work `investigate` "Investigate the root cause and plan the action" (role quality-manager, `due = "5d"`, `escalate_to = "quality-manager"`). It goes to the role, not a named person: the audit's close asks nobody who investigates. The badge reads "Due in 4d" (`_urgency` counts whole days).
  - written from the finding, tied to the audit: `qms-audit.toml` `open-capas` data (`title = "{{record.meta.key}} finding {{each.number}}: {{record.title}}"`, `problem = "{{each.finding}} ({{each.grade}} nonconformity against {{each.clause}}, found by internal audit {{record.meta.key}})"`, `source = "{{run.record}}"`); `CAPA.toml` field `source`, label "Raised from".
  - Ines takes it: she holds quality-manager (`pack.toml` member ines).
  - the procedure it will change: `CAPA.toml` field `documents` ("Document affected", a reference to a controlled document).
  - the root cause and the plan: the work's fields `root_cause` and `plan`, both required; edge `plan-agreed`.
  - seen on the scratch hub (walk.md, moves 7 to 9): the row in Ines's and Omar's Ready for you; the Problem as quoted; the dialog's two fields.

## Scene 9: Actions: the hub opens the procedure, and the CAPA waits

- sign in as: ines (Ines Doucet, Quality engineer)
- page: CAPA-2 (/CAPA-2), at Actions
- shots:
  1. The stage strip lights Actions. CAPA-2: Actions, at "Wait until every affected document is approved". The block "After “Plan agreed”", Ines Doucet, "2 automations ran": "Write the plan into the CAPA: ✓ done", "Open the affected documents for revision: ✓ done".
  2. Hold on the line above the block: "WI-210 SpiroLite SL-100: assembly procedure", Draft, "Write the revision and send it for review with Document author, due" and its date, two weeks on.
  3. Hold on the status line: Actions, at "Wait until every affected document is approved". No person's name is on it.
  4. A cut, off camera, in document control's own workflow: on the document she clicks Edit, rewrites step 2 ("Close the housing; torque the four screws to 0.4 N m. Write the torque driver's asset tag on the production record."), says what changed ("Step 2 records the torque driver's asset tag (CAPA-2)."), saves, clicks "Send for review…" and picks Omar Haddad, the only choice, for "Approve the document for use". The camera never shows the document's page while it is a draft (UI gaps, 2). Back on CAPA-2, the same line now reads: In review, "Approve the document for use with Omar Haddad, due" and its date.
- callouts:
  - [Automation] "Two automations ran on that move" on the "After “Plan agreed”" block
  - [Automation] "Schooner opened the procedure for revision" on the line "WI-210 SpiroLite SL-100: assembly procedure", Draft
  - [Automation] "The CAPA waits by itself" on the status "Wait until every affected document is approved"
- narration: "Agreeing the plan set off two automations. Schooner wrote the plan into the CAPA... and opened the procedure for revision. Document control's own workflow carries the rewrite: it's in the authors' list, with two weeks on it. The CAPA just waits. Ines rewrites step two... and sends it to be approved."
- backed by:
  - two automations on the move: `qms-capa.toml` edge `plan-agreed`: `record-plan` "Write the plan into the CAPA" (the root cause, the plan, and a line under "Actions taken"), `revise-documents` "Open the affected documents for revision" (`for_each = "{{record.documents}}"`, `where = "each_record.status == 'approved'"`, the document's status set to draft).
  - document control carries the rewrite: `modules/dms/workflows/dms-review.toml` edge `revised` ("Number the new revision": revision 3 becomes 4, and the next run walks it), work `revise` "Write the revision and send it for review" (role document-author, `assign_to = "{{record.owner}}"`, `due = "14d"`, `escalate_to = "document-controller"`). WI-210's owner, Omar, is not a document author, so it is the authors' (`Engine._route`: the named member only when they hold the step's role); Ines is one (`pack.toml` member ines).
  - the CAPA waits by itself: state `actions`, work `documents-approved` "Wait until every affected document is approved" (`kind = "wait"`, `for_each = "{{record.documents}}"`, `until = "each_record.status == 'approved' or each_record.status == 'obsolete'"`); its page lists each document with where it is and who holds it (`practicehub/web/record_work.py` `record_work`); the document controller gets a notice of what it waits for (the wait's `role`).
  - sending it to be approved: `dms-review.toml` work `revise`, `moves = ["in-review", "retiring"]`; the required "Who does “Approve the document for use”" choice (`docs/workflows.md` "Work goes to a person, chosen where it is set going"; `practicehub/web/server.py` `_assign_fields`); Omar is the only document controller (`pack.toml`).
  - seen on the scratch hub (walk.md, moves 9 to 12): the block; the line reading Draft "with Document author", then In review "with Omar Haddad".

## Scene 10: The revision is approved

- sign in as: omar (Omar Haddad, Regulatory and quality manager): the switch from Ines is a cut
- page: Your work (/), then DOC-2 "WI-210 SpiroLite SL-100: assembly procedure" > Decide > "Approve…"; then CAPA-2
- shots:
  1. The stage strip stays on Actions: the CAPA is still waiting. Omar's Your work, Ready for you: the row DOC-2, "Control a document: WI-210 SpiroLite SL-100: assembly procedure", "Due in 2d", "Omar Haddad given, not yet taken".
  2. He opens it. DOC-2: In review, at "Approve the document for use". The panel "What changed since the version in use" is open on the page: Revision, 3 to 4, and step 2's old line and new line.
  3. As "He signs" is said he clicks "Approve…": "Deciding is your electronic signature: “I approve this document for use”, over exactly what this step shows you." He types his passphrase and clicks "Approve: sign and decide". The scene holds for it.
  4. DOC-2 reads Approved. The block "After “Approve”", Omar Haddad, "2 automations ran": "Publish the approved document: ✓ done", "Ask whoever must read it: ✓ done".
  5. He opens CAPA-2 from the document's "Linked here": it reads Verification. Hold on the status as the last sentence ends.
- callouts:
  - [Automation] "In his list, by name" on the DOC-2 row: "Omar Haddad given, not yet taken"
  - [Person decides] "A document controller who didn't write it" on the signature sentence, "I approve this document for use"
  - [Automation] "Published, and production asked to read it" on the "After “Approve”" block
- narration: "Approving it falls to Omar: he controls documents, and he didn't write this revision. He signs... and Schooner asks the production team to read the new one. That's document control's story, with a video of its own. Now look at the corrective action."
- backed by:
  - Omar approves, and didn't write it: `dms-review.toml` work `approve` "Approve the document for use" (gate, role document-controller, `signer = "person"`, `not_by = ["record.editors"]`, meaning "I approve this document for use", `due = "3d"`); given to him by name by the choice in scene 9's cut. The badge reads "Due in 2d".
  - in force, production asked to read it: edge `approve`: `publish` "Publish the approved document" (effective today, review a year on), `ask-trainees` "Ask whoever must read it" (`modules/dms/pack.py` `act_ask_trainees`); WI-210 names Production as who must read it (`packs/medical-device/pack.py` `READERS`). Seen: TRN-3, "WI-210 … revision 4: Ken Boudreau", in Ken's list.
  - a video of its own: the dms video (STORY.md, video 6) walks a revision from Draft to Approved and its readers.
  - seen on the scratch hub (walk.md, moves 12 and 13): in review, the page's block is gone and "What changed since the version in use" shows the two lines of step 2; then Approved, "2 automations ran", Effective from today, Review by a year on.

## Scene 11: Verification: it moved on by itself

- sign in as: omar (Omar Haddad, Regulatory and quality manager), then ines (Ines Doucet, Quality engineer): the switch is a cut
- page: CAPA-2 (/CAPA-2), at Verification, and its History tab; then the same page as Ines
- shots:
  1. The stage strip lights Verification. CAPA-2: Verification, at "Did the action work?", "Waiting for Quality manager", "Due in 29d".
  2. He clicks History and scrolls to the stages. Under Actions: "Wait until every affected document is approved", over; then the move "Ready for verification → Verification" with "Move to Verification: ✓ done". The Verification stage carries the automation mark. No person's name is on either line.
  3. Cut to Ines, on the same CAPA. She opens "What you may not do here, and why": "Effective: you did 'Investigate the root cause and plan the action': whoever did it does not also do this", and the same for "Not effective".
- callouts:
  - [Automation] "Moved on by itself" on the History's "Ready for verification" move and "Move to Verification: ✓ done"
  - [Rule] "Never checked by whoever investigated" on Ines's line "Effective: you did 'Investigate the root cause and plan the action'"
- narration: "It moved on... by itself. It was waiting for that approval, so the same save that approved the document sent it on to verification. Did the action work? That question goes to quality... but not to Ines. She investigated, so Schooner won't take her answer."
- backed by:
  - moved by itself, in the same save: a wait's `until` is checked whenever a record changes (`docs/workflows.md` "wait"); `practicehub/engine.py` `Engine.on_record` calls `recheck_waits` for the record that changed, inside the write that changed it; `qms-capa.toml` edge `ready` "Ready for verification". Seen on the scratch hub's track (walk.md, "When the CAPA moved"): Omar's signature, the document's move to Approved and the CAPA's move to Verification are in the same second, each event caused by the one before, with no clock tick between.
  - the question goes to quality: work `verify` "Did the action work?" (gate, role quality-manager, `due = "30d"`, `escalate_to = "quality-manager"`).
  - not to Ines: `not_by = ["investigate", "act"]` (whoever investigated or acted, in this pass or an earlier one); `Engine.eligibility`; the page's "What you may not do here, and why" (`Hub.not_by_refusal`). Seen: in Ines's Your work the CAPA is under "Work in your roles that you cannot take", "Not for you: whoever did 'Investigate the root cause and plan the action' does not also do this".

## Scene 12: Closed: signed by someone who didn't do the work

- sign in as: omar (Omar Haddad, Regulatory and quality manager): the switch from Ines is a cut
- page: CAPA-2 (/CAPA-2) > Decide > "Effective…"
- shots:
  1. As Omar: CAPA-2, Verification, "Due in 29d". Under Decide: "Effective…" and "Not effective…". He clicks "Effective…".
  2. The dialog: "Deciding is your electronic signature: “I have checked this action and found it effective”, over exactly what this step shows you." He types a comment, "Checked at the bench with Ken: the record names the driver.", then his passphrase, and clicks "Effective: sign and decide".
  3. CAPA-2 reads Closed. The stage strip lights Closed, every chip ticked.
- callouts:
  - [Automation] "A month to check it worked" on the "Due in 29d" badge
  - [Person decides] "Omar didn't investigate: he signs" on the signature sentence, "I have checked this action and found it effective"
- narration: "So it comes to Omar. He has a month to see whether the fix holds. For this walk-through, he checks it today. He signs that the action was effective... and the CAPA closes. Nobody forwarded anything."
- backed by:
  - it comes to Omar: he and Ines are the two quality managers (`pack.toml` members), and she is kept off it (scene 11).
  - a month: work `verify`, `due = "30d"`; late, quality managers are told (`escalate_to`; `practicehub/engine.py` `Engine._tick`).
  - he checks it today: the walk does every step on one day, and says so; the CAPA's History shows each stage's real length (scene 17).
  - he signs that it was effective: `signer = "person"`, meaning "I have checked this action and found it effective"; edge `effective` to closed; `_sign_prompt`, `_confirm_signer`.
  - nobody forwarded anything: each hand-over from scene 6 to here was an edge's automation or the engine's routing (walk.md, "Counts": 10 steps put in a list, 7 moves made by a workflow).
  - seen on the scratch hub (walk.md, move 15): Closed; Signatures: Omar Haddad, "I have checked this action and found it effective", "This version".

## Scene 13: The management review

- sign in as: none (a story card)
- page: a story card (chapter)
- shots:
  1. Chapter card. Title: "The management review". Line: "Twice a year, top management looks at all of it."
- callouts:
- narration: "Twice a year, it all goes to top management."
- backed by: the demo's review covers a half-year (`packs/medical-device/pack.py` `_audit_and_review`); top management approves it (`qms-management-review.toml` work `approve`, role top-management); no new claim.

## Scene 14: Preparing: counted, and laid out, by the hub

- sign in as: omar (Omar Haddad, Regulatory and quality manager)
- page: Management reviews > "Management review, 2026 second half" (/MR-1)
- shots:
  1. The stage strip changes to the review's: Preparing, Approval, Approved. Preparing lights. MR-1: Preparing, at "Prepare the management review". The block "After “Preparing”": "Count the quality records for the period: ✓ done", "Lay out the inputs every review covers: ✓ done".
  2. Details, "Inputs reviewed": twelve rows, from "Feedback" to "New or revised regulatory requirements", each "What it showed" still a dash. Lower third, while they are on screen: "You validate it for your own use."
  3. Scroll to "Figures for the period": eighteen rows. Hold on the corrective action rows; "corrective actions closed in the period" reads 0.
  4. A cut: he clicks Edit, writes what each of the twelve inputs showed and one row under "Outputs and decisions" ("Check the next three lots' production records for the driver's asset tag", Improvement of the quality system or its processes, Ines Doucet, due in two months), and saves. The page shows the twelve rows written.
- callouts:
  - [Automation] "Done by Schooner when it started" on the "After “Preparing”" block
  - [Automation] "Every input ISO 13485 lists" on the "Inputs reviewed" rows, "Feedback" to "New or revised regulatory requirements"
  - [Automation] "Counted by Schooner, never typed" on the "Figures for the period" table
- narration: "This is the review for the second half of the year. When it started, Schooner did two things by itself. It laid out the twelve inputs ISO 13485 [I-S-O thirteen four eighty-five] lists... and it counted the period's figures: corrective actions, audits, complaints, reports to regulators. Omar writes in what each one showed, and what was decided."
- backed by:
  - the review: `packs/medical-device/pack.py` `_audit_and_review` (created by Omar at install: "Management review, <year> second half", from 1 July to the install day, attendees Ruth, Omar and Ines).
  - two things by itself when it started: `qms-management-review.toml` `[[start.do]]` `count` "Count the quality records for the period" (action `qms.review-figures`) and `inputs` "Lay out the inputs every review covers" (`qms.review-inputs`); `modules/qms/pack.py` `act_review_figures`, `act_review_inputs`.
  - the twelve inputs ISO 13485 lists: `packs/medical-device/pack.toml` `[practice.qms]` `review_inputs_required` ("The inputs every management review covers (ISO 13485 5.6.2 a) to l))").
  - the figures: `_capa_rows` (opened, opened from an internal audit, closed, open at the end, for corrective and preventive actions), `_audit_rows` (planned, closed, findings by grade), `_other_rows` with `[[practice.qms.review_figures]]` (complaints received, by where each stands; adverse event reports filed). Counted, never typed: `ManagementReview.toml` field `figures`, `by = "workflow"` (`tests/test_qms.py`: "the figures are counted, never typed").
  - Omar writes the inputs and the decisions: work `prepare` "Prepare the management review" (role quality-manager); `ManagementReview.toml` fields `inputs`, `outputs`.
  - the lower third: the pack is written to ISO 13485:2016 and 21 CFR 820 (`packs/medical-device/pack.toml`, header; `docs/medical-device.md`); nothing here is regulatory advice.
  - seen on the scratch hub (walk.md, moves 16 and 17): the block; twelve rows of dashes; eighteen figures, "corrective actions closed in the period" 0.

## Scene 15: Approval: held, and counted again

- sign in as: omar (Omar Haddad, Regulatory and quality manager)
- page: MR-1 (/MR-1) > "Record as held…"
- shots:
  1. He clicks "Record as held…": the dialog, from Preparing to Approval. Held on: he types today's date. Attendees: Ines Doucet, Omar Haddad and Ruth Comeau are already picked.
  2. A quick scroll of the dialog, past its inputs table, to its foot (UI gaps, 3): "Who does “Approve the outputs of the management review”". He picks Ruth Comeau, the only choice. Under it: "It goes to this person, not to everyone who holds Top management." He clicks "Record as held".
  3. The stage strip lights Approval. MR-1: Approval, at "Approve the outputs of the management review", "Ruth Comeau given, not yet taken", "Due in 13d". The block "After “Held”": "Count the quality records for the period again: ✓ done".
  4. Scroll to "Figures for the period". Hold on "corrective actions closed in the period": 1. Around it: "corrective actions opened in the period" 2; "internal audits closed in the period" 2.
- callouts:
  - [Rule] "Only top management may approve" on "Who does “Approve the outputs of the management review”"
  - [Automation] "Counted again, as it was held" on "Count the quality records for the period again: ✓ done"
  - [Automation] "The CAPA you just watched close" on the row "corrective actions closed in the period", 1
- narration: "He records the review as held, and picks who approves it. Ruth is the only choice: only top management may. Schooner counts again... so the figures are the ones the meeting saw. Look at this line. Corrective actions closed in the period... one. That's the CAPA you just watched close. Nobody typed that number."
- backed by:
  - recorded as held: `modules/qms/types/ManagementReview.toml` transition "Record as held" (asks `held_on`, `attendees`; requires `held_on`, `attendees`, `inputs`, `outputs`; its check `qms.review-inputs`: every input the practice requires says what it showed, `modules/qms/pack.py` `check_review_inputs`).
  - Ruth is the only choice: work `approve` "Approve the outputs of the management review" (gate, role top-management, `signer = "person"`); Ruth alone holds top-management (`pack.toml` member ruth); the required "Who does …" choice offers the active people who hold the role (`docs/workflows.md`; `_assign_fields`).
  - the hub counts again: edge `held`, `count-again` "Count the quality records for the period again" (`qms.review-figures`: "the figures it was held on, kept with the outputs that are approved").
  - closed in the period, one: `_capa_rows` counts a corrective action whose first day in closed is in the period; CAPA-2 closed in scene 12. Seen on the scratch hub (walk.md, move 18): 0 when the review started, 1 when it was held; opened 1 to 2; audits closed 1 to 2.

## Scene 16: Approved: top management signs

- sign in as: ruth (Ruth Comeau, President): the switch from Omar is a cut
- page: Your work (/), then MR-1 > Decide > "Approve…"; then its Signatures tab
- shots:
  1. Ruth's Your work, Ready for you: the row MR-1, "Management review, 2026 second half", "Due in 13d", "Ruth Comeau given, not yet taken".
  2. She opens it: Approval, at "Approve the outputs of the management review". The inputs, each with what it showed; a scroll past the figures to the output row.
  3. She clicks "Approve…": "Deciding is your electronic signature: “I approve the outputs of this management review”, over exactly what this step shows you." She types a comment, "Outputs agreed.", then her passphrase, and clicks "Approve: sign and decide". Nothing boxes the dialog's "What follows" card (UI gaps, 1).
  4. MR-1 reads Approved. The stage strip lights Approved, every chip ticked. She clicks Signatures and scrolls to the row: Ruth Comeau, "I approve the outputs of this management review", "This version", "Outputs agreed."
- callouts:
  - [Automation] "In Ruth's list, with two weeks" on the MR-1 row: "Ruth Comeau given, not yet taken", "Due in 13d"
  - [Person decides] "Ruth signs what the review decided" on the signature sentence, "I approve the outputs of this management review"
  - [Rule] "Signed, and locked" on the Signatures row, "This version"
- narration: "It's in Ruth's list, with two weeks on it. She's the president, so the approval is hers. She reads what she's signing... then approves, with her own passphrase. The review is signed... and from here, nobody edits it."
- backed by:
  - in Ruth's list, with two weeks: work `approve`, `due = "14d"`, `escalate_to = "quality-manager"`; given to the person picked in scene 15. The badge reads "Due in 13d".
  - the approval is hers: role top-management; Ruth Comeau, President (`pack.toml` member ruth).
  - what she signs: the gate's instructions ("Check the inputs, the figures and the outputs as they are written on the review: they are what you sign"), meaning "I approve the outputs of this management review"; her own passphrase (`_sign_prompt`, `_confirm_signer`).
  - nobody edits it: `ManagementReview.toml` lifecycle `locked = ["held", "approved", "cancelled"]`; the signature is on the track with the version it covers (`practicehub/track.py` `append`).
  - seen on the scratch hub (walk.md, move 19): Approved; Signatures: Ruth Comeau, that meaning, "This version", her comment, and its track event.

## Scene 17: The tracker nobody keeps

- sign in as: omar (Omar Haddad, Regulatory and quality manager): the switch from Ruth is a cut
- page: Views > CAPAs (/views/qms-capas); then CAPA-2 > History; then Settings > Track (/track)
- shots:
  1. The stage strip comes down. The CAPAs view: the board "By status" (Verification: "AUD-1 finding 1: Complaint handling"; Closed: "AUD-3 finding 1: Production and final test") and the table "Raised from another record", each CAPA beside the audit that raised it.
  2. CAPA-2's History, scrolled to its stages: Open, "started from Internal audit: Production and final test (“Report and close”)"; Actions; Verification; Closed. Each line carries who did it: a person, or the automation mark.
  3. The track: the banner "The track verifies: … events, each chained to the one before, every signature valid."
- callouts:
  - [Automation] "The tracker: nobody keeps it" on the table "Raised from another record"
  - [Automation] "Written as it happened" on the History's stages, from "started from Internal audit: Production and final test"
  - [Rule] "Each event chained to the one before" on the banner, "The track verifies"
- narration: "And the tracker? Here it is: every corrective action, where it stands, and the audit that raised it. Nobody keeps this page. Each record carries its own history... on an audit trail where each entry is chained to the one before."
- backed by:
  - the view: `modules/qms/views/qms-capas.toml` (the board "By status"; the table "Raised from another record": title, source, opened, status), worked out from the records each time it is read (`practicehub/views.py`).
  - each record's history: `practicehub/journey.py` (`Hub.record_journey`: the stages, the work done in each, each move and its automations, each marked by who did it).
  - chained: `practicehub/track.py` (`append`: each event's hash covers the one before; `verify` checks the chain and every signature).
  - seen on the scratch hub (walk.md, "The proof"): the view's two rows; the History as described; "The track verifies: 1201 events, each chained to the one before, every signature valid."

## Scene 18: Who did what

- sign in as: none (a story card)
- page: a story card (recap)
- shots:
  1. Recap card. Title: "From a finding to a signed review". Three columns build in turn, one as each is named. People: "9 steps of work", "4 signatures". Agents: "None in this one". The hub: "Opened 3 records", "Sent 10 steps to their people", "Set 8 deadlines", "Counted 18 figures", "Wrote the audit trail".
  2. The line under them, as the last sentence starts: "Nobody chased anything."
- callouts:
- narration: "So, who did what? Four people did the work that was theirs, and signed for it four times. No agent, this time. Schooner did the rest: it opened the records, sent on every step, set the deadlines, counted the figures... and wrote it all down. Nobody chased anything."
- backed by:
  - every number is counted from the walk's own track by `marketing/videos/out/v3/qms/counts.py`, over the events about AUD-3, CAPA-2, AUD-4, DOC-2, TRN-3 and MR-1 from the audit's creation to the review's approval (walk.md, "Counts"; the recording counts its own walk the same way).
  - people: 4 who acted (Omar, Paul, Ines, Ruth); 9 steps of work finished (`item.completed`, `gate.decided`, and a person's move that does its open step); 4 signatures (events that carry one: Paul's report, Omar's document approval, Omar's "effective", Ruth's approval).
  - agents: no event by an agent.
  - the hub: 3 records opened (`record.created` by a workflow: CAPA-2, AUD-4, and TRN-3, the reading asked of production); 10 steps put in a list (`step.activated`), 6 of them to a named person; 8 deadlines (7 steps with a due time, and the reading's due date); 18 figures on the review (counted when it started, at install, and again when held); the audit trail (125 events about those records).
  - the automations are the `[[edge.do]]` and `[[start.do]]` entries of `qms-audit.toml`, `qms-capa.toml`, `qms-management-review.toml` and `dms-review.toml`: part of each workflow's own definition (`docs/workflows.md`).

## Scene 19: Close

- sign in as: none (end card)
- page: a story card (close)
- shots:
  1. End card: "Schooner" / "Agents prepare. People decide. Schooner does the rest." Under it: [CTA line: owner supplies; blank until then]
- callouts:
- narration: "Schooner. Agents prepare. People decide... Schooner does the rest."
- backed by: the series' close; no new claim.

## UI gaps

- 1. A signing dialog's "What follows" lists "No longer returned" first, on an audit and on a review that were never returned: Paul's "Report and close" (above "Open a CAPA for each nonconformity found") and Ruth's "Approve" (above "Move to Approved"). The automation then changes nothing, so the page's "After" block lists one fewer than the dialog promised. The dialog cannot be cropped while a passphrase is typed: scenes 6 and 16 show it and box only the signature sentence. To fix before recording: `clear-return` on `qms-audit.toml` edge `close` and `qms-management-review.toml` edge `approve` (`Engine.outcome_follows` lists every automation of the edge).
- 2. A document a CAPA opens for revision credits the move to the wrong person. DOC-2's page, as a draft, reads "After “Signed as read”", Ken Boudreau, the install's time, "Find their training record for the revision they signed: ✓ done", then "Then, “Revise”", "Number the new revision: ✓ done": Ken's reading signature from the demo, not Ines's "Plan agreed" on CAPA-2. (A document nobody signed reads "After “Taken under control”", automation.) Scene 9 shows the hand-over from the CAPA's own page and keeps the draft's page off camera; scene 10 opens the document once it is in review, where the block is gone.
- 3. The "Record as held" dialog repeats the whole "Inputs reviewed" and "Outputs and decisions" tables in a 720-pixel dialog: each "What it showed" is cut off ("Two complaints, both from clin"), the output row too ("Check the next tl", "Ines Douc"), and 1,400 pixels of form sit in an 880-pixel box. Scene 15 holds on its top (Held on, Attendees) and scrolls past the inputs to its foot ("Who does …"), where the output row's cut-off cells are still in frame above the choice. The dialog also shows "Loading…" for about a second as it opens.
- 4. "Held on" starts empty in that dialog (no default of today): scene 15 types the date.
- 5. Due badges count whole days left: a 30-day deadline reads "Due in 29d" the moment it is set, 14 days "Due in 13d", 5 days "Due in 4d", 3 days "Due in 2d". The narration says "a month" and "two weeks", and gives no number where the badge would contradict it.
- 6. Two steps go to a role's list, not to a named person: the CAPA's investigation (the audit's "Report and close" dialog has no "Who does …" choice for it) and its verification (it arrives by a wait, with nobody to ask). The page reads "Waiting for Quality manager". The narration says "quality's list".
- 7. WI-210's revision goes to "Document author", not to a person: its owner is Omar, who is not a document author (six of the demo's seven documents are his). The narration says "the authors' list"; Ines takes it in the cut.
- 8. The investigation's dialog asks only "Root cause" and "Action plan". The affected document is named beforehand in a plain Edit, and the CAPA locks when the plan is agreed: named late, no document is opened and the CAPA goes straight to Verification. Scene 8 shows the Edit, then "Done…".
- 9. The Signatures and History tabs repeat the record's Details above their own content: on MR-1 the signature row is two screens down. Scenes 11, 16 and 17 scroll to it.
- 10. A CAPA's page never says it moved on by itself: at Verification its block is still "After “Plan agreed”", and once closed it has no block at all (the close's one automation changed nothing). Scene 11 shows the move in the History tab.
- 11. "After “Held”" is credited to "automation", not to Omar, who recorded the review as held. Scene 15 boxes the automation's own line.
- 12. A review's figures are counted when it starts and when it is held, with no way to count again in between: while Omar writes the inputs, the page still shows the start's figures. Scene 14 shows them as the start's, and scene 15 the recount.
- 13. A locked record's notice reads oddly by its state's name: "An Internal audit that is Report is not edited", "A CAPA that is Actions is not edited", "A Management review that is Approval is not edited". Not framed.
- 14. `init --force` drops the database but keeps the state folder's `track.anchors`, the anchors of the hub it replaces: served again, the new hub's Track page reads "The track does not verify: event … was anchored on … and is missing or changed: events were removed or the database was replaced". Scene 17's banner needs a state folder with no earlier install's anchors (walk.sh removes its own before it installs).
- 15. Once the hub is serving, the morning's schedules fire beside the walk (calibration due, who must read what): "Calibrate it" lands in production's list, and 15 of the walk's 157 track events are the clock's. Not framed; counts.py leaves them out of the recap.

## Open questions

- Length: about 5 min 50 s as written (19 scenes, 5 of them cards), close to the 6-minute limit. If the render runs past it, drop the two chapter cards (scenes 7 and 13: 10 s), then the acted refusal in scene 5 (12 s). A split would be: part 1, the audit and its CAPA (scenes 1 to 12, with a recap); part 2, the management review (scenes 13 to 16, the proof and the recap).
- Scene 12 says out loud that the effectiveness check is signed on the day ("For this walk-through, he checks it today"), because the whole walk is one day and the History shows each stage lasted seconds. Is that the right way to say it for the regulatory view, or should verification be left unsigned and shown from the demo's CAPA-1 instead? (The brief asks for the CAPA to reach Closed.)
- The map card (scene 3) shows the three workflows as three stages; the eleven states are on the stage strips. Should the map card draw all eleven as three rows?
- UI gaps 1 and 2 are the two that read wrong on camera. Are they fixed in the product before recording, or kept framed as written?
- The recap's numbers come from counts.py on the recorded walk; the scratch walk gave 4 people, 9 steps, 4 signatures, 3 records, 10 steps routed, 8 deadlines, 18 figures.
