# Schooner: one complaint, start to finish

- slug: overview
- length: 380 s (narration at about 150 words a minute)
- pack: medical-device
- audience: an owner or operations lead at a small regulated business, first time seeing Schooner
- promise: Schooner does the work between the decisions: it routes every step, opens the records each step needs, sets every deadline and writes the audit trail, while an agent reads and drafts and people decide and sign.
- story: STORY.md, video 1. The walk is Complaint handling (md-complaint) from Received to Closed, with its two adverse event reports (md-adverse-event) from Drafting to Filed. The close opens a corrective action (qms-capa), whose own walk is the qms video's.
- before recording: a fresh demo install of its own, on an empty state folder. Only Omar Haddad signs on camera: six signatures, each with his passphrase. Kayla Doucet signs nothing in this walk. Agents run on the real model, and the recording cuts while they work: once after Create (the reading) and once after the investigation (both drafts, so each draft reads the investigation). The demo's own notices are acknowledged first (Omar, Kayla), so a notice on screen is this complaint's. The browser's address bar stays out of frame; switching person is a cut. The stage strip reads: Received, Triage, Reportability, Investigation, Reporting, Closing, Closed. On a fresh install the complaint is CMP-3, its reports AER-3 (FDA) and AER-4 (Health Canada), and the corrective action CAPA-2. The walk log is out/v3/overview/walk.md.

## Scene 1: The problem

- sign in as: none (a story card)
- page: a story card (problem)
- shots:
  1. Problem card. Title: "A complaint comes in." The dial "30 days" comes in on "From that call, a clock is running". Four lines build as they are named: "Someone writes it down." "Someone works out how serious it is." "Someone decides: does the regulator have to be told?" "Someone files the report. Within 30 days."
  2. The foot line comes up under them: "Four inboxes. One spreadsheet. Whoever remembers to chase."
- callouts:
- narration: "A therapist picks up a device after a night on its charger... and burns her fingers on the handle. She calls the company that makes it. From that call, a clock is running. Someone has to write it down. Work out how serious it is. Decide whether the regulator has to be told... and if so, file a report within thirty days. At a small company, that's four inboxes, a spreadsheet, and whoever remembers to chase. And the regulator won't care whose inbox it sat in."
- backed by: the complaint is the overview's own (scene 3: "SpiroLite handle overheated on its charger; therapist's fingers burned"); the four jobs are the workflow's own stages (packs/medical-device/workflows/md-complaint.toml: triage, reportability, the reports, each due as its rule says from the day received); thirty days: the 30-day report Omar decides on in scene 5 (md-complaint.toml edge "Reportability decided", `due = "{{record.received + 30d}}"`). The inboxes and the spreadsheet are the series' framing of work done by hand; no product claim.

## Scene 2: The same job, as a workflow you can read

- sign in as: omar (Omar Haddad, Regulatory and quality manager)
- page: Settings > Workflows > Complaint handling (/workflows/md-complaint)
- shots:
  1. The workflow page: its title, "Complaint handling", what it is for, and under "Where it stops, and how it moves on" the top of its diagram: Enters, the state Triage, the move "Triaged", the state Reportability, the move "Reportability decided".
  2. Scroll a quarter of a screen, so Triage stays in frame and the dashed boxes under "Reportability decided" come up, each marked A: "Open the FDA 30-day report", "File it under the complaint", "Open the FDA 5-day report" (each with its condition under it: "only when us report is fda 30 and not fda report"). Hold on them while the automations are named.
  3. In the same frame, the Triage box: its task "Read the complaint", "Complaint intake", marked AI.
  4. Scroll on down the diagram, past the other reports' boxes, Investigation and Reporting (marked "automated": "Wait until every report is filed"), to Closing: "Review the complaint for closing", "Quality manager", marked D; under it the move "Close, with a corrective action" and its box "Open a corrective action".
  5. The stage strip comes up across the top, nothing lit yet.
- callouts:
  - [Automation] "Automations, written into the move" on "Open the FDA 30-day report" and the dashed boxes after it ("File it under the complaint", "Open the FDA 5-day report"), under the move "Reportability decided"
  - [Agent at work] "An agent may do this step" on "Read the complaint", the Triage box's task, marked AI
  - [Person decides] "A signed decision: always a person" on "Review the complaint for closing", the Closing box's decision, marked D
- narration: "Here's the same job in Schooner. Complaint handling is a workflow you can read: the states a complaint moves through... and the moves between them. What's different is the moves. Each one can carry its own automations, written right here in plain words: send the next step to whoever should do it, open the records it needs, set its deadline. Some steps go to an agent. The signed decisions are always a person's."
- backed by: packs/medical-device/workflows/md-complaint.toml (states triage, reportability, investigation, reporting, closing, closed; each `[[edge.do]]` is an automation with its own title: five of its eight moves, counting the start, carry them; "Reports filed", "Close" and "Decide reportability again" carry none; each task and gate has a `role` and a `due`; the reports' `due = "{{record.received + 30d}}"`); the triage task's skill complaint-triage (an agent may do it: the diagram's AI mark, practicehub/web/server.py `_agent_work`); reportability `persons_only = true`; closing a signed gate (`signer = "person"`: the diagram's D, "decision (signed)" in its legend); docs/workflows.md "States and edges" (states hold work, edges carry automations); the page and its diagram: practicehub/web/server.py `page_workflow`, `_workflow_graph`.

## Scene 3: Received

- sign in as: kayla (Kayla Doucet, Quality engineer): the switch from Omar is a cut
- page: Start work > Complaint: the create form (/records/Complaint/new)
- shots:
  1. The empty form, "Create a complaint": "A complaint about a device: triaged, decided for reporting, investigated and closed. It starts as triage." The stage strip lights Received.
  2. She types the summary, at speed: "SpiroLite handle overheated on its charger; therapist's fingers burned". The rest is filled in a cut: Device "SpiroLite (SL-100)"; Received on, today; Source "Clinician"; Reporter "Respiratory therapist, Valley Respiratory Clinic"; Lot number "SL-2610-001"; What happened "Left on its charger overnight. In the morning the handle was hot, and the therapist's fingers blistered when she picked it up. First aid at the clinic." Hold on "Received on" and the line under it: "the day anyone at the company first heard of it: the regulators' clocks start here".
  3. Scroll to the foot of the form (What happened and Create are below the first screen) and click "Create".
  4. The complaint's page, CMP-3. Its status line: "TRIAGE", "at Read the complaint", "Waiting for Complaint intake", "Due in 23h". The stage strip lights Triage.
- callouts:
  - [Rule] "The day received starts the clocks" on the "Received on" field and the line under it
  - [Automation] "Create starts its workflow" on the new complaint's status line ("at Read the complaint", "Waiting for Complaint intake")
- narration: "Kayla, in quality, takes the call, and writes down what she was told. She clicks Create... and from here, nobody has to pass this complaint along. Its workflow is already running."
- backed by: packs/medical-device/types/Complaint.toml (received: "the regulators' clocks start here"; its `workflow = { id = "md-complaint", ... }`); md-complaint.toml `[start]` to = "triage", label "Received" (a new complaint starts at triage, with "Read the complaint" routed to complaint-intake, the complaint agent's role, `due = "1d"`); the status line: practicehub/web/record_work.py `record_work`. Seen on the walk: out/v3/overview/pages/03-complaint-created.txt.

## Scene 4: Triage: the agent reads it first

- sign in as: kayla, then omar: the switch is a cut
- page: the complaint's page (/CMP-3) after the complaint agent has worked it (the recording is cut while the real agent runs); then Omar's Your work (/)
- shots:
  1. The stage strip keeps Triage lit. The complaint's page, as Kayla: the block "After “Triaged”", with the agent's violet mark, "Complaint agent", the time it ran, "1 automation ran", and under it "Write what triage read: ✓ done". (The page's own status line already reads "REPORTABILITY": the agent's answer moved it on.)
  2. Details, in the same frame, four rows together: Category, Harm, Malfunction "Yes", May be reportable "Yes". The values are the model's (the stand-in gave Injury and Minor). The row under them, Triage, is the agent's own words: not held on, not read aloud.
  3. Cut to Omar's Your work, scrolled to Notices (1): "CMP-3", "Complaint agent did 'Read the complaint' (medium risk): take a look". Under it, "Agents you sponsor": "You answer for what they do, and you can switch them off from their page.", "Complaint agent". (Ready for you, with the complaint's row for scene 5, is in the same frame above.)
- callouts:
  - [Agent at work] "The agent read it and sorted it" on the "After “Triaged”" block
  - [Rule] "It says “may be reportable”, never “is”" on the "May be reportable" row (its label goes below the row, over the Triage note: above it, it covers Category, Harm and Malfunction)
  - [Automation] "Its sponsor is told" on the notice row "Complaint agent did 'Read the complaint' (medium risk): take a look"
- narration: "First stop, triage... and the first reader is an agent. The complaint agent reads what Kayla wrote. It sorts out the harm and the malfunction, and flags that this may need reporting. It can't say that it does: that isn't its call, and Schooner would refuse the answer. And because the step carries some risk, the person who answers for the agent, Omar, is told to take a look."
- backed by: md-complaint.toml triage state (task "Read the complaint", skill complaint-triage, risk medium; edge "Triaged", `write-triage` "Write what triage read": category, injury, malfunction, may_be_reportable, triage_note); packs/medical-device/skills/complaint-triage.toml (write "may be reportable", never "is reportable"); packs/medical-device/pack.py `guard_triage` (refuses "is reportable", "no report needed", "we decided"; harm is never none when someone was hurt), stated in tests/test_medical_device.py `test_triage_reads_harm_as_the_complaint_tells_it_and_decides_nothing`; practicehub/agents/runner.py `AgentRunner.handle` (a refused answer is asked again once, then the work goes to people); every agent has a sponsor (practicehub/hub.py `Hub._create_member`), the complaint agent's is omar (packs/medical-device/pack.toml member complaint-agent); the sponsor's notice for a medium-risk step: practicehub/engine.py `Engine._finish` ("… did '…' (medium risk): take a look"); the History's lines: practicehub/journey.py. Seen on the walk: pages/04, 05 and 06.

## Scene 5: Reportability: a person decides, and signs

- sign in as: omar
- page: Your work (/), then the complaint (CMP-3) > "Decide reportability…"
- shots:
  1. The stage strip lights Reportability. Omar's Your work, Ready for you: the complaint's row, the fourth of eleven (the demo's own work is above and below it): "CMP-3", "Complaint handling", "Due in 1d", "a person must do this", "Complaint SpiroLite handle overheated on its charger; therapist's fingers burned · SpiroLite", "Regulatory affairs", "Waiting for Regulatory affairs".
  2. Open it and click "Decide reportability…": the dialog, "from REPORTABILITY to INVESTIGATION", "This is the step “Decide whether it is reportable”". Lower third, up while the dialog is open: "Fictional complaint. Illustrative decision."
  3. Report to the FDA: he clicks "30-day report (803.50)". Report to Health Canada: he clicks "30-day report (could cause one if it recurred)". Why, typed at speed: "The handle overheated on charge and burned a user. It could cause a serious injury if it happened again."
  4. Who does “Investigate the complaint” (Complaint handling): "Kayla Doucet", picked in a cut. Under it: "It goes to this person, not to everyone who holds Complaint handler."
  5. "Moving it is your electronic signature: “Reportability decided”, over this complaint as it is now." The tick "I have read it, and I sign it “Reportability decided”" is set in a cut; he types his passphrase in "Your passphrase, to sign", and clicks "Decide reportability". The lower third comes down as the dialog closes.
- callouts:
  - [Automation] "Already in his list, due date set" on the complaint's row in Ready for you ("CMP-3", "a person must do this")
  - [Person decides] "Omar decides, for each regulator" on the two choices, "Report to the FDA" and "Report to Health Canada"
  - [Rule] "Work goes to a named person" on "Who does “Investigate the complaint”" and its picker
  - [Person decides] "His signature, with his passphrase" on the signature box ("Moving it is your electronic signature", "Your passphrase, to sign")
- narration: "By the time Omar looks, the next step is already in his list, with its due date. He's regulatory affairs, so this decision is his... and Schooner doesn't offer it to an agent at all. He decides for each regulator, says why, and picks who'll investigate: a named person, not a queue. Then he signs, with his passphrase."
- backed by: md-complaint.toml reportability state (work `decide`: role regulatory-affairs, `persons_only = true`, `due = "2d"`, `escalate_to = "management"`; fields us_report, ca_report, reportability_reason; edge "Reportability decided"); packs/medical-device/types/Complaint.toml (us_report "fda-30", ca_report "hc-30"; the transition "Decide reportability": `asks`, `requires`, `sign = "Reportability decided"`, `stamp`; `[[signature]]` roles regulatory-affairs); Omar is the one person who holds regulatory-affairs (pack.toml `[[members]]`), so "Waiting for Regulatory affairs" is his list; the badge counts whole days left, so a two-day step reads "Due in 1d" (practicehub/web/server.py `_urgency`); the "Who does …" picker: practicehub/engine.py `Engine.assignable` and practicehub/web/server.py `_assign_selects` ("It goes to this person, not to everyone who holds …"); the signature: server.py `_sign_prompt` and `_confirm_signer` (every signature asks for the passphrase again; agents never sign); practicehub/track.py `append(signed=…)`; tests/test_medical_device.py `test_a_complaint_is_read_by_the_agent_and_its_reportability_is_a_persons_signed_decision`. Seen on the walk: pages/06, 07, 08.

## Scene 6: What one signature sets off

- sign in as: omar
- page: the complaint's page (/CMP-3), at Investigation; then its FDA report (AER-3)
- shots:
  1. The stage strip lights Investigation. The block "After “Reportability decided”": "Omar Haddad", the time, "4 automations ran, 2 records started".
  2. In it, each line as it is named: "Open the FDA 30-day report: ✓ done", and under it the record, "FDA 30-day report, due …" (thirty days from the day received), "DRAFTING", "waiting for someone in Complaint intake", "Urgent"; "File it under the complaint: ✓ done"; "Open the Health Canada 30-day report: ✓ done", and under it "Health Canada 30-day report, due …"; "File it under the complaint: ✓ done".
  3. The status line at the top: "INVESTIGATION", "at Investigate the complaint", "Kayla Doucet given, not yet taken", "Due in 29d".
  4. Click the FDA report in the block: AER-3, "DRAFTING", "at Draft the report", "Waiting for Complaint intake", "Urgent", "Due in 23h"; at the side, "Started by “Reportability decided” on SpiroLite handle overheated on its charger; therapist's fingers burned".
- callouts:
  - [Automation] "Schooner opened both reports" on the two lines "Open the FDA 30-day report: ✓ done" and "Open the Health Canada 30-day report: ✓ done"
  - [Automation] "Due 30 days from the day received" on the two records' titles, "FDA 30-day report, due" and "Health Canada 30-day report, due", each with its date
  - [Automation] "The investigation went to Kayla" on the status line ("at Investigate the complaint", "Kayla Doucet given, not yet taken")
  - [Automation] "The draft went to the agent" on the report's status line ("at Draft the report", "Waiting for Complaint intake")
- narration: "Now watch what that one signature sets off. Schooner opens a report for each regulator he named. It works out each deadline from the day the complaint came in. It sends the investigation to Kayla. And it hands both reports to the agent to draft. Nobody forwarded anything. Nobody opened a calendar."
- backed by: md-complaint.toml edge "Reportability decided" (`open-fda-30` and `open-hc-30`: `record.create` of an AdverseEventReport, `aware_on = "{{record.received}}"`, `due = "{{record.received + 30d}}"`; `link-fda-30` and `link-hc-30`, "File it under the complaint"; to = investigation, whose work `investigate` goes to the person picked in scene 5: practicehub/engine.py `Engine._route`); packs/medical-device/types/AdverseEventReport.toml (its `workflow`, and the check that a 30-day report is due no more than 30 days after the company became aware); packs/medical-device/workflows/md-adverse-event.toml `[start]` to = "drafting", work `draft` (role complaint-intake, the complaint agent's; skill mdr-draft; priority urgent; `due = "1d"`); the block: practicehub/activity.py `Hub.record_activity`, practicehub/web/record_work.py `_activity_html`. Seen on the walk: pages/09, 10, 11.

## Scene 7: Investigation

- sign in as: kayla: the switch from Omar is a cut
- page: Your work (/), then the complaint (CMP-3) > "Done…"
- shots:
  1. Kayla's Your work, Ready for you: the complaint's row: "CMP-3", "Complaint handling", "Due in 29d", "a person must do this", "Complaint handler", "Kayla Doucet given, not yet taken".
  2. Open it: "INVESTIGATION", "at Investigate the complaint". Under "Do it", click "Done…": the dialog "Done", "Investigate the complaint".
  3. The form is filled in a cut (it is shown empty, then filled): What was done and found; Root cause; Reply to the complainant. On camera she turns on the switch "Corrective action needed".
  4. She clicks "Done". The complaint's page: "REPORTING", "at Wait until every report is filed". At the top of its work, the two reports it waits for, each "Drafting", "Draft the report with Complaint intake"; under them the block "After “Investigated”", "Kayla Doucet", "2 automations ran": "Write the investigation: ✓ done", "Wait for its reports: ✓ done". The stage strip lights Reporting.
- callouts:
  - [Person decides] "Kayla records the finding and the cause" on the dialog's form ("What was done and found", "Root cause")
  - [Automation] "It waits for its reports by itself" on the status line "at Wait until every report is filed" and the two reports listed under it
- narration: "Kayla finds the investigation waiting in her work. She records what she did, what she found, the root cause... and that a corrective action's needed. When she's done, the complaint doesn't close. It waits... because its reports aren't filed yet. Nobody had to tell it that."
- backed by: md-complaint.toml investigation state (work `investigate`: role complaint-handler, `persons_only = true`, `due = "30d"`, `escalate_to = "regulatory-affairs"`; fields "What was done and found", "Root cause", "Corrective action needed", "Reply to the complainant"); edge "Investigated" (`write-investigation` "Write the investigation"; `to-reporting` "Wait for its reports" when the complaint has reports); Complaint.toml (the move stamps investigated_by and investigated_on); reporting state, work `reports-filed` ("Wait until every report is filed": a wait, `for_each = "{{record.reports}}"`, until each is filed or withdrawn; its role, regulatory-affairs, gets a notice of what it waits for); the "Done…" dialog: practicehub/web/server.py `page_answer`; the list of what it waits for: practicehub/web/passes.py `_wait_records_html`. Seen on the walk: pages/12 to 16.

## Scene 8: Reporting: the agent drafts, a person files

- sign in as: omar: the switch from Kayla is a cut
- page: the FDA 30-day report (AER-3) after the agent has drafted both reports (the recording is cut while the real agent runs); then the complaint (CMP-3)
- shots:
  1. The report at Review, under its title "FDA 30-day report, due …": "REVIEW", "at Review the draft report", "Waiting for Regulatory affairs", "Urgent", "Due in 28d". The block "After “Drafted”", "Complaint agent", "1 automation ran": "Write the draft: ✓ done".
  2. Down to "Not yet known" (past the draft's rows: Event description, Patient outcome, Device problem, Manufacturer's evaluation: the agent's words, not held on); then back to the top.
  3. The title's date and the badge together: the report is due in thirty days, its review "Due in 28d". (No hover: the badge's tooltip is the due time in UTC.) Held while the late rule is said: no frame shows who is told.
  4. A cut to the "Ready to file…" dialog, its picker "Who does “File the report and record it”" already set to "Omar Haddad": "Deciding is your electronic signature: “I reviewed this report: it is accurate and complete as far as is known, and ready to file”". He types his passphrase and clicks "Ready to file: sign and decide".
  5. A cut to the "Record the filing" dialog. Lower third: "Demonstration. Nothing is sent to a regulator." The dialog: "The hub sends nothing to a regulator. Sign only once the report was filed (eMDR, or Health Canada's form) and acknowledged: you are recording the date it was filed and the regulator's acknowledgement."
  6. Filed on, today (a cut); Regulator's acknowledgement, typed: "DEMO-0001: fictional". The lower third comes down; the tick "I have read it, and I sign it “Filed with the regulator”" is set in a cut; he types his passphrase and clicks "Record the filing".
  7. A cut to the complaint's page, still "REPORTING", "at Wait until every report is filed": "FDA 30-day report, due … Filed" above "Health Canada 30-day report, due … Review", "Review the draft report with Regulatory affairs". Held about 3 s. (The Health Canada report goes the same way off camera, before scene 9.)
- callouts:
  - [Agent at work] "The agent drafted it from the record" on the "After “Drafted”" block
  - [Agent at work] "What it doesn't know, it lists" on the "Not yet known" row
  - [Automation] "Review due two days before the deadline" on the status line's "Due in 28d", beside the title "FDA 30-day report, due …"
  - [Person decides] "Signed ready to file" on the dialog's signature line, "Deciding is your electronic signature" (not on the button under it: the label would cover the passphrase box)
  - [Rule] "Schooner sends nothing to a regulator" on the dialog's words "The hub sends nothing to a regulator."
  - [Person decides] "The filing is signed too" on the signature box: "I have read it, and I sign it “Filed with the regulator”"
  - [Automation] "It waits for the last report" on the complaint's list of what it waits for (FDA Filed, Health Canada in Review)
- narration: "The agent has drafted each report from the record. Where it doesn't know something, it says so, and says who might. Omar reviews the draft. That's due two days before the regulator's deadline, to leave time to file... and if it sat, management would hear about it. He's satisfied, so he signs it ready to file, with his passphrase. Schooner sends nothing to a regulator. Omar files the report himself, then comes back to record the date and the regulator's acknowledgement... and signs that the filing happened. Then the same again for Health Canada."
- backed by: packs/medical-device/workflows/md-adverse-event.toml (work `draft` by the agent; edge "Drafted", `write-draft` "Write the draft"; `check-draft` "Review the draft report": a signed gate, role regulatory-affairs, `signer = "person"`, `due = "{{record.due}} - 2d"`, `escalate_to = "management"`, meaning as shown; edge "Ready to file", `note-approved` "Note the review"; work `file` "File the report and record it": `persons_only = true`, `due = "{{record.due}}"`, `escalate_to = "management"`; edge "Record the filing"); a date is due at the end of that day, moved by the duration (docs/workflows.md "Timing"; practicehub/workflows.py `due_from`); packs/medical-device/skills/mdr-draft.toml ("never invent ... goes in missing, with who may know it"; `missing`, "Not yet known", is a required answer); pack.py `guard_draft` (a draft never says it was filed or signed); packs/medical-device/types/AdverseEventReport.toml transition "Record the filing" (`sign = "Filed with the regulator"`, asks and requires the date and the acknowledgement, the confirm text, the date not in the future; a report filed late says why; Filed is final); packs/medical-device/pack.toml lines 25-26 ("The hub sends nothing to a regulator: a person files the report"); late work: practicehub/engine.py `Engine._tick`, and the device's page says it of each open step ("late: Management is told", practicehub/web/work_panel.py `_step_facts`); tests/test_medical_device.py `test_a_report_is_drafted_by_the_agent_reviewed_and_filed_by_people_and_one_filed_late_says_why`. Seen on the walk: pages/17 to 31.

## Scene 9: Closing

- sign in as: kayla, then omar: each switch is a cut
- page: the complaint's page (/CMP-3), at Closing
- shots:
  1. Before the scene, off camera: Omar signs the Health Canada report ready to file and records its filing ("DEMO-0002: fictional"). The stage strip lights Closing. The complaint's page, as Kayla: "CLOSING", "at Review the complaint for closing", "Waiting for Quality manager", "Due in 7d". Under it, the block "After “Reports filed”", with the automation's mark and "Moved on by itself": "“Wait until every report is filed” was over when Health Canada 30-day report, due … moved to Filed, by Omar Haddad."
  2. She opens "What you may not do here, and why": "Close: you did 'Investigate the complaint': whoever did it does not also do this".
  3. Cut to Omar, the same page: under "Decide", "Close…", "Close, with a corrective action…" and "Decide reportability again…". He clicks "Close, with a corrective action…". The dialog: "What follows", "Open a corrective action", "File it under the complaint", "Move to Closed"; a comment, typed at speed: "The cause is found and is not yet being corrected."; "Deciding is your electronic signature: “I reviewed this complaint's record and it is complete: closed, with a corrective action opened”". He types his passphrase and clicks "Close, with a corrective action: sign and decide".
  4. The complaint reads "CLOSED". The block "After “Close, with a corrective action”", "Omar Haddad", "2 automations ran, 1 record started": "Open a corrective action: ✓ done", and under it the new record, "Corrective action: From complaint: SpiroLite handle overheated on its charger; therapist's fingers burned", "OPEN", "waiting for someone in Quality manager", "Due in 4d"; "File it under the complaint: ✓ done". The stage strip lights Closed, every chip ticked.
- callouts:
  - [Automation] "Last report filed: it moved by itself" on the block "After “Reports filed”" ("Moved on by itself", "“Wait until every report is filed” was over when Health Canada 30-day report, due … moved to Filed, by Omar Haddad")
  - [Rule] "Never closed by whoever investigated" on the line "Close: you did 'Investigate the complaint': whoever did it does not also do this"
  - [Person decides] "Omar reviews the record, and signs" on the dialog's signature line ("Deciding is your electronic signature")
  - [Automation] "Schooner opened the corrective action" on "Open a corrective action: ✓ done" and the record under it
- narration: "With the last report filed, the complaint moves to closing by itself. Closing is a signed review, and it can't be Kayla's: she investigated. So it comes to Omar. He reads the record, and closes it with a corrective action... and Schooner opens that action, tied back to this complaint."
- backed by: md-complaint.toml edge "Reports filed" (reporting to closing, taken when the wait ends); the wait ends in the write that files the last report, with no tick and no agents' pass: practicehub/engine.py `Engine.on_record` calls `recheck_waits` for the record that changed, and `_check_wait` ends it (on the walk's track the wait's end is caused by Omar's filing move, in the same second: out/v3/overview/counts.json "wait"), and the block under the status line says so: practicehub/web/record_work.py `_set_off_html` (the wait in its own words, and what ended it: the record that changed, how, and who changed it); closing state, work `close-review` (a signed gate: role quality-manager, `signer = "person"`, `not_by = ["investigate"]`, `due = "7d"`, `escalate_to = "management"`, `meanings` "close-with-capa" as shown); Omar and Kayla both hold quality-manager (packs/medical-device/pack.toml `[[members]]`), and Kayla is kept off it, so it is Omar's to take (the page says "Waiting for Quality manager"); the "may not" lines: practicehub/hub.py `Hub.not_by_refusal`, practicehub/web/record_work.py; edge "Close, with a corrective action" (`open-capa`: `record.create` of a CAPA, its problem written from the complaint's own description, investigation and root cause, `source` the complaint; `link-capa` "File it under the complaint"); the CAPA's first step and its due date are its own workflow's (modules/qms/workflows/qms-capa.toml: "Investigate the root cause and plan the action", role quality-manager, `due = "5d"`); tests/test_medical_device.py `test_a_complaint_closed_with_a_corrective_action_opens_one_raised_from_it`. Seen on the walk: pages/31 to 41.

## Scene 10: The record wrote itself

- sign in as: omar
- page: the complaint's page (/CMP-3), its History tab; then Settings > Track (/track); then Settings > Process analytics (/settings/analytics)
- shots:
  1. The stage strip stays up, every chip ticked. The complaint's History, scrolled past the fields to its own stage rail: "TRIAGE › REPORTABILITY › INVESTIGATION › REPORTING › CLOSING › CLOSED", and the legend of its marks: a person, an agent, a service, automation.
  2. Down the stages, a screen at a time: Triage ("created by Kayla Doucet"; "Complaint agent · Read the complaint · done"; the move "Triaged"); Reportability ("Omar Haddad · Decide whether it is reportable"; "signed 'Reportability decided' by Omar Haddad"; "Then, by automation: Reportability decided", both reports opened, each now "FILED"); Investigation ("Kayla Doucet · Investigate the complaint · done"; the move "Investigated"); Reporting ("Wait until every report is filed: over"; "Reports filed → CLOSING", with the automation's mark); Closing ("Review the complaint for closing · decided: “Close, with a corrective action”, signed", "Omar Haddad"); Closed. The fold "5 fields filled in" stays closed.
  3. The stage strip comes down. The track: the banner "The track verifies: … events, each chained to the one before, every signature valid."
  4. Process analytics, Last 30 days, scrolled to Complaint handling: Started 3, Finished 1, Still open 2, Time to finish; the line "Most time is spent waiting for ‘…’ to be taken"; the Steps table, with its Overdue and Escalations columns (all 0: this walk was done in minutes).
- callouts:
  - [Automation] "Written as it happened: nobody kept this" on the History's stages, from "created by Kayla Doucet" down (the whole of "How it got here")
  - [Rule] "Each event chained to the one before" on the banner "The track verifies"
  - [Automation] "Where work waits, and what ran late" on the "Complaint handling" section: its line "Most time is spent waiting for", and the Steps table's "Overdue" column
- narration: "And the record of all this? Nobody wrote it. Every move, every answer the agent gave, every signature went onto the audit trail as it happened... each entry chained to the one before, so a change after the fact shows. And because the work lives in the workflow, you can see where it waits... and what ran late."
- backed by: practicehub/track.py (`append`: each event's hash covers the one before; `verify` checks the chain, the seals, the signatures and the anchors); the walk's own track: out/v3/overview/track-walk.txt (the agent's answers are `item.completed` by complaint-agent, the signatures `record.signed` and `gate.decided`); the record's History: practicehub/journey.py `Hub.record_journey`; the banner: practicehub/web/server.py `page_track`; practicehub/web/analytics_pages.py and practicehub/analytics.py (Still open, the step that takes longest, the Steps table's Overdue and Escalations; "Deadlines missed" shows only for a workflow that sets a deadline of its own, as Adverse event report does). Seen on the walk: pages/42, 48, 49.

## Scene 11: Who did what

- sign in as: none (a story card)
- page: a story card (recap)
- shots:
  1. Recap card. Title: "One complaint, start to finish". Three columns build in turn. People: "1 investigation", "4 decisions", "6 signatures". The agent: "1 reading", "2 drafts". The hub: "Routed 11 steps", "Set 11 deadlines", "Opened 3 records", "Wrote the audit trail".
  2. The line under them: "Nobody chased anything."
- callouts:
- narration: "So, who did what? Two people did the work that was theirs: Kayla investigated, and Omar decided and signed. An agent did the reading and the drafting. And Schooner did the rest: it routed every step, opened every record that followed, set every deadline... and wrote it all down. None of that was bolted on. It's how the workflow works."
- backed by: counted from the walk's own track and work items by out/v3/overview/count.py (out/v3/overview/counts.json; walk.md says how). 1 investigation: Kayla's, the one step of hers (`item.completed`, step investigate). 4 decisions: the steps where a person chose the record's way, the reportability decision and the three signed gates (two drafts ready to file, the close), all Omar's. 6 signatures: the track's events that carry one (`record.signed` 3: reportability decided, filed with the regulator twice; `gate.decided` 3), all Omar's; Kayla wrote the complaint down and investigated, and signed nothing. 1 reading and 2 drafts: `item.completed` by complaint-agent. 11 steps routed: `step.activated`, ten done in the walk (the agent's 3, Omar's 6, Kayla's 1) and the corrective action's first step, left waiting. 11 deadlines: the due time on each of those steps; the two filings' are the regulators' thirty days, the two reviews' two days before. 3 records opened: `record.created` by a workflow (AER-3, AER-4, CAPA-2); the complaint itself was Kayla's. The automations are the `[[edge.do]]` entries of md-complaint.toml and md-adverse-event.toml, part of the workflow's own definition (docs/workflows.md): 13 ran, as the pages' "After …" blocks list them. The walk wrote 125 events to the track, not counting pages viewed.

## Scene 12: One core, packs and modules

- sign in as: omar
- page: Settings > Practice (/settings/practice), scrolled to its foot; then Modules (/modules)
- shots:
  1. The Practice page, scrolled down past its settings to "Who the practice is": Kind "medical device", Pack "medical-device, version 2", Jurisdiction "Nova Scotia, Canada", Data stays in "Canada"; under it "Its modules, and why each is here": Document control (dms), Quality (qms), Inventory, Product lifecycle (plm).
  2. The Modules page: those four "installed, running"; Relationships and Wiki offered, "Review and install". Lower third: "You validate it for your own use." (On the Practice page, at its foot, the lower third would sit over the pack's rows.) The lower third comes down as the card comes up.
  3. A closing line on a card over the page: "The same core runs an accounting office."
- callouts:
  - [Rule] "One pack: the kind of business" on "Who the practice is"
  - [Rule] "Modules add the parts it needs" on the Modules page's table (four installed, running)
- narration: "And none of this was built for one company. Under it is one core. A pack makes it a kind of business: this one's a medical device maker, written to ISO 13485 [I-S-O thirteen four eighty-five] and 21 CFR 820 [twenty-one C-F-R eight-twenty]. Modules add what it needs. And the same core runs an accounting office."
- backed by: packs/medical-device/pack.toml ([practice] kind, requires = dms, qms, inventory, plm; lines 1-5: written to ISO 13485:2016 and 21 CFR 820; nothing here is regulatory advice); modules/*/module.toml; the Practice page (practicehub/web/server.py `page_practice`) and the Modules page (practicehub/web/records_pages.py `page_modules`); packs/accounting-office/pack.toml lines 6-8; docs/packs.md. Seen on the walk: pages/50, 51.

## Scene 13: Close

- sign in as: none (end card)
- page: a story card (close)
- shots:
  1. End card: "Schooner" / "Agents prepare. People decide. Schooner does the rest." Under it: [CTA line: owner supplies; blank until then]
- callouts:
- narration: "Schooner. Agents prepare. People decide... Schooner does the rest."
- backed by: the series' close; no new claim.

## UI gaps

- The due badge counts whole days left, rounded down, so every step reads a day short from the moment it opens: "Due in 1d" for the two-day decision (scene 5), "Due in 29d" for the thirty-day investigation, "Due in 6d" for the seven-day closing review, "Due in 23h" for a one-day step. Its tooltip is the due time in UTC ("due 2026-12-29T03:59:00Z" is the end of 28 December in Halifax), so it is not hovered. The narration says "its due date", not the number of days.
- Your work's Work column names the workflow ("Complaint handling", "Adverse event report"), not the step; the step's name ("Review the draft report") shows in the Urgent band and on the record's page. Rows and Urgent cards also carry the demo's own open work: CMP-3 is the fourth row of Ready for you, and AER-3 and AER-4 the third and fourth Urgent cards.
- While the agent's step waits, pages name its role, not the agent: "Waiting for Complaint intake" (status line), "waiting for someone in Complaint intake" (the block). The callout's label says it is the agent's.
- Work that a person's move sets going is given to the person they pick ("Kayla Doucet given, not yet taken"). Work set going by the agent's answer, by the wait ending or by a record the hub opened waits for its role: "Waiting for Regulatory affairs", "Waiting for Quality manager". The investigation's "Done" dialog does not ask who reviews the complaint for closing. In this demo the decision, the draft reviews and the closing review each have one person who may take them, Omar, so "it comes to Omar" holds; the corrective action's first step is in both quality managers' lists.
- At Closing the complaint's page has no block for the move "Reports filed": its latest block is still "After “Investigated”". The move the hub made shows in History ("Reports filed → CLOSING", the automation's mark). A filed report's page has no block for "Record the filing" either, and does not say the complaint moved on.
- Kayla's "What you may not do here, and why" names "Close" and "Decide reportability again", not "Close, with a corrective action"; the View workflow map labels the move taken "Close" too. The History names it in full.
- The History, Signatures, Linked and Work tabs each show the record's whole Details table first: on the closed complaint the History's stage rail starts about a screen down. The camera scrolls to it.
- History's fold "5 fields filled in" shows stored values ("Report to the FDA: fda-30"): it stays closed. The track's rows are the hub's events in its own terms ("Action ran", "Step skipped", "Gate decided signed"), and an agent's whole answer is among them ("Output: Narrative …"): scene 10 holds on the banner. Opened a second time, the banner adds a sentence ("This view checked the events after …").
- The workflow diagram (scene 2) writes a condition as "only when us report is fda 30 and not fda report" and shows a step's due time only as a hover tooltip ("due in 2 days"), so nothing in frame says "set its deadline". Its Closed box reads "No work here: it waits" beside "ends here".
- The agent's draft is all free text (Event description, Patient outcome, Device problem, Manufacturer's evaluation, Not yet known): scene 8 passes over it and boxes the row's name. Nothing in the hub checks that "Not yet known" lists anything; the skill tells the agent to, and the field must be answered.
- Neither a report's page nor Your work says who is told when work is late. The device's page does, on each open step ("late: Management is told"): scene 8 says it without a frame for it.
- Process analytics shows "Deadlines missed" only for a workflow with a deadline of its own (Adverse event report: "0 of 4"), not for Complaint handling. A walk done in minutes shows times in minutes and nothing overdue, and its "Most time is spent waiting for ‘…’" line names a different step from take to take: scene 10 boxes the section, not its words.
- A dialog reads "Loading…" for about a second after its button is clicked. "Who the practice is" is at the foot of a long Practice page.

## Open questions

- Length. The floor is the narration at 2.5 words a second (pipeline MAX_WPS): 319.6 s for these 13 scenes, of which the three cards are 36.4 s, 26.4 s and 6.4 s. The cards can't be tightened by their pauses below that floor without a pipeline change. The walk's scenes are held to their sentences: each dialog's picker and tick are in a cut, and the two report dialogs open in a cut.
- Scene 8 says the late rule ("if it sat, management would hear about it") over the review's due date: no page in frame says who is told when work is late (the device's page does, "late: Management is told"; it was cut for length).
- When the agent drafts. The walk runs the agent after the investigation, so each draft's evaluation reads it and Omar signs a draft that is current. A hub that runs its agents all the time drafts within the minute, before the investigation: reviewed after it, that draft is out of date, and Omar would send it back ("Send back…") or file it as it stood. The script does not show that loop.
- The recap card counts the corrective action's first step among the eleven routed (it is the one step not done in the walk). Without it the card reads "Routed 10 steps" and "Set 10 deadlines".
