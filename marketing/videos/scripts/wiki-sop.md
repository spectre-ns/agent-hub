# From how we do it to how we must do it: a wiki page becomes a procedure

- slug: wiki-sop
- length: 328 s (the clean rehearsal of 2026-11-30: 323 s planned, 328.1 s on screen; narration at about 150 words a minute)
- pack: ironbound
- audience: operations and quality leads at a small maker who keep their how-tos in a wiki and their procedures in document control
- promise: the how-to in the wiki and the procedure made from it are one job in one place: one move files a fixed copy of the page in document control, and one signature publishes it and asks its readers, while people only decide and sign.
- story: STORY.md, video 7, its second half (its first is scripts/wiki.md). The walk is the wiki page Line clearance (WIKI-5), checked and current, made a controlled document (wiki-sop-file: Filed in document control); that document, SOP-240, through document control (dms-review) from Draft to In review to Approved; and its reading (dms-training) from To read to Read and understood.
- before recording: a fresh ironbound demo of its own (`init --pack ironbound --demo`). Set every person's passphrase: Omar Haddad signs in scene 7, Ken Boudreau in scene 9. Off camera, before scene 2, the first half's moves are made as its walk made them, so the page is checked and current: Ken asks the wiki agent on the page (it answers on the real model), flags the page to Omar and adds the torque driver to step 2; Omar confirms it is current, and signs. The recorder's browser does not open a PDF: scenes 5, 7 and 9 show the filed PDF as an inset (a picture of the file that take filed), and the file is fetched as Ines (scene 5), as Omar (scene 7) and as Ken (scene 9) in a cut, so that the History's "Who viewed it" lists all three in scene 10. The browser's address bar stays out of frame; switching person is a cut. The stage strips: Filed in document control, Draft, In review, Approved; then To read, Read and understood.

## Scene 1: The problem

- sign in as: none (a story card)
- page: a story card (problem)
- shots:
  1. Problem card. Title: "It's in the wiki." Four lines build as they are named: "A wiki page isn't a procedure." "Nobody approved it. Nobody has checked it in months." "So someone retypes it into a template." "Now there are two versions."
  2. The foot line comes up under them: "One that people read. One that was approved. Which one is true?"
- callouts:
- narration: "An auditor asks how your line is cleared between lots. Everyone knows where that's written: the wiki. But a wiki page isn't a procedure. Nobody approved it... and nobody's checked it in months. So someone retypes it into a template, and gets it signed. Now there are two versions... and the one people read isn't the one that was approved. Which one is true?"
- backed by:
  - the how-to is the walk's own page, Line clearance, "how the line does things day to day, written together": packs/medical-device/pack.py `_wiki()`
  - a wiki page isn't a procedure: modules/wiki/module.toml lines 4-5 ("Nothing in the wiki is controlled: a procedure that must be approved, released and signed is a controlled document")
  - the auditor, the template and the two versions are the series' framing of work done by hand; no product claim

## Scene 2: The same job, in one place

- sign in as: ken (Ken Boudreau, Production lead)
- page: Views → Wiki (/views/wiki-home), then Line clearance in its tree (/WIKI-5)
- shots:
  1. The Wiki view: "Spaces and pages": Company handbook; under it How we work, with Line clearance under that; Onboarding; Reporting a complaint; each Published.
  2. The cursor goes to the sidebar, where "Controlled documents" sits above "Wiki pages".
  3. Click Line clearance in the tree. The page opens: Line clearance, WIKI-5, PUBLISHED; Owner Omar Haddad; Last checked, today's date; version 5; 1 signature; step 2 with the torque driver.
  4. The stage strip comes up across the top, nothing lit: Filed in document control, Draft, In review, Approved.
- callouts:
- narration: "Here's the same job in Schooner. The wiki and document control live in one place... so a page is never retyped to be controlled. A workflow carries it across."
- backed by:
  - one hub: packs/ironbound/pack.toml (`base = "medical-device"`, which builds on dms; `modules = ["wiki", "wiki-sop"]`); the sidebar's Controlled documents and Wiki pages are the modules' `shortcuts` (modules/dms/module.toml, modules/wiki/module.toml)
  - never retyped: modules/wiki-sop/module.toml lines 1-4 (a fixed copy of the page, a PDF, is filed in document control as a new draft); modules/wiki-sop/pack.py `file_page`
  - a workflow carries it: modules/wiki-sop/workflows/wiki-sop-file.toml; modules/dms/workflows/dms-review.toml; modules/dms/workflows/dms-training.toml
  - the page as it stands, checked and signed: the first half's moves, made before the scene (scripts/wiki.md, scenes 3 to 7)

## Scene 3: The map

- sign in as: none (a story card)
- page: a story card (map)
- shots:
  1. Map card. Title: "From wiki page to controlled procedure". Three stages build left to right, one per sentence, each marked with who acts: "Make a controlled document" (the hub: files a fixed copy as a draft); "Control a document" (a person: a controller approves, and signs); "Read a controlled document" (a person: each reader signs).
  2. On "Everything in between", the line under the stages comes up: "Schooner routes each step to a named person, files the copy, sets the dates and asks the readers."
- callouts:
- narration: "One move files a fixed copy of the page in document control. That copy is approved like any procedure. And everyone who must read it signs that they have. Everything in between... Schooner does."
- backed by:
  - the three workflows: modules/wiki-sop/workflows/wiki-sop-file.toml (filed); modules/dms/workflows/dms-review.toml (draft, in-review, approved); modules/dms/workflows/dms-training.toml (assigned "To read", completed "Read and understood")
  - who acts: wiki-sop-file `[[start.do]]` "File a PDF of the page in document control" (an automation); dms-review work `approve` (`role = "document-controller"`, `signer = "person"`); dms-training work `read` (`assign_to = "{{record.trainee}}"`, completed by the transition signed "I have read and understood this document")
  - approved like any procedure: modules/dms/types/Document.toml (`workflow = { id = "dms-review", … }` walks every Document)
  - no step of the three names a skill, so no agent takes one: the workflow pages read "Agents may do: nothing" (practicehub/web/server.py `page_workflow`)

## Scene 4: One move files it

- sign in as: ines (Ines Doucet, Quality engineer)
- page: Line clearance (/WIKI-5) → "Make a controlled document"
- shots:
  1. The page as Ines sees it: PUBLISHED, Last checked today, 1 signature. The cursor rests on the date, then on the signatures.
  2. Beside "Flag as out of date…" and "Archive" there is a third button, "Make a controlled document". (Ken's and Omar's pages do not have it.)
  3. She clicks it. The dialog: "A document author makes a wiki page a controlled document: a PDF of the page as it is now is filed in document control as a new draft, with the number they give it, owned by them." Document number; Title ("leave it empty to use the page's title"). She types SOP-240, leaves the title empty and clicks Start.
  4. Back on the page, the block "After “Made a controlled document”", Ines Doucet, the time, "1 automation ran, 1 record started": "File a PDF of the page in document control: ✓ done". Under it: "SOP-240 Line clearance", DRAFT, with Ines Doucet, Due in 13d. The stage strip lights Filed in document control.
- callouts:
  - [Rule] "Offered to document authors only" on the button "Make a controlled document"
  - [Automation] "Schooner filed a PDF copy" on the block "After “Made a controlled document”"
  - [Automation] "A draft, already in her work" on the line "SOP-240 Line clearance", DRAFT, with Ines Doucet
- narration: "The page is right: a wiki owner checked it, and signed. But it's still a wiki page... and this how-to has to become a controlled procedure. This is where someone usually opens a template. Ines [ee-NESS], in quality, is a document author... so the page gives her one more button. She types a number, SOP-240 [S-O-P two-forty], and nothing else. Schooner does the filing: a PDF [P-D-F] of the page, exactly as it stands, in document control. The draft is hers... already in her work, with a due date."
- backed by:
  - the page is right, checked and signed: WikiPage.toml field `checked` ("Last checked") and `[[signature]]` "I have checked this page is current", from the check made before scene 2 (wiki-check.toml)
  - still a wiki page: modules/wiki/module.toml lines 4-5 ("Nothing in the wiki is controlled"); modules/wiki-sop/module.toml lines 1-2 ("when the practice wants what a page says to be approved, released and signed"); that this how-to now has to be controlled is the story's premise
  - a document author gets the button: modules/wiki-sop/workflows/wiki-sop-file.toml (`starters = ["document-author"]`); practicehub/web/records_pages.py `start_buttons`; Ines holds document-author, Ken and Omar do not (packs/ironbound/pack.toml `[[members]]`)
  - a number and nothing else: wiki-sop-file.toml (`[[input]]` "Document number", required; "Title": "leave it empty to use the page's title")
  - the hub files a PDF of the page as it stands: wiki-sop-file.toml `[[start.do]]` "File a PDF of the page in document control"; modules/wiki-sop/pack.py `file_page` (renders the page's text at its version, attaches it to a new Document in its first state, a draft, and refuses a number "already the number of a document in use")
  - the draft is hers, in her work, with a due date: `file_page` (`owner` is whoever started it); modules/dms/workflows/dms-review.toml work "Write the revision and send it for review" (`assign_to = "{{record.owner}}"`, `due = "14d"`, `escalate_to = "document-controller"`)

## Scene 5: A fixed copy, tied to its page

- sign in as: ines (Ines Doucet, Quality engineer)
- page: SOP-240 (/SOP-240), opened from the block's link; then its file
- shots:
  1. She clicks "SOP-240 Line clearance". The controlled document (DOC-8): DRAFT, at "Write the revision and send it for review", Ines Doucet, given, not yet taken, Due in 13d. Details: Document number SOP-240; Owner Ines Doucet; File "SOP-240 Line clearance.pdf"; What changed "First issue, made from the wiki page Line clearance." The stage strip lights Draft.
  2. An inset over the page, the picture of the PDF this take filed: "SOP-240 Line clearance" and the four steps, step 2 with Ken's fix. Its footer, enlarged, says it was made from the wiki page “Line clearance” (version 5) on today's date, and then: "A printed copy is not controlled: check document control for the revision in force." (Until the pipeline can show it, the cursor rests on the File row.)
  3. The inset goes. Under the Details: "Made from the wiki page Line clearance (version 5) on" today's date. "The controlled text is the PDF under File; the wiki page is not controlled and may change after this." At the side: "Started by Line clearance".
- callouts:
  - [Rule] "A printed copy is not controlled" on the inset's footer
  - [Automation] "It names the page, and its version" on "The controlled text is the PDF under File"
  - [Automation] "And links back to it" on "Started by Line clearance"
- narration: "So which one counts? The copy. It's fixed: the page's words on the day it was filed. The draft says which version of the page that was... and each links to the other. The wiki page can go on changing. Nobody has to wonder which one was approved."
- backed by:
  - the copy counts, and it is fixed: modules/wiki-sop/module.toml lines 2-4 ("what is controlled is a fixed copy of it (a PDF)"); modules/wiki-sop/pack.py `file_page` (the body: "The controlled text is the PDF under File; the wiki page is not controlled and may change after this"; the footer: "A printed copy is not controlled: check document control for the revision in force")
  - which version, and on what day: `file_page` (`version` is the page's `meta.versionId` when it was filed; "(version …) on" the day); on the walk, version 5
  - each links to the other: the document's body links the page (`[[WikiPage/…|Line clearance]]`) and its page says "Started by Line clearance" (practicehub/web/work_panel.py); the page lists it under "Started from this wiki page" and on its Linked tab (modules/wiki-sop/module.toml line 4)
  - the wiki page can go on changing: wiki-sop-file.toml lines 8-10 ("The page is not changed and stays uncontrolled")

## Scene 6: Who must read it, and who approves

- sign in as: ines (Ines Doucet, Quality engineer)
- page: SOP-240 (/SOP-240) → Edit; then "Send for review…"
- shots:
  1. She clicks Edit. The form, at "Who must read it". She types "production" and, on the next line, "quality-manager", at speed, and clicks Save.
  2. The Details read "Who must read it: Production (role), Quality manager (role)".
  3. She clicks "Send for review…". The dialog: "SOP-240 Line clearance: from DRAFT to IN REVIEW." "Who does “Approve the document for use” (Control a document)": Omar Haddad, the only name offered. "It goes to this person, not to everyone who holds Document controller." She clicks "Send for review".
  4. The page reads IN REVIEW, at "Approve the document for use", Omar Haddad, given, not yet taken, Due in 2d. The stage strip lights In review. Under the Details: "A Controlled document that is In review is not edited. It changes once a workflow reopens it: Return to the author."
- callouts:
  - [Person decides] "Ines names who must read it" on the row "Who must read it"
  - [Rule] "To a named document controller" on "Who does “Approve the document for use”"
  - [Automation] "Omar's to approve, with a date" on the document's status line, "given, not yet taken" (its label below the line, clear of the strip)
  - [Rule] "In review, nobody edits it" on "A Controlled document that is In review is not edited."
- narration: "One thing a wiki page never says: who has to read it. A procedure does. So Ines names them: production, and quality. Then she sends it for review... to a named document controller. From here the draft is locked: what Omar reads is what he'll approve."
- backed by:
  - a procedure says who must read it: modules/dms/types/Document.toml field `trainees` ("Who must read it": roles and people; "each active person among them is asked to read every revision once it is in force"); modules/wiki/types/WikiPage.toml has no such field
  - production, and quality: the roles production (Ken Boudreau) and quality-manager (Ines Doucet, Omar Haddad): packs/ironbound/pack.toml `[[members]]`
  - sent to a named document controller: Document.toml transition "Send for review"; dms-review.toml edge "Send for review" and work "Approve the document for use" (`role = "document-controller"`, `due = "3d"`); the picker: practicehub/web/server.py `_assign_selects`; Omar is the one document controller (packs/ironbound/pack.toml)
  - locked, so what is reviewed is what is approved: Document.toml (`locked = ["in-review", "approved", "retiring", "obsolete"]`, "what was reviewed is what gets approved"); the page's line: practicehub/web/records_pages.py

## Scene 7: Approved

- sign in as: omar (Omar Haddad, Regulatory and quality manager): the switch from Ines is a cut
- page: Your work (/), then SOP-240 (/SOP-240) → "Approve…"
- shots:
  1. Omar's Your work: the row DOC-8, "Control a document", Due in 2d, "Control a document: SOP-240 Line clearance", Document controller, Omar Haddad, given, not yet taken.
  2. He opens it: IN REVIEW. "Approve the document for use". Decide: "Approve…" and "Return to the author…". A cut: he opens the file (the inset of scene 5, two seconds).
  3. He clicks "Approve…". The dialog: What follows: "Publish the approved document", "Ask whoever must read it", "Move to Approved", "In force until revised or made obsolete". "Deciding is your electronic signature: “I approve this document for use”, over exactly what this step shows you." He types his passphrase and clicks "Approve: sign and decide".
- callouts:
  - [Automation] "Already in his list, due date set" on the row "Control a document: SOP-240 Line clearance"
  - [Rule] "Never approved by its own author" on the work's name, "Approve the document for use"
  - [Automation] "What his signature will set off" on the list under "What follows"
  - [Person decides] "Omar approves, and signs" on "Deciding is your electronic signature"
- narration: "It's already in Omar's list, with its due date. Approval is a signed decision, and never the author's. Ines wrote this document... so it comes to a controller who didn't. Before he signs, Schooner shows what his signature will set off. He types his passphrase... and approves."
- backed by:
  - in his list, with its due date: dms-review.toml work "Approve the document for use" (`role = "document-controller"`, `due = "3d"`, `escalate_to = "document-controller"`), given to the person Ines picked
  - a signed decision, never the author's: dms-review.toml (`kind = "gate"`, `signer = "person"`, `not_by = ["record.editors"]`, "an author never approves their own document", `meaning = "I approve this document for use"`); practicehub/engine.py `Engine.eligibility`; practicehub/hub.py `Hub.not_by_refusal`, `Hub.revision_authors`; Omar wrote nothing in the document
  - the hub shows what his signature will set off: practicehub/web/server.py `page_decide` (the "What follows" list is the approve edge's automations and its move, from dms-review.toml)
  - his passphrase: `_sign_prompt`, `_confirm_signer` (every signature asks for the passphrase again; an agent never signs)

## Scene 8: What one signature sets off

- sign in as: omar (Omar Haddad, Regulatory and quality manager)
- page: SOP-240 (/SOP-240), at Approved
- shots:
  1. The page reads APPROVED, at "In force until revised or made obsolete". The stage strip lights Approved, every chip ticked. The block "After “Approve”", Omar Haddad, the time, "2 automations ran": "Publish the approved document: ✓ done", "Ask whoever must read it: ✓ done".
  2. Details: Effective from, today's date; Review by, the same day next year; Who must read it: Production (role), Quality manager (role).
  3. Scroll to "Linked here", Training records 3: one each for Ken Boudreau, Ines Doucet and Omar Haddad (their order differs from take to take); each dated thirty days on; each TO READ. "Effective from" and "Review by" are still in frame above the list.
- callouts:
  - [Automation] "Two automations ran on this move" on the block "After “Approve”"
  - [Automation] "In force today; review in a year" on the rows "Effective from" and "Review by"
  - [Automation] "Everyone who must read it was asked" on the list "Training records"
- narration: "Now watch what that one signature sets off. Two automations, written into the workflow. Schooner publishes the procedure: in force today, with its review date a year out. And it asks everyone who must read it: three people, each with a record of their own... and thirty days. Nobody sent an email."
- backed by:
  - two automations, written into the workflow: dms-review.toml edge "Approve", `[[edge.do]]` "Publish the approved document" and "Ask whoever must read it"
  - in force today, review a year out: the publish automation sets `effective = "{{run.today}}"` and `review_by = "{{run.today + 1y}}"`
  - everyone who must read it, each with a record and thirty days: `dms.ask-trainees` (`days = 30`); modules/dms/pack.py `act_ask_trainees`, `ask`, `_asked` (one TrainingRecord for each active person holding a role the document names; never an agent or a service); modules/dms/types/TrainingRecord.toml (`unique = [["document", "revision", "trainee"]]`); tests/test_dms_training.py `test_a_revision_coming_into_force_asks_each_person_it_names_and_never_an_agent_or_a_service`
  - three people: Ken Boudreau (Production), Ines Doucet and Omar Haddad (Quality manager); counted by out/v3/wiki/split_facts.py

## Scene 9: Read and understood

- sign in as: ken (Ken Boudreau, Production lead): the switch from Omar is a cut
- page: Your work (/), then the training record (/TRN-4) → "Read and understood…"
- shots:
  1. Ken's Your work, Ready for you: TRN-4, "Read a controlled document", "Read a controlled document: SOP-240 Line clearance", Ken Boudreau, given, not yet taken. The stage strip changes to To read, Read and understood, with To read lit.
  2. He opens it: TO READ, at "Read the document and sign that you understood it". Details: Document SOP-240 Line clearance; Who reads it Ken Boudreau; Asked as Production; Due, thirty days on.
  3. A cut: he opens the document and its file (the inset of the approved PDF, two seconds), and comes back.
  4. He clicks "Read and understood…". The dialog: "Sign only once you have read this revision of the document in full." "Moving it is your electronic signature: “I have read and understood this document”". He ticks "I have read it, and I sign it", types his passphrase and clicks "Read and understood".
  5. The record reads READ AND UNDERSTOOD: Signed by Ken Boudreau; Read on, today's date. "A Training record that is Read and understood is final: nothing changes it." The stage strip lights Read and understood.
- callouts:
  - [Automation] "Waiting in Ken's list" on the row "Read a controlled document: SOP-240 Line clearance"
  - [Automation] "Thirty days, worked out by Schooner" on the row "Due"
  - [Person decides] "Only Ken can sign his own reading" on the signature box, "I have read it, and I sign it"
  - [Rule] "Final: nothing changes it" on "A Training record that is Read and understood is final"
- narration: "Which brings it back to Ken. The how-to he fixed is waiting in his list... as a procedure to read. He opens the approved copy, reads it, and signs that he's understood it. That signature has to be his own: Schooner takes nobody else's. And once he's signed, the record is final."
- backed by:
  - the how-to he fixed: his fix to step 2, made before scene 2 (scripts/wiki.md, scene 6), is in the copy filed in scene 4
  - waiting in his list: modules/dms/workflows/dms-training.toml (`[start]` to = "assigned"; work "Read the document and sign that you understood it", `assign_to = "{{record.trainee}}"` and no role: his own work)
  - thirty days: modules/dms/pack.py `ask` (`due_on` is the day it came into force plus the days allowed, 30 unless the document says)
  - he signs that he read and understood it: modules/dms/types/TrainingRecord.toml transition "Read and understood" (`sign = "I have read and understood this document"`, `stamp = ["completed_by", "completed_on"]`, `confirm = "Sign only once you have read this revision of the document in full."`)
  - nobody else's signature is taken: the transition's check (`record.completed_by == record.trainee`: "only the person asked to read it signs their own training record: nobody signs for another"); tests/test_dms_training.py `test_only_the_trainee_completes_their_training_and_only_by_their_own_signature`
  - final: TrainingRecord.toml (`final = ["completed", "withdrawn"]`); practicehub/hub.py `Hub._sealed_write`

## Scene 10: The record wrote itself

- sign in as: omar (Omar Haddad, Regulatory and quality manager): the switch from Ken is a cut
- page: SOP-240 (/SOP-240), its History tab; then Settings → Track (/track)
- shots:
  1. SOP-240's History. The stage strip goes down. Across the top: DRAFT, IN REVIEW, APPROVED. Under DRAFT: "started from Line clearance"; "Changed Who must read it", Ines Doucet; "Send for review → IN REVIEW", by hand, Ines Doucet. Under IN REVIEW: "Approve the document for use", decided: “Approve”, signed, Omar Haddad; "Approve → APPROVED" with "Publish the approved document: ✓ done", "Ask whoever must read it: ✓ done", "Move to Approved: ✓ done". Under APPROVED: "In force until revised or made obsolete", waiting.
  2. Below it, "Who viewed it", newest first: Ken Boudreau, Omar Haddad and Ines Doucet, each "Opened its file" and "Opened it", each with its time.
  3. The track: the banner "The track verifies: … events, each chained to the one before, every signature valid."
- callouts:
  - [Automation] "Written as it happened" on the History list, from "started from Line clearance"
  - [Automation] "Who opened the file, and when" on the table under "Who viewed it"
  - [Rule] "Each entry chained to the one before" on the banner "The track verifies"
- narration: "And nobody wrote any of this down. The procedure's history shows where it came from, every move, and what Schooner did by itself. It even shows who opened the file, and when. All on one audit trail, each entry chained to the one before."
- backed by:
  - the history: practicehub/journey.py `Hub.record_journey` (the stages, the work done in each, each move with its automations nested under it); docs/workflows.md "What the record page shows of a move"
  - who opened the file: a person's view of a record, and of its file, is written on the track (`record.viewed`: practicehub/hub.py `Hub.note_view`, `Hub.read_file`) and listed on the History tab for a policy owner (practicehub/web/records_pages.py `_history_panel`, "Who viewed it")
  - one audit trail, each entry chained: practicehub/track.py (`append`: each event's hash covers the one before; `verify`)

## Scene 11: Who did what

- sign in as: none (a story card)
- page: a story card (recap)
- shots:
  1. Recap card. Title: "One page, from how-to to procedure". Three columns build in turn. People: "Ines: 1 number typed, 2 roles named"; "2 signatures: Omar's approval, Ken's reading". The agent: "None in this part". The hub: "Filed 1 PDF, opened 4 records"; "Routed 5 pieces of work"; "Set 5 due dates, 1 review date"; "Ran 3 automations"; "Wrote the audit trail".
  2. The line under them: "One page. One signed copy. Nothing retyped."
- callouts:
- narration: "So, who did what? Ines filed it with one click, and named its readers. Omar approved, and signed. Ken read it, and signed. No agent in this part. And Schooner did the rest: it filed the copy, routed every step, published the procedure, set its review date, asked every reader... and wrote it all down. One page. One signed copy. Nothing retyped."
- backed by:
  - every number is counted from this half's own stretch of the track (from Ines's start of "Make a controlled document" to the end), on a rehearsal's hub, by out/v3/wiki/split_facts.py (its report: out/v3/wiki/split-facts.md)
  - 2 signatures: the events that carry a person's signature (Omar Haddad "I approve this document for use"; Ken Boudreau "I have read and understood this document")
  - no agent: no `mention.answered` and no agent's work in the stretch; no step of the three workflows names a skill
  - filed 1 PDF, opened 4 records: `file.added` and `record.created` by an automation (DOC-8; TRN-3, TRN-4, TRN-5)
  - routed 5 pieces of work: the work of kind task or gate given to a named person in the runs this half started (the draft to Ines; the approval to Omar; the reading to Ines, Ken and Omar)
  - 5 due dates, 1 review date: two on work (`due` of the draft and of the approval), three on readings (`due_on`), and the document's `review_by`
  - 3 automations: `action.ran` "File a PDF of the page in document control", "Publish the approved document", "Ask whoever must read it" (the `[[start.do]]` and `[[edge.do]]` entries of the workflows: docs/workflows.md "States and edges")
  - counted on the clean rehearsal of 2026-11-30: 59 events from the start of "Make a controlled document" to the end, the track verifying (1144 in all); "Who viewed it" lists Ines, Omar and Ken opening the file (out/v3/wiki/split-facts.md)

## Scene 12: Close

- sign in as: none (end card)
- page: a story card (close)
- shots:
  1. End card: "Schooner" / "Agents prepare. People decide. Schooner does the rest." Under it: [CTA line: owner supplies; blank until then]
- callouts:
- narration: "Schooner. Agents prepare. People decide... Schooner does the rest."
- backed by: the series' close; no new claim.

## UI gaps

- **The file opens nowhere in the recorder's browser.** A click on "SOP-240 Line clearance.pdf" does nothing in the headless shell the recorder runs (no navigation, no download); in full Chromium it opens in the browser's own PDF viewer, where the callout layer cannot draw. So scenes 5, 7 and 9 show the PDF as an inset: a picture of the file that take filed (out/v3/wiki/walk/shots/22-s10-pdf-top.png and 23-s10-pdf-foot.png show it in the viewer). The pipeline has no inset action yet: until it does, the directions leave the inset out, and callout 1 of scene 5 is not boxed. For "Who viewed it" to list Omar and Ken (scene 10), the file is fetched as each of them, in a cut.
- **A due badge reads a day short.** Work due in 14 and 3 days reads "Due in 13d" and "Due in 2d" from the moment it is routed (practicehub/web/server.py `_urgency`); being fixed. The narration never says a number of days for work; the callouts say "with a date".
- **Ken's reading has no due date in his list.** The row in Your work carries no "Due in" badge (dms-training's work has no `due`); the date is on the training record and on the document's "Training records". Scene 9 boxes it on the record.
- **A first issue is "revision 0" to its readers** (being fixed). The training record's title and its Revision row read "revision 0", while the document lists Revision under "Not filled in". On screen in scenes 8 and 9; never spoken, and no callout rests on it.
- **The "After “Approve”" block does not say who was asked** (being fixed). Scene 8 boxes the block for its two automations, and the list "Training records" for who was asked.
- **"Who must read it" takes role ids, typed.** Ines types `production` and `quality-manager`; the page then shows "Production (role)" and "Quality manager (role)". Typed at speed (scene 6).
- **The "didn't write it" refusal can't be shown with the demo's people.** Omar is the only document controller, and Ines, who wrote SOP-240, is not one. No refusal is acted out; the rule is boxed on the step (scene 7).
- **A callout on a record's status line sits where the stage strip is.** Scene 6 places that label below the line (`place = "below"`).
- **The wiki page's own History reads wrong** (being fixed). Scene 10 proves the walk on SOP-240's History, which reads right.
- **In a rehearsal the wiki agent's reply is a refusal.** The stand-in has no entry for the wiki agent's mention (packs/medical-device/pack.py `STANDINS`), so the thread on Line clearance reads "I can't answer this: … A person should look." It is in frame, unspoken, at the foot of the page in scenes 2 and 4; the final build's off-camera prep runs the real model, whose answer should be checked there.

## Open questions

- **The off-camera first half.** Before scene 2 the build makes the first half's moves (Ken's question and the agent's answer, the flag, the fix, Omar's signed check), as the walk did. On the final recording the agent's answer runs on the real model and is never on screen in this half; drop the question if it isn't wanted here.
- **The map card has one strip for two workflows.** "Filed in document control, Draft, In review, Approved" reads as one path; the first chip is the filing run's own stop, the rest are the document's states.
