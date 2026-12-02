# Document control: the right version, read by the right people

- slug: dms
- length: 207 s (3:27) on the timeline at pace 1.5 with the voice (tools/sentences.py, holds included); the voiced rehearsals of 2026-11-30 on the fixed build (all scenes, then scenes 3, 4, 6, 8 and 9 again) come to 206.5 s, clean
- pack: medical-device
- audience: a quality or operations lead who keeps procedures on a shared drive and chases signatures by email
- promise: Nova always knows which revision is in force and who has read it, because the workflow numbers, publishes and asks by itself, while people write, decide and sign.
- story: STORY.md, video 6, the first of two. The walk is one revision of SOP-110 through Control a document (dms-review) from Revise through Draft and In review to Approved, and its readers through Read a controlled document (dms-training) from To read to Read and understood, one of them signed on the document itself (dms-read-signed). What comes round by itself afterwards (a reader new to a role, a reading that is late, the yearly review, a document's end) is the second video, scripts/dms-upkeep.md.
- before recording: a fresh medical-device demo of its own, as shipped: nothing added. The hub is served with its ticker off. Set every person's passphrase: Omar Haddad signs on camera in scenes 5 and 8, Kayla Doucet in scene 7. The Training view and the Track are not opened before scene 9 (the Track's banner is plain only the first time it is opened). The browser's address bar stays out of frame; switching person is a cut. Two stage strips: the document's (Draft, In review, Approved, Proposed obsolete, Obsolete) in scenes 2 to 6; the reading's (To read, Read and understood) in scenes 7 and 8. No strip in scene 9. On a fresh install SOP-110 is DOC-5; a reading's key depends on the demo's other records, so the directions find each reading by its title, not its key.

## Scene 1: The problem

- sign in as: none (a story card)
- page: a story card (problem)
- shots:
  1. Problem card. Title: "A procedure changes." Three lines build, one as each is named: "Someone saves a new file, and calls it final." "Someone emails everyone: please read this." "Someone keeps a spreadsheet of who replied."
  2. The foot line comes up under them as the auditor asks: "Which version is in force? Who has read it?"
- callouts:
- narration: "A customer is burned by a device. So a procedure has to change: from now on, a complaint that mentions heat is read the day it arrives. On a shared drive, that means a new file called 'final'. An email asking everyone to read it. And a spreadsheet of who replied. Months later, an auditor asks: which version is in force? And who's read it?"
- backed by: the series' framing of work done by hand (STORY.md, video 6: "a folder of files with 'final' in their names, an email asking everyone to read the new one, and a spreadsheet of who replied"); no product claim. The burn is the overview's complaint (scripts/overview.md scenes 1 and 3). The change itself is the sentence Kayla types in scene 4. Each of the three chores is something a later scene shows the hub doing: numbering and publishing (scenes 3 and 6), asking (6), who has read it (8, 9).

## Scene 2: The same job, as a workflow you can read

- sign in as: kayla (Kayla Doucet, Quality engineer)
- page: Documents (/views/dms-documents), then Settings > Workflows > Control a document (/workflows/dms-review)
- shots:
  1. The Documents view, "By status": five columns, Draft 1, In review 0, Approved 8, Proposed obsolete 0, Obsolete 0. At the top of Approved: "Complaint handling, SOP-110 · Revision 4", and under it "Quality notice: heat, smoke or a burn, QN-031 · Revision 1".
  2. The "Control a document" workflow page, "Where it stops, and how it moves on": Draft (T, "Write the revision and send it…", Document author), "Send for review", In review (D, "Approve the document for use", Document controller), "Approve".
  3. Down the diagram, the automations in their dashed boxes: "Publish the approved document", "Ask whoever must read it"; then Approved, "Number the new revision", Proposed obsolete, "Withdraw the training still waiting", Obsolete.
  4. Back at the top, the Details box: "Agents may do: nothing".
  5. The document's stage strip comes up across the top, nothing lit: Draft, In review, Approved, Proposed obsolete, Obsolete.
- callouts:
  - [Person decides] "A signed decision: always a person" on the In review box, at "Approve the document for use"
  - [Automation] "Automations, written into the move" on the boxes "Publish the approved document" and "Ask whoever must read it"
  - [Automation] "No agent here. The workflow does it." on the Details row "Agents may do"
- narration: "Here's the same job in Nova. Every controlled document is on this board, in one of five states... so what's in force is never a question. Between the states is a workflow you can read. Its moves carry their own automations: number the revision, publish it, ask everyone who must read it. There's no AI in this one. The automation is the workflow itself."
- backed by: modules/dms/views/dms-documents.toml (the board, grouped by status); modules/dms/types/Document.toml (status: draft, in-review, approved, retiring, obsolete); modules/dms/workflows/dms-review.toml (its five states; each `[[edge.do]]` is an automation with its own title: "Number the new revision" on Revise, "Publish the approved document" and "Ask whoever must read it" on Approve, "Withdraw the training still waiting" on Make obsolete; the gates `approve` and `retire` have `signer = "person"`); docs/workflows.md "States and edges" (states hold work, edges carry automations). No AI: no work in modules/dms/workflows/*.toml names a skill, and the workflow page's Details row reads "Agents may do: nothing" for all six document control workflows (practicehub/web/server.py `page_workflow`; walk.out step 1); the walk's track holds 0 events by an agent (out/v3/dms/count.py).

## Scene 3: Revise

- sign in as: kayla
- page: Documents > SOP-110 Complaint handling (/DOC-5)
- shots:
  1. DOC-5: APPROVED, "Control a document, 2nd time", at "In force until revised or made obsolete"; Details: Revision 4, Owner Kayla Doucet. (The block above the buttons, "After “Signed as read”", is the demo's: Omar's reading of revision 4. It is in frame and not boxed.)
  2. Under its text, the note: "A Controlled document that is Approved is not edited. Revise to change it."
  3. She clicks Revise; the confirm "Move it to draft?"; she clicks Revise. The page reads DRAFT, and the strip lights Draft.
  4. The block "After “Revise”", Kayla Doucet, "1 automation ran": "Number the new revision: ✓ done". Details: Revision 5.
  5. The status line: at "Write the revision and send it for review", Kayla Doucet, given, not yet taken, "Due in 14d".
  6. (Not on the fixed build of 2026-11-30, so not filmed: the panel "In use: the approved version", with Revision 4 under it, shows only once the draft differs from the approved version in a field a person writes; right after Revise only the revision differs, and the revision is a workflow field now. It is on the page from scene 4, once Body and What changed are saved. See Open questions.)
- callouts:
  - [Rule] "In force: revised, never edited" on the note "A Controlled document that is Approved is not edited. Revise to change it."
  - [Automation] "Nova numbered revision 5" on "Number the new revision"
  - [Automation] "The writing is in her list" on the status line, at "Write the revision and send it for review"
  - [Rule] "Everyone still works from revision 4" on the panel "In use: the approved version" (not boxed on the fixed build: see shot 6)
- narration: "This is the complaint handling procedure, in force at revision four. Nobody can edit it: it's what people are working from. So Kayla, in quality, who owns it, clicks Revise... and Nova does the housekeeping. It numbers revision five. It puts the writing in her list, with a due date. And until five is approved, it keeps revision four in front of everyone."
- backed by: modules/dms/types/Document.toml (`locked` includes approved; the hand move "Revise" from approved to draft; `in_use = "approved"`: "while a document is revised, staff keep reading its last approved revision"); the page's note is the locked note with `schema.reopened_words`; dms-review.toml edge `revised` ("Number the new revision": `increment = ["revision"]`) and work `revise` (role document-author, `assign_to = "{{record.owner}}"`, `due = "14d"`, `escalate_to = "document-controller"`); SOP-110's owner is Kayla (packs/medical-device/pack.py `OWNERS`); the "In use" panel: practicehub/web/records_pages.py `page_record`. Walk.out step 2: the status line, the block and the row in her Your work, due 14 days on.

## Scene 4: Draft: written, and sent on

- sign in as: kayla
- page: DOC-5 (/DOC-5) > Edit, then "Send for review…"
- shots:
  1. She clicks Edit. At the end of Body she types, at speed: "A complaint that mentions heat, smoke or a burn is read the day it arrives."
  2. In "What changed" she replaces revision 4's line, at speed, with: "Heat, smoke or burn complaints are read the day they arrive. Replaces QN-031." She clicks Save.
  3. She clicks "Send for review…". The dialog: "SOP-110 Complaint handling: from DRAFT to IN REVIEW."
  4. "Who does “Approve the document for use” (Control a document)": she chooses Omar Haddad. Under it: "It goes to this person, not to everyone who holds Document controller."
  5. She clicks "Send for review". The page reads IN REVIEW, at "Approve the document for use", Omar Haddad, given, not yet taken, "Due in 3d". The strip lights In review.
- callouts:
  - [Person decides] "Kayla says what changed, and why" on the "What changed" field
  - [Rule] "Work goes to a named person" on "Who does “Approve the document for use”"
  - [Automation] "In Omar's list, with its due date" on the status line, at "Approve the document for use"
- narration: "Kayla adds what the complaint taught them... and says what changed, for whoever reviews it and whoever reads it. Then she sends it for review. Approving it is a document controller's job, and she picks the person: Omar. So it lands in his list, with a due date. Nobody attached a file to an email."
- backed by: Document.toml (`change_summary`: "what this revision changes, for the reviewer and for readers"; the hand move "Send for review"); dms-review.toml edge `send` and the gate `approve` (role document-controller, `due = "3d"`, `escalate_to = "document-controller"`); the "Who does …" choice and its line (practicehub/web/server.py `_assign_selects`; docs/workflows.md "Work goes to a person, chosen where it is set going"); Omar is the one document controller (packs/medical-device/pack.toml `[[members]]`). Walk.out steps 3 and 4.

## Scene 5: In review: someone else approves, and signs

- sign in as: omar (Omar Haddad, Regulatory and quality manager): the switch from Kayla is a cut
- page: Your work (/), then DOC-5 (/DOC-5) > "Approve…"
- shots:
  1. Omar's Your work, Ready for you: the row "DOC-5, Approve the document for use, Due in 3d, Control a document: SOP-110 Complaint handling, Document controller, Omar Haddad given, not yet taken".
  2. He opens it. DOC-5: IN REVIEW; "Approve the document for use"; Decide: "Approve…" and "Return to the author…".
  3. The panel "What changed since the version in use": Revision, − 4, + 5; Body, "+ A complaint that mentions heat, smoke or a burn is read the day it arrives."; What changed, the old line out and the new one in.
  4. He clicks "Approve…". The dialog, "What follows": "Publish the approved document", "Ask whoever must read it", "Move to Approved"; then "Deciding is your electronic signature: “I approve this document for use”, over exactly what this step shows you."
  5. He types the comment "Clear, and it's what we do now.", then his passphrase in "Your passphrase, to sign", and clicks "Approve: sign and decide".
- callouts:
  - [Automation] "Already waiting in his list" on the row "Control a document: SOP-110 Complaint handling"
  - [Rule] "Never approved by whoever wrote it" on the heading "Approve the document for use"
  - [Rule] "He signs exactly what he is shown" on the panel "What changed since the version in use"
  - [Person decides] "Omar approves, and signs" on "Deciding is your electronic signature"
- narration: "By the time Omar looks, the review is already in his list. He's the document controller... and he didn't write this revision, which is why Nova lets him approve it. It shows him exactly what changed since the version in force: one sentence. He's happy with it. So he approves... and signs, with his passphrase."
- backed by: dms-review.toml gate `approve` (role document-controller; `signer = "person"`; `not_by = ["record.editors"]`: "an author never approves their own document"; meaning "I approve this document for use"; `meanings` return); AGENTS.md rules ("A step done by a move is refused to whoever wrote the record before the move"); the diff panel: practicehub/web/passes.py; the dialog: practicehub/web/server.py `page_decide` ("What follows", "Deciding is your electronic signature"); the passphrase for every signature: `_sign_prompt`; practicehub/track.py `append(signed=…)`. Walk.out step 5.

## Scene 6: Approved: what one signature set off

- sign in as: omar
- page: DOC-5 (/DOC-5), at Approved
- shots:
  1. The strip lights Approved. DOC-5: APPROVED, at "In force until revised or made obsolete". The block "After “Approve”", Omar Haddad, "2 automations ran": "Publish the approved document: ✓ done", "Ask whoever must read it: ✓ done".
  2. Details: Revision 5; Effective from, today; Review by, a year from today.
  3. Scroll to "Linked here", Training records 4. Two rows read TO READ, each with its date thirty days on: "SOP-110 Complaint handling, revision 5: Kayla Doucet" and "SOP-110 Complaint handling, revision 5: Omar Haddad".
  4. The row "SOP-110 Complaint handling, revision 4: Kayla Doucet": WITHDRAWN.
- callouts:
  - [Automation] "Two automations ran on his signature" on the block "After “Approve”"
  - [Automation] "In force today. Review in a year." on the rows "Effective from" and "Review by"
  - [Automation] "Each reader: a record, and a date" on the list "Training records", at the two rows that read TO READ (their order in the list varies)
  - [Automation] "Her unread copy of revision 4: withdrawn" on the row "SOP-110 Complaint handling, revision 4: Kayla Doucet"
- narration: "Now watch what that one signature set off. Two automations ran. The first published revision five: in force from today, and due for review a year from now. The second asked everyone who must read it: Kayla and Omar, each with a record of their own, and a date to read it by. And the copy of revision four that Kayla never read? Withdrawn. Nobody reads the old one by mistake."
- backed by: dms-review.toml edge `approve`: `publish` (`effective = "{{run.today}}"`, `review_by = "{{run.today + 1y}}"`; the day the edge is taken: practicehub/engine.py `Engine._live_ctx`) and `ask-trainees` (`dms.ask-trainees`, `days = 30`); modules/dms/pack.py `ask` (one TrainingRecord per person per revision for each active person a role or a name on the document gives; due today plus `training_days` or 30; an open record of an earlier revision is withdrawn first, "revision 5 came into force before revision 4 was read"); SOP-110's readers are complaint-handler and regulatory-affairs (packs/medical-device/pack.py `READERS`), held by Kayla and Omar (pack.toml); tests/test_dms_training.py (`test_a_revision_coming_into_force_asks_each_person_it_names…`, `test_a_new_revision_withdraws_what_was_not_read…`). Walk.out step 5: TRN-4 and TRN-5 made, TRN-1 withdrawn; on the track the automation says "Asked 2 people to read it; withdrew 1 for a revision replaced before it was read."

## Scene 7: To read: her own signature

- sign in as: kayla: the switch from Omar is a cut
- page: Your work (/), then her training record > "Read and understood…"
- shots:
  1. The reading's strip replaces the document's: To read, Read and understood. To read is lit. Kayla's Your work, Ready for you: the row "(her reading's key), Read a controlled document, a person must do this, Read a controlled document: SOP-110 Complaint handling, revision 5: Kayla Doucet, Kayla Doucet given, not yet taken".
  2. She opens it. Her reading: TO READ, at "Read the document and sign that you understood it". Details: Document SOP-110 Complaint handling, Revision 5, Asked as Complaint handler, Due, thirty days on.
  3. She clicks "Read and understood…". The dialog: "Sign only once you have read this revision of the document in full." She ticks "I have read it, and I sign it “I have read and understood this document”", types her passphrase and clicks "Read and understood".
  4. Her reading reads READ AND UNDERSTOOD, and the strip lights it. Details: Signed by Kayla Doucet; Read on, today.
  5. Under them: "A Training record that is Read and understood is final: nothing changes it."
- callouts:
  - [Automation] "Waiting in her own list" on the row "Read a controlled document: SOP-110 Complaint handling, revision 5: Kayla Doucet"
  - [Rule] "Only the reader signs their own reading" on the status line, at "Read the document and sign that you understood it"
  - [Person decides] "Her signature: read and understood" on "Moving it is your electronic signature"
  - [Rule] "Final: the evidence stays as signed" on the note "A Training record that is Read and understood is final: nothing changes it."
- narration: "So the reading is already waiting in Kayla's list. It's hers alone: nobody can sign it for her. She reads revision five, ticks the box... and signs that she understood it. That signature is her training record. And it's final: nothing changes it after this."
- backed by: modules/dms/workflows/dms-training.toml (work `read`: `assign_to = "{{record.trainee}}"` and no role, "their own reading, which nobody takes over or does for them"); modules/dms/types/TrainingRecord.toml (the move "Read and understood": `sign = "I have read and understood this document"`, `stamp = ["completed_by", "completed_on"]`, its check "only the person asked to read it signs their own training record: nobody signs for another", the `confirm` words; `final = ["completed", "withdrawn"]`); the dialog: practicehub/web/records_pages.py `_move_page` ("Moving it is your electronic signature"); tests/test_dms_training.py `test_only_the_trainee_completes_their_training_and_only_by_their_own_signature` (a controller, an agent and the queue are each refused). Walk.out step 6.

## Scene 8: Signed on the document itself

- sign in as: omar: the switch from Kayla is a cut
- page: DOC-5 (/DOC-5), Signatures tab, then its Details tab
- shots:
  1. The strip shows To read again: Omar's reading. DOC-5, Signatures tab: the table of signatures, then "Sign this version": "What your signature means: “I have read and understood this document”".
  2. He types his passphrase in "Your passphrase, to sign" and clicks Sign. At the top of the page, the block "After “Signed as read”", Omar Haddad, "2 automations ran": "Find their training record for the revision they signed: ✓ done", "Complete it by their signature: ✓ done". The strip lights Read and understood.
  3. Details tab, scrolled to "Linked here", Training records: "SOP-110 Complaint handling, revision 5: Kayla Doucet" and "SOP-110 Complaint handling, revision 5: Omar Haddad" both read READ AND UNDERSTOOD.
- callouts:
  - [Person decides] "Omar signs where he read it" on "Sign this version"
  - [Automation] "Nova completed his training record" on the block "After “Signed as read”"
  - [Automation] "Both readings: signed and recorded" on the list "Training records", at the two revision 5 rows
- narration: "Omar has to read it too. He's on the document already, so he signs right there... and Nova finds his training record, and completes it by that same signature. Two readers asked. Two readings signed. No spreadsheet."
- backed by: Document.toml `[[signature]]` (meaning "I have read and understood this document", on an approved document); modules/dms/workflows/dms-read-signed.toml (started by `record.signed:Document` with that meaning; "Find their training record for the revision they signed": `dms.open-training`; "Complete it by their signature": `record.update` with `by_signature = true`); modules/dms/pack.py `act_open_training`; AGENTS.md rules ("A person's signature on a record's page is the event `record.signed:<Type>` … a run it started may make a signed move by that signature"); tests/test_dms_training.py `test_signing_the_document_itself_as_read_completes_the_readers_training_for_that_revision`. Walk.out step 7: TRN-5 Read and understood, Signed by Omar Haddad.

## Scene 9: The record wrote itself

- sign in as: omar
- page: Documents (/views/dms-documents), then Training (/views/dms-training), then DOC-5's History tab, then Settings > Track (/track)
- shots:
  1. The strip is gone. The Documents board: at the top of Approved, "Complaint handling, SOP-110 · Revision 5".
  2. The Training view, scrolled to "Training records, by document": SOP-110 revision 5, Read and understood by Kayla Doucet and by Omar Haddad, each with the day it was read; revision 4 Withdrawn for Kayla, "revision 5 came into force before revision 4 was read".
  3. DOC-5, History tab: the stages across the top, ending "Draft, In review, Approved", and the blocks of this revision: "Send for review", by hand, Kayla Doucet; "Approve the document for use", decided: “Approve”, signed, Omar Haddad.
  4. The Track, opened for the first time: the banner "The track verifies: … events, each chained to the one before, every signature valid."
- callouts:
  - [Automation] "Revision 5, in force" on the card "Complaint handling" at the top of Approved
  - [Automation] "Who has read it, and when" on the table "Training records, by document", at SOP-110's rows
  - [Automation] "Written as it happened: nobody kept this" on the History list
  - [Rule] "Each event chained to the one before" on the banner "The track verifies"
- narration: "So, which version is in force? Revision five. It's on the board. Who's read it? Kayla and Omar have: each with a signed record. And nobody kept that list. Every move, every reading and every signature went onto the audit trail as it happened... each entry chained to the one before."
- backed by: modules/dms/views/dms-documents.toml (the board, by status); modules/dms/views/dms-training.toml ("Training records, by document": what each record came to, read on a day or withdrawn and why); TrainingRecord.toml (`stamp = ["completed_by", "completed_on"]` by the reader's own signature, scenes 7 and 8); the record's History: practicehub/journey.py; practicehub/track.py (`append`: each event's hash covers the one before; `verify`); the banner: practicehub/web/server.py `page_track`. Walk.out steps 7 and 16; `practicehub verify` passed on the walk's track (out/v3/dms/counts-a.txt).

## Scene 10: Who did what

- sign in as: none (a story card)
- page: a story card (recap)
- shots:
  1. Recap card. Title: "One revision, start to finish". Three columns build in turn. People: "1 revision written", "1 signed decision", "2 readings signed". The agent: "None in this one". The hub: "Numbered the revision", "Published it, set its review", "Asked 2 readers", "Withdrew 1 unread copy", "Wrote the audit trail".
  2. The line under them: "Nobody chased a signature."
- callouts:
- narration: "So, who did what? Two people wrote, decided and signed. No agent in this one. And Nova did the rest. It numbered the revision. It published it, and set its review date. It asked both readers, and withdrew the copy nobody should read any more. Nobody chased a signature."
- backed by: counted from the walk's track by out/v3/dms/count.py, events 1079 to 1157 (from Revise to Omar's reading signed on SOP-110; out/v3/dms/counts-a.txt). People: 3 signature events by 2 people (Kayla, Omar): 1 signed decision (Omar, Approve, #1117) and 2 readings (Kayla on TRN-4, #1140; Omar on the document, #1147); 1 revision written (DOC-5, revision 5, by Kayla: the moves #1085 and #1109). Agents: 0 events. The hub: 5 automations ran: "Number the new revision" (#1091), "Publish the approved document" (#1118: effective today, review by a year on), "Ask whoever must read it" (#1130: "Asked 2 people to read it; withdrew 1 for a revision replaced before it was read."), and dms-read-signed's two (#1149, #1156); 2 training records made by a workflow (TRN-4, TRN-5); 1 withdrawn (TRN-1); 4 pieces of work put in a named person's list. The automations are the `[[edge.do]]` entries of dms-review and dms-read-signed (docs/workflows.md).

## Scene 11: Close

- sign in as: none (end card)
- page: a story card (close)
- shots:
  1. End card: "Nova" / "Agents prepare. People decide. Nova does the rest." Under it: [CTA line: owner supplies; blank until then]
- callouts:
- narration: "Nova. Agents prepare. People decide... Nova does the rest."
- backed by: the series' close; no new claim.

## UI gaps

- Fixed on the build rehearsed 2026-11-30 (FIX-CORE.md, FIX-PACKS.md): "After “Approve”" says who was asked and what was withdrawn; a reading carries its due date in Your work; a due badge reads the full days ("Due in 14d"). The directions box the block, the row and the status line, not their words, and the narration says "a due date", never the number.
- "Not filled in: File, Days to read it" still shows on DOC-5, also once it is approved and nothing can be filled in. It is the row under "Review by", so no shot of a document's Details avoids it. It is true, and the callouts box other rows.
- The draft's edit form offers "Revision" and "Effective from" as fields, above Body, and the hub takes what an author types there (approval then overwrites Effective from; a typed revision number stays). Scene 4 goes straight to Body and "What changed"; the two fields are in frame.
- The Training view's line under its title still shows. Scene 9 scrolls to "Training records, by document", which leaves it out.
- The Track's banner gains a second sentence when the page was opened before ("This view checked the events after …"). Scene 9 is the first time it is opened.
- The "author cannot approve" refusal cannot be acted out with the demo's people: Omar is the only document controller and never writes SOP-110, so the picker has nobody to leave out. The narration gives the rule as the reason the review is his. "Return to the author…" is on screen as a button only.
- Not shown: co-editing a draft's OpenDocument file in the browser (Collabora Online needs the office server on a port these recordings may not use). The script edits the text in the hub's own editor.

## Open questions

- Sentence 3.7, "And until five is approved, it keeps revision four in front of everyone.", is not backed by the page at that moment on the fixed build: right after Revise, DOC-5's Details read Revision 5 and nothing on the page names revision 4 as the one in use (the "In use: the approved version" panel comes up only in scene 4, once Body and What changed are saved). Product or narration: the coordinator's call. Steps: fresh medical-device demo; as Kayla open /DOC-5; Revise, and confirm. The page reads DRAFT, Revision 5, and has no "In use" panel; edit Body and Save, and the panel appears with Revision 4.
- QN-031, SOP-120 and Ken's reading of QN-031 (for scripts/dms-upkeep.md) are in the demo now. Ken's reading is overdue from the install (due the day before), so every Your work this video opens starts with an Urgent band naming it, "Read a controlled document: QN-031 … Ken Boudreau, Overdue 19h" (Omar's in scene 5, Kayla's in scene 7), and the Training view lists it under "Still to read" (scene 9). This video never mentions it. Is a late reading in frame, unremarked, acceptable here?
