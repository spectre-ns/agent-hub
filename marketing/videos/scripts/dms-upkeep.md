# Document control: it doesn't go stale

- slug: dms-upkeep
- length: 256 s by the build's own count (tools/sentences.py: words / 2.5 + 0.3 s a sentence, with its pauses); the clean strict rehearsal of 2026-11-30, on the stand-in records (out/v3/dms/rehearse_standin.py), ran 263 s
- pack: medical-device
- audience: a quality or operations lead who keeps procedures on a shared drive and chases signatures by email
- promise: once a procedure is approved, Schooner keeps it current by itself: it asks whoever is new to a role, chases the reading that is late, brings the yearly review round and withdraws what nobody owes any more, while people only review, decide and sign.
- story: STORY.md, video 6, the second of two (the first is scripts/dms.md). What comes round by itself after a revision is in force: a reader new to a role and a reading that is late (dms-training-ask, and dms-training-due from To read to Overdue), each morning; a year on, the review (dms-periodic-review, from Due for review to Reviewed: still right); and a document's end (dms-review, from Approved through Proposed obsolete to Obsolete, its unread training Withdrawn).
- before recording: a fresh medical-device demo of its own, with the three dated records the pack's demo is gaining: SOP-120 Receiving inspection, in force for a year and a day; the notice QN-031 Quality notice: heat, smoke or a burn; and Ken Boudreau's reading of it, due the day before (until they are merged, out/v3/dms/standin.py writes the same three as the importer, and the pipeline has no way to run it: scenes 4 to 8 cannot be recorded or rehearsed without them). The hub is served with its ticker off. Set every person's passphrase: Ines Doucet signs on camera in scene 5, Omar Haddad in scene 7. Off camera, in scene 3's prep, the first video's moves, so that "now revision five does" is true: Ines revises SOP-110 and adds the heat sentence, sends it to Omar, Omar approves it and signs, Ines signs her reading, Omar signs his on the document. The morning's schedules run once (`tick`) in the cut between scenes 3 and 4 (scene 4's prep): the build has to run after 07:00 and before midnight, Halifax time (each schedule fires once a day, at or after its time). The lower third "Today's morning checks, started by hand for the recording." comes up with scene 4 and goes before scene 6. The Track is not opened before scene 8 (its banner is plain only the first time it is opened). The browser's address bar stays out of frame; switching person is a cut. Three stage strips: the reading's (To read, Overdue) in scene 4; the review's (Due for review, Reviewed: still right) in scene 5; the document's (Draft, In review, Approved, Proposed obsolete, Obsolete) in scenes 6 and 7. No strip in scenes 3 and 8. The directions find every record by its title, not its key.

## Scene 1: The problem

- sign in as: none (a story card)
- page: a story card (problem)
- shots:
  1. Problem card. Title: "The procedure is approved. Then what?" Four lines build, one as each is asked: "Someone new takes on the job. Who tells them to read it?" "Someone never reads it. Who notices?" "A year goes by. Is it still right?" "A notice is replaced. Who retires it?"
  2. The foot line comes up under them: "On a shared drive: whoever remembers."
- callouts:
- narration: "A procedure gets approved. Everyone reads it. And then... time passes. Someone new takes on the job: who tells them to read it? Someone never does read it: who notices? A year goes by: is it still right? And the notice it replaced: who retires that? On a shared drive, the answer to all four is... whoever remembers."
- backed by: the series' framing of work done by hand (STORY.md, video 6); no product claim. Each of the four questions is answered by a later scene: the new reader (scenes 3 and 4), the late reading (4), the yearly review (5), the retired notice (6 and 7).

## Scene 2: Every morning

- sign in as: none (a story card)
- page: a story card (map)
- shots:
  1. Map card. Title: "Every morning". Three stages build, each marked as the hub's, one as each question is asked: "06:15" "asks whoever is new to a role"; "06:30" "chases the reading that is late"; "07:00" "brings round the review that is due".
  2. The line between comes up last: "Nobody starts them. Nobody keeps the list."
- callouts:
- narration: "In Schooner, nobody has to. Every morning, Schooner runs three checks of its own. Is anyone new to a role? Is anyone's reading late? And has any document been in force for a year? There's no AI in this one. These are workflows that start themselves."
- backed by: the three scheduled workflows of the dms module, each with its `[trigger] schedule`: modules/dms/workflows/dms-training-ask.toml (`daily 06:15`), dms-training-due.toml (`daily 06:30`), dms-periodic-review.toml (`daily 07:00`); each fires once a day by the practice's clock (practicehub/engine.py `Engine.tick`, `_slot`; docs/workflows.md "Timing: due dates, deadlines and schedules"); their pages read "On schedule: every day at 06:15", "06:30", "07:00" (out/v3/dms/walk.out step 1). The times on the card are the workflows' own. No AI: no work in modules/dms/workflows/*.toml names a skill, every document control workflow page reads "Agents may do: nothing", and the walk's track holds 0 events by an agent from here on (out/v3/dms/counts-b.txt).

## Scene 3: A new role

- sign in as: ruth (Ruth Comeau, President)
- page: Settings > Team > Ken Boudreau (/team/ken)
- shots:
  1. Ken Boudreau's page: Title "Production lead"; Roles "Production, Purchaser, Stock keeper".
  2. "Roles Ken Boudreau holds": Production, Purchaser and Stock keeper are lit. She ticks "Complaint handler" and clicks "Save roles".
  3. The Roles row now reads "Complaint handler, Production, Purchaser, Stock keeper".
  4. Cut: the morning's schedules run once, off camera.
- callouts:
  - [Person decides] "Ruth gives Ken the role" on the chip "Complaint handler"
  - [Rule] "Complaint handlers must read SOP-110" on the Details row "Roles"
- narration: "Take Ken, who runs production. This week he starts handling complaints too. Ruth gives him the role... and that's all anyone does."
- backed by: a member admin gives a role that approves nothing and manages no one at once (practicehub/hub.py `Hub.set_roles`; Ruth holds management, `member_admin = true` in packs/medical-device/pack.toml; the role page: /team/<member>/roles); Ken is Production lead with production, stock-keeper and purchaser (pack.toml `[[members]]`); SOP-110's readers are complaint-handler and regulatory-affairs (packs/medical-device/pack.py `READERS`); `tick` runs the schedules as cron would (practicehub/cli.py `cmd_tick`; DIRECTIONS.md). Walk.out step 8: the role given; on the track, member.roles_changed by Ruth (#1158).

## Scene 4: Who is new, and who is late

- sign in as: ines (Ines Doucet, Quality engineer), then ken (Ken Boudreau, Production lead), then ines: each switch is a cut
- page: Training (/views/dms-training), then Ken's Your work (/), then Ines's Your work (/)
- shots:
  1. The lower third comes up and stays through scenes 4 and 5: "Today's morning checks, started by hand for the recording."
  2. The Training view, framed from its tiles: "Still to read 2", "Overdue 1". Under "Still to read, by person": Ken Boudreau 2.
  3. His first card: "SOP-110 Complaint handling", "Revision 5 · (thirty days on) · To read". The strip shows To read, Overdue, and lights To read.
  4. His second card: "QN-031 Quality notice: heat, smoke or a burn", "Revision 1 · (yesterday) · Overdue". The strip lights Overdue.
  5. Cut to Ken's Your work. Ready for you: both readings. Notices: "Overdue: read QN-031 Quality notice: heat, smoke or a burn, revision 1 and sign that you understood it (it was due …)".
  6. Cut to Ines's Your work, Notices: "Training overdue: Ken Boudreau has not read QN-031 Quality notice: heat, smoke or a burn, revision 1 (due …)".
- callouts:
  - [Automation] "New to the role: Schooner asked" on Ken's card "SOP-110 Complaint handling"
  - [Automation] "Past its date: marked overdue" on Ken's card "QN-031 Quality notice: heat, smoke or a burn"
  - [Automation] "The reader is reminded" on Ken's notice "Overdue: read QN-031"
  - [Automation] "The document's owner is told" on Ines's notice "Training overdue: Ken Boudreau"
- narration: "Here's what the next morning's checks found. Nobody had to send Ken the procedure: Schooner saw his new role, and asked him to read it, with a date to read it by. It also found a reading that's late. Last month, Ken was asked to read a quality notice, and never did. So today it's overdue. He's reminded... and Ines, who owns the notice, is told."
- backed by: dms-training-ask.toml ("everyone a document in force names … who has not been asked to read its revision, or signed it, is asked to: someone given a role since it came into force reads it too"); modules/dms/pack.py `act_ask_trainees` (with no document: every document in force that names anyone; due today plus `training_days` or 30); dms-training-due.toml (`where`: still assigned and `due_on < run.today`) and pack.py `act_training_overdue` (the record moves to overdue; the document's owner is told, or a document controller when the owner is the one late; the reader is reminded; "The reading stays theirs"); TrainingRecord.toml (the move "Overdue", `by = "workflow"`); tests/test_dms_training.py (`test_whoever_is_given_a_role_later_is_asked_the_next_morning_unless_they_signed_it`, `test_training_not_read_by_its_due_date_is_overdue_and_the_documents_owner_is_told`). Walk.out steps 8 to 12: Ken's reading of SOP-110 revision 5 made, as Complaint handler, due thirty days on ("Asked 1 person to read 4 documents in force."); his reading of QN-031 overdue ("Ken Boudreau has not read QN-031 …: overdue, and the document's owner was told."), one notice each to Ken and to Ines. QN-031 and Ken's reading of it are the demo's dated records (see "before recording").

## Scene 5: A year on: the review comes round

- sign in as: ines
- page: Your work (/), then SOP-120 Receiving inspection > "Still right…"
- shots:
  1. The review's strip: Due for review, Reviewed: still right. Due for review is lit. Ines's Your work, Ready for you: the row "Review a controlled document that is due: SOP-120 Receiving inspection, Document author, Ines Doucet given, not yet taken", with its due date.
  2. She opens it. SOP-120: DUE FOR REVIEW, at "Review the document", Ines Doucet; the block "After “Due for review”", automation, "Note that the review was asked for: ✓ done". Details: Effective from, a year and a day ago; Review by, yesterday.
  3. Decide: "Still right…" and "Ask for a revision…".
  4. She clicks "Still right…". The dialog, "What follows": "Set the next review", "Move to Reviewed: still right"; "Deciding is your electronic signature: “I have reviewed this document and it is still right”". She types her passphrase and clicks "Still right: sign and decide".
  5. SOP-120: APPROVED. The block "After “Still right”", Ines Doucet, "1 automation ran": "Set the next review: ✓ done". Details: Review by, a year from today. The strip lights Reviewed: still right.
- callouts:
  - [Automation] "Its yearly review, already in her list" on the row "Review a controlled document that is due: SOP-120 Receiving inspection"
  - [Person decides] "Still right, or ask for a revision" on the buttons "Still right…" and "Ask for a revision…"
  - [Person decides] "Ines confirms it, and signs" on "Deciding is your electronic signature"
  - [Automation] "Next review set: a year from today" on "Set the next review"
- narration: "The third check is the calendar. Receiving inspection has been in force for a year... so its review came round to its owner: Ines. If something had to change, she'd ask for a revision, and Schooner would open one. But it's still right. So she says so, and signs... and Schooner sets the next review, a year from today."
- backed by: modules/dms/workflows/dms-periodic-review.toml (`[trigger]`: each approved document whose `review_by` is before today and not yet asked for; `[[start.do]]` "Note that the review was asked for"; the gate `review`: role document-author, `assign_to = "{{record.owner}}"`, `signer = "person"`, meaning "I have reviewed this document and it is still right", `due = "14d"`, `escalate_to = "document-controller"`; edge `confirm`: "Set the next review", `review_by = "{{run.today + 1y}}"`; edge `revise`: `revise_asked = true`); dms-review.toml edge `revision-asked` ("Open the revision its periodic review asked for"); tests/test_module_workflows.py `test_a_controlled_documents_periodic_review_confirms_it_or_asks_for_a_revision_and_never_moves_it`. Walk.out steps 9, 12 and 13. SOP-120 is one of the demo's dated records: no other document of the demo is past its review date.

## Scene 6: Proposed obsolete

- sign in as: ines
- page: Documents (/views/dms-documents), then QN-031 Quality notice: heat, smoke or a burn > "Propose making it obsolete…"
- shots:
  1. The lower third goes. The document's strip returns, Approved lit. QN-031: APPROVED. Under "Linked here", Training records 1: "QN-031 Quality notice: heat, smoke or a burn, revision 1: Ken Boudreau", OVERDUE. (The block above the buttons, "After “Taken under control”", is the import's, as on every imported document. It is in frame and not boxed.)
  2. Its text: "If anyone tells you a SpiroLite got hot, smoked or burned someone, tell quality the same day. In force until SOP-110 says so."
  3. She clicks "Propose making it obsolete…". The dialog: "QN-031 Quality notice: heat, smoke or a burn: from APPROVED to PROPOSED OBSOLETE."
  4. In "Why make it obsolete" she types: "Replaced by SOP-110 revision 5." "Who does “Decide whether to make the document obsolete”": she chooses Omar Haddad.
  5. She clicks "Propose making it obsolete". QN-031: PROPOSED OBSOLETE, at "Decide whether to make the document obsolete", Omar Haddad, given, not yet taken, with its due date. The strip lights Proposed obsolete.
- callouts:
  - [Person decides] "Ines proposes it, and says why" on the field "Why make it obsolete"
  - [Rule] "Retiring a document is a signed decision" on the status line, at "Decide whether to make the document obsolete"
  - [Automation] "In Omar's list, with its due date" on the status line, at "Omar Haddad"
- narration: "That leaves the notice Ken never read. It was a stopgap: in force until the procedure said the same thing. Now revision five does. So Ines proposes making the notice obsolete, and says why. She can't retire it herself: that's a signed decision, and it goes to the document controller."
- backed by: Document.toml (the hand move "Propose making it obsolete", from draft or approved, `asks` and `requires` "Why make it obsolete"; the reason is written only by that move, `by = "move"`); dms-review.toml edge `proposed-obsolete` and the gate `retire` ("Decide whether to make the document obsolete": role document-controller, `signer = "person"`, meaning "I make this document obsolete", `due = "5d"`, `escalate_to = "document-controller"`); the "Who does …" choice: practicehub/web/server.py `_assign_selects`. "Now revision five does": SOP-110 revision 5, with the heat sentence, approved off camera in scene 3's prep (the first video's moves). Walk.out step 14. QN-031 is one of the demo's dated records: no other document of the demo has been replaced by another.

## Scene 7: Obsolete

- sign in as: omar (Omar Haddad, Regulatory and quality manager): the switch from Ines is a cut
- page: Your work (/), then QN-031 > "Make obsolete…"
- shots:
  1. Omar's Your work, Ready for you: the row "Control a document: QN-031 Quality notice: heat, smoke or a burn, Document controller, Omar Haddad given, not yet taken", with its due date.
  2. He opens it. Decide: "Make obsolete…" and "Keep it…". The panel "What changed since the version in use": "Why make it obsolete", "+ Replaced by SOP-110 revision 5."
  3. He clicks "Make obsolete…". The dialog, "What follows": "Withdraw the training still waiting", "Move to Obsolete"; "Deciding is your electronic signature: “I make this document obsolete”". He types his passphrase and clicks "Make obsolete: sign and decide".
  4. QN-031: OBSOLETE, and the strip lights it. Under its text: "A Controlled document that is Obsolete is not edited. It is kept as it is."
  5. The block "After “Make obsolete”", Omar Haddad, "1 automation ran": "Withdraw the training still waiting: ✓ done". Under "Linked here", Ken's reading reads WITHDRAWN.
- callouts:
  - [Automation] "Already waiting in his list" on the row "Control a document: QN-031 Quality notice: heat, smoke or a burn"
  - [Person decides] "Omar decides, and signs" on "Deciding is your electronic signature"
  - [Rule] "Obsolete: kept, and out of use" on the note "A Controlled document that is Obsolete is not edited. It is kept as it is."
  - [Automation] "The reading Ken still owed: withdrawn" on "Withdraw the training still waiting"
- narration: "So the decision is waiting in Omar's list. He reads her reason, agrees... and signs. The notice is obsolete: kept exactly as it was, and out of use. And Schooner withdraws the reading Ken still owed. No one gets chased to read a dead document."
- backed by: dms-review.toml edge `obsolete` ("Withdraw the training still waiting": `dms.withdraw-training`, reason "the document was made obsolete") and state `obsolete`; modules/dms/pack.py `act_withdraw_training` (every reading still waiting is withdrawn; what was read is kept); Document.toml (`locked` includes obsolete; nothing leaves it); TrainingRecord.toml (the move "Withdraw", `by = "workflow"`, `requires = ["withdrawn_because"]`); tests/test_dms_training.py `test_making_a_document_obsolete_withdraws_the_training_still_waiting_and_keeps_what_was_read`. Walk.out step 15: Ken's reading of QN-031 Withdrawn, "the document was made obsolete"; on the track the automation says "Withdrew 1 training record."

## Scene 8: Nobody kept a list

- sign in as: omar
- page: Training (/views/dms-training), then Ken's reading of QN-031 > History, then Documents (/views/dms-documents) and SOP-120 Receiving inspection, then the Documents board again, then Settings > Track (/track)
- shots:
  1. The strip is gone. The Training view, framed from its tiles: "Still to read 1", "Overdue 0"; Ken Boudreau, "SOP-110 Complaint handling", "Revision 5 · (thirty days on) · To read".
  2. Ken's reading of QN-031, History tab: the move "Not read by its due date → Overdue", automation, "Mark it overdue and tell the document's owner: ✓ done"; under it "Moved → Withdrawn", "the document was made obsolete".
  3. SOP-120 Receiving inspection, Details: Review by, a year from today.
  4. The Documents board: under Obsolete, "Quality notice: heat, smoke or a burn, QN-031 · Revision 1".
  5. The Track, opened for the first time: the banner "The track verifies: … events, each chained to the one before, every signature valid."
- callouts:
  - [Automation] "New to the role: asked, with a date" on Ken's card "SOP-110 Complaint handling"
  - [Automation] "Late: marked, and its owner told" on the move "Not read by its due date"
  - [Automation] "Reviewed today. Next: a year on." on the Details row "Review by"
  - [Automation] "Retired, and kept" on the card "Quality notice: heat, smoke or a burn" under Obsolete
  - [Rule] "Each event chained to the one before" on the banner "The track verifies"
- narration: "So, a year from now, when the auditor asks... Who's new, and have they read it? What was late, and who was told? When was it last reviewed? What was retired, and why? It's all on the record. Nobody kept a list... and nobody set a reminder."
- backed by: modules/dms/views/dms-training.toml ("Still to read", "Overdue", "Still to read, by person"); thirty days: modules/dms/pack.py `DAYS = 30` and `ask`; a training record's History: practicehub/journey.py (the move "Overdue" made by dms-training-due's automation, and the move "Withdraw" by dms-review's); SOP-120's Review by set by "Set the next review" (scene 5); modules/dms/views/dms-documents.toml (the board, by status); why it was retired is on the notice, "Why make it obsolete" (scene 6); practicehub/track.py (`append`: each event's hash covers the one before; `verify`); the banner: practicehub/web/server.py `page_track`. Walk.out step 16: the board reads Obsolete 1; the Training view reads Still to read 1, Overdue 0; `practicehub verify` passed on 1227 events (out/v3/dms/counts-b.txt).

## Scene 9: Who did what

- sign in as: none (a story card)
- page: a story card (recap)
- shots:
  1. Recap card. Title: "What came round by itself". Three columns build in turn. People: "1 review confirmed", "1 retirement proposed", "1 retirement signed off", "1 role given". The agent: "None in this one". The hub: "Ran 3 morning checks", "Asked 1 new reader", "Chased 1 late reading", "Brought 1 review round", "Withdrew 1 reading".
  2. The line under them: "Nothing was left to memory."
- callouts:
- narration: "So, who did what? Ines confirmed one review, and proposed one retirement. Omar signed it off. Ruth gave one role. No agent in this one. And Schooner did the rest: it asked the new reader, chased the late one, brought the review round on its day... and withdrew a reading nobody owed any more. Nothing was left to memory."
- backed by: counted from the walk's track by out/v3/dms/count.py, events 1158 to 1224 (from Ruth giving Ken the role to the notice made obsolete; out/v3/dms/counts-b.txt). People: 1 role given (Ruth, member.roles_changed, #1158); 2 signed decisions by 2 people: Ines, "still right" on SOP-120 (#1191), and Omar, "make obsolete" on QN-031 (#1213); 1 retirement proposed (Ines, approved to Proposed obsolete, #1201). Agents: 0 events. The hub: 3 of its own morning schedules fired (dms-training-ask, dms-training-due, dms-periodic-review); 1 reader asked (Ken, SOP-110 revision 5, as Complaint handler, #1168); 1 reading marked overdue (#1177), with 2 notices (to Ken, and to Ines as the notice's owner); 1 review started (#1163) and its next one set (#1193); 1 reading withdrawn (Ken's of QN-031, "the document was made obsolete", #1215); 5 automations in all, 3 pieces of work put in a named person's list. The automations are the `[[edge.do]]` and `[[start.do]]` entries of the dms workflows (docs/workflows.md).

## Scene 10: Close

- sign in as: none (end card)
- page: a story card (close)
- shots:
  1. End card: "Schooner" / "Agents prepare. People decide. Schooner does the rest." Under it: [CTA line: owner supplies; blank until then]
- callouts:
- narration: "Schooner. Agents prepare. People decide... Schooner does the rest."
- backed by: the series' close; no new claim.

## UI gaps

- The shipped demo cannot record scenes 4 to 8 as it stands: it has no reading past its due date, no document past its review date and no document another replaced. The three dated records are being added to the pack's demo (see "before recording"); until then out/v3/dms/standin.py writes them on a scratch hub, and the pipeline cannot run it.
- Being fixed in the product before the final recording (FIX-CORE.md, FIX-PACKS.md): a reading will carry its due date in Your work; "New training record" will no longer be offered under a document's training records; the periodic review's page will no longer show the hub's hidden note ("Review asked for") under "What changed since the version in use"; a due badge will read the full days. The directions box the rows, blocks and status lines, not their words, and the narration says "a due date", never the number.
- The morning's checks say what they did only on the Track: "Ask whoever has not been asked to read a document in force: Asked 1 person to read 4 documents in force." counts the documents it looked at, not the readings it made (it made one). No shot shows the Track's lines.
- "Not filled in: File, What changed, Days to read it" still shows on QN-031, also once it is obsolete and nothing can be filled in. It is true, and the callouts box other rows.
- The Training view's line under its title still shows. Scenes 4 and 8 frame the view from its tiles, which leaves it out.
- After the notice is obsolete and Ken's reading withdrawn, his reminder ("Overdue: read QN-031 …") and Ines's notice stay in their Notices until each acknowledges it. No shot shows either list after scene 4.
- The Track's banner gains a second sentence when the page was opened before ("This view checked the events after …"). Scene 8 is the first time it is opened.
- "Ask for a revision…" is on screen in scene 5 as a button only, and the review's state "Revision asked for" is never reached: the narration says what it would do.

## Open questions

- The three dated records: until they are merged into the pack's demo, this video cannot be recorded or rehearsed past scene 3. Once they are, their titles are what the directions look for (SOP-120 Receiving inspection; QN-031 Quality notice: heat, smoke or a burn; Ken's reading of it, due the day before the install).
- Scene 3's prep acts the whole of the first video off camera, both readings included, so the Training view in scenes 4 and 8 shows Ken alone. With only the revision and its approval, Ines and Omar would each have revision 5 still to read in the same view. Is acting the readings too what is wanted?
- Scene 8 adds a shot to the four asked for: Ken's reading of QN-031, History tab, for "What was late, and who was told?" (the Training view no longer lists the late reading once it is withdrawn, and the board and Review by answer the other questions). Keep it?
