# The company wiki: a page you can trust

- slug: wiki
- length: 151 s (tools/sentences.py, the voice at pace 1.5, scenes back to back; scene 8's end hold adds 2 s, scene 3's hold on the mention list 1 s; Part A's rehearsal before the voice led was 249 s)
- pack: ironbound
- audience: operations and quality leads at a small maker who keep their how-tos in a wiki and never know whether a page is still right
- promise: a wiki page in Nova says when it was last checked and who signed for it: anyone can write on it and an agent answers from it, and when it falls behind, a workflow gives its check to a named owner with a due date, while people only decide and sign.
- story: STORY.md, video 7, its first half. The walk is one wiki page, Line clearance (WIKI-5), through its check (wiki-check), from Needs a check to Published. Its second half, the same page made a controlled procedure, is scripts/wiki-sop.md.
- before recording: a fresh ironbound demo of its own (`init --pack ironbound --demo`). Set every person's passphrase: Omar Haddad signs in scene 7. The wiki agent answers on the real model, in scene 4's preparation, off camera; the page is loaded again for it, because the reply does not arrive on an open page by itself. The pack file in scene 10 is an inset of the repository's file (no fetch, nothing signed). No tick is needed. The browser's address bar stays out of frame; switching person is a cut. The stage strip: Needs a check, Published.

## Scene 1: The problem

- sign in as: none (a story card)
- page: a story card (problem)
- shots:
  1. Problem card. Title: "It's on the wiki." Three lines build as they are asked: "Who wrote it?" and "When was it last checked?" together, then "Is it still how the work is done?"
  2. The foot line comes up under them, on the last sentence: "Trusted, until the day it's wrong."
- callouts:
- narration: "Ask anyone how the line is cleared between lots, and they'll tell you: it's on the wiki. And it is. But when was that page last checked? Is it still how the work is done? On most wikis, nobody knows. A page is written once... and trusted until the day it's wrong."
- backed by:
  - the how-to is the walk's own page, Line clearance, "how the line does things day to day, written together": packs/medical-device/pack.py `_wiki()`
  - who wrote it, when it was checked, whether it is still right, and "trusted until the day it's wrong" are the series' framing of a wiki kept by hand; no product claim

## Scene 2: A wiki that lives in the hub

- sign in as: ken (Ken Boudreau, Production lead)
- page: Views → Wiki (/views/wiki-home), then Line clearance in its tree (/WIKI-5)
- shots:
  1. The Wiki view: "Spaces and pages": Company handbook; under it How we work, with Line clearance under that; Onboarding; Reporting a complaint; each Published. Below: "Pages waiting for a check 0".
  2. Click Line clearance in the tree. The page opens: Line clearance, WIKI-5, PUBLISHED; Owner Omar Haddad; version 1; 0 signatures; and its four numbered steps.
  3. The cursor rests on Edit.
  4. It goes down to the line under the comment box: "an agent answers here (Wiki agent may read this page)".
  5. Back at the top, it rests on "Flag as out of date…". The stage strip comes up across the top, nothing lit: Needs a check, Published.
  6. It rests on the page's Owner, Omar Haddad.
- callouts:
- narration: "Here's a wiki that lives inside Nova. Anyone can write on a page. An agent answers questions from it. And when a page falls behind, a workflow gets it checked... by a named person, who signs."
- backed by:
  - a wiki inside the hub: packs/ironbound/pack.toml (`modules = ["wiki", "wiki-sop"]`); modules/wiki/views/wiki-home.toml ("Spaces and pages", "Pages waiting for a check")
  - anyone can write on a page: packs/medical-device/pack.py `_wiki()` (every active person is given wiki-editor); modules/wiki/module.toml `[grants.wiki-editor]` (`write = ["wiki"]`); modules/wiki/types/WikiPage.toml (`layout = "page"`; the Page field's `live = true`)
  - an agent answers questions from it: packs/ironbound/pack.toml member `wiki-agent` ("answers a person who mentions it in a comment on a wiki page, from what the page says"); the line under the box: practicehub/web/live_pages.py ("an agent answers here (… may read this page)")
  - a workflow gets it checked: modules/wiki/types/WikiPage.toml (transition "Flag as out of date"; `workflow = { id = "wiki-check", when = "record.status == 'needs-check'" }`); modules/wiki/workflows/wiki-check.toml
  - by a named person, who signs: wiki-check.toml work "Check the page is current" (`kind = "gate"`, `role = "wiki-owner"`, `signer = "person"`); practicehub/web/server.py `_assign_selects` ("It goes to this person, not to everyone who holds …")

## Scene 3: Ken asks the wiki agent

- sign in as: ken (Ken Boudreau, Production lead)
- page: Line clearance (/WIKI-5), at "Comments on the page"
- shots:
  1. The page's four steps; the cursor rests on them.
  2. Scroll to "Comments on the page". In "Comment on the page" Ken types "@wiki": a list offers "Wiki agent @wiki-agent agent".
  3. He takes it and types "who signs the line clearance?", and clicks Comment. His comment is in the thread: Ken Boudreau, the time, "Wiki agent who signs the line clearance?".
- callouts:
- narration: "Ken runs the line, and this page is how it clears a bench. He has a question... so he asks the wiki agent, right on the page."
- backed by:
  - Ken asks on the page: packs/ironbound/pack.toml lines 18-21 and member `wiki-agent`; practicehub/mentions.py `Mentions.answerers`; the mention list: practicehub/web/live_pages.py
  - the question is the earlier script's, which the real model answered from step 4 of the page (out/v3/wiki/walk.md)

## Scene 4: It answers from the page

- sign in as: ken (Ken Boudreau, Production lead)
- page: Line clearance (/WIKI-5), at "Comments on the page", loaded again once the agent has answered
- shots:
  1. Off camera, the wiki agent answers on the model; the page is loaded again. The reply is under Ken's comment: Wiki agent, with the agent's mark, and the time. Its words are on screen for about three seconds and are not read aloud.
  2. The line under the comment box: "Write @ to mention a person or an agent: they are told in their inbox, and an agent answers here (Wiki agent may read this page)."
  3. Back at the top of the page, the cursor on step 2: "Check the flow calibrator's calibration label is in date."
- callouts:
  - [Agent at work] "The wiki agent answers from the page" on the first line of the reply, "Wiki agent" with its mark and the time
  - [Rule] "It reads the wiki, and nothing else" on the line under the comment box, "an agent answers here"
- narration: "It answers in the thread, from what the page says. It reads the wiki and nothing else. So its answer is only as good as the page."
- backed by:
  - the agent answers in the thread: practicehub/mentions.py `Mentions.reply`; practicehub/agents/runner.py `AgentRunner.answer_mention`
  - from what the page says: practicehub/mentions.py `Mentions.context` (it is given the record and the thread, read again as itself); practicehub/models.py `REPLY_SYSTEM` ("Never invent facts that are not in the context"; "You only reply. You change no record, you never sign")
  - it reads the wiki and nothing else: its one role is wiki-reader (packs/ironbound/pack.toml), whose grant is `read = ["wiki"]` (modules/wiki/module.toml `[grants.wiki-reader]`); tests/test_medical_device.py `test_the_company_s_wiki_agent_answers_a_person_who_mentions_it_on_a_page_and_reads_nothing_else`
  - only as good as the page: the same context; the page as installed names only the flow calibrator (packs/medical-device/pack.py `_wiki()`)
  - on the stand-in model the reply is the runner's own "I can't answer this" line; the final recording uses the real model, and the script never quotes it

## Scene 5: Flagged: the check goes to a wiki owner

- sign in as: ken (Ken Boudreau, Production lead)
- page: Line clearance (/WIKI-5) → "Flag as out of date…"
- shots:
  1. Top of the page. The cursor rests on step 2: "Check the flow calibrator's calibration label is in date."
  2. Ken clicks "Flag as out of date…" (beside Archive). The dialog: "Line clearance: from PUBLISHED to NEEDS A CHECK." Under it, "Who does “Check the page is current” (Check a wiki page)": the list offers Omar Haddad and Ruth Comeau; he chooses Omar Haddad. "It goes to this person, not to everyone who holds Wiki owner."
  3. He clicks "Flag as out of date". The page reads: WIKI-5, NEEDS A CHECK, at Check the page is current, Omar Haddad, given, not yet taken, Due in 7d. Beside the version: "a workflow moves it to Published, Archived". The stage strip lights Needs a check.
- callouts:
  - [Rule] "Work goes to a named person" on "Who does “Check the page is current”"
  - [Automation] "The check is Omar's, with a date" on the page's status line, "given, not yet taken" (its label below the line, clear of the strip)
- narration: "And this page is behind: the line checks its torque driver now, too. So Ken flags it, and picks the wiki owner who'll check it: Omar, the quality manager. No AI does the next part: the automation is the workflow itself. The check is in Omar's name now... with a due date."
- backed by:
  - the page is behind: the story's premise; the demo's line does use a torque driver (packs/medical-device/pack.py `demo`: equipment "Torque driver", used for "WI-210 housing screws") and the page as installed names only the flow calibrator (`_wiki()`)
  - flagging starts its check: modules/wiki/types/WikiPage.toml (transition "Flag as out of date"; `workflow = { id = "wiki-check", when = "record.status == 'needs-check'" }`); modules/wiki/workflows/wiki-check.toml `[start]` to = "needs-check"
  - Ken picks the wiki owner: wiki-check.toml work "Check the page is current" (`role = "wiki-owner"`); docs/workflows.md "Work goes to a person, chosen where it is set going"; practicehub/web/server.py `_assign_selects`; the wiki owners are the policy owners, Omar and Ruth (packs/medical-device/pack.py `_wiki()`)
  - no AI in it: the work names no skill, and the workflow page reads "Agents may do: nothing" (practicehub/web/server.py `page_workflow`)
  - with a due date: wiki-check.toml (`due = "7d"`); practicehub/engine.py `Engine._route`, `Engine._due_by`; late, someone other than its holder is told (`Engine.tick`, `Engine.alert`)

## Scene 6: A fix isn't a check

- sign in as: ken (Ken Boudreau, Production lead)
- page: Line clearance (/WIKI-5) → Edit
- shots:
  1. Ken clicks Edit. The page opens in its editor: "Editing Line clearance", Saved, Visual and Markdown, Close and Update. He clicks at the end of step 2 and types " And the torque driver's." The bar reads "Saved for everyone".
  2. He clicks Update. Back on the page, step 2 reads "Check the flow calibrator's calibration label is in date. And the torque driver's.", and the page is at version 3.
  3. The status line still reads NEEDS A CHECK, at Check the page is current, Omar Haddad.
- callouts:
  - [Rule] "Still flagged: a fix isn't a check" on the status, "Needs a check" (its label below the line, clear of the strip)
- narration: "Ken knows the bench, so he fixes the step himself: here, everyone can write on a page. But look at the status... his fix doesn't clear the flag. Only a wiki owner's check does."
- backed by:
  - he writes on the page, saved as he types: modules/wiki/types/WikiPage.toml (`layout = "page"`; the Page field's `live = true`); practicehub/web/live_pages.py `live_routes`; practicehub/web/assets.py (the editor's "Saved as you type, for everyone in the page"; Update: "Save a version now and stop editing")
  - here, everyone can write on a page: packs/medical-device/pack.py `_wiki()` (every active person is given wiki-editor); modules/wiki/module.toml `[grants.wiki-editor]` (`write = ["wiki"]`)
  - his fix doesn't clear the flag; only the check does: modules/wiki/types/WikiPage.toml lines 81-82 ("A flagged page is put back or archived only by its check, a wiki owner's signed decision"); tests/test_module_workflows.py `test_a_flagged_page_is_walked_by_its_check_and_each_flag_is_one_pass`

## Scene 7: The check, signed

- sign in as: omar (Omar Haddad, Regulatory and quality manager): the switch from Ken is a cut
- page: Your work (/), then Line clearance (/WIKI-5) → "Confirm it is current…"
- shots:
  1. Omar's Your work: an Urgent band (3) at the top, then Ready for you (10); the page scrolls to the row WIKI-5, "Check the page is current", Due in 7d, "Check a wiki page: Line clearance", Wiki owner, Omar Haddad, given, not yet taken. It is the one row there given to him by name.
  2. He opens it. The page at its work: "Check the page is current". Decide: "Confirm it is current…" and "Archive…". Below, step 2 with Ken's fix. The cursor rests on "Archive…".
  3. He clicks "Confirm it is current…". The dialog: What follows: "Note when it was checked", "Move to Published". "Deciding is your electronic signature: “I have checked this page is current”, over exactly what this step shows you." He types his passphrase in "Your passphrase, to sign" and clicks "Confirm it is current: sign and decide".
  4. The page reads PUBLISHED. The block "After “Confirm it is current”", Omar Haddad, the time, "1 automation ran": "Note when it was checked: ✓ done". Above it: Last checked, today's date; version 5; 1 signature. The stage strip lights Published, both chips ticked.
- callouts:
  - [Automation] "Already in his list, due date set" on the row "Check a wiki page: Line clearance"
  - [Person decides] "Omar checks the page, and signs" on "Deciding is your electronic signature"
  - [Automation] "Nova noted when it was checked" on the block "After “Confirm it is current”"
- narration: "Nobody had to tell Omar: the check is already in his list, with its due date. He reads the page, with Ken's fix. He could archive it... it's right, so he confirms it, and signs with his passphrase. The move carries its own automation: Nova notes the day it was checked. Now the page says it's current... and who says so."
- backed by:
  - already in his list, with its due date: wiki-check.toml (work `check`: `role = "wiki-owner"`, `due = "7d"`), given to the person Ken picked (practicehub/engine.py `Engine._route`)
  - confirm or archive: wiki-check.toml (edges "Confirm it is current" to published and "Archive" to archived; the work's `instructions`)
  - his signature, with his passphrase: wiki-check.toml (`kind = "gate"`, `signer = "person"`, `meaning = "I have checked this page is current"`); practicehub/web/server.py `page_decide` ("What follows", "… sign and decide"), `_sign_prompt`, `_confirm_signer`
  - the move carries its own automation: wiki-check.toml edge "Confirm it is current", `[[edge.do]]` "Note when it was checked" (`checked = "{{run.today}}"`); the block is practicehub/activity.py `Hub.record_activity`
  - the page says it's current, and who says so: WikiPage.toml field `checked` ("Last checked"); its `[[signature]]` "I have checked this page is current"

## Scene 8: The page says so itself

- sign in as: omar (Omar Haddad, Regulatory and quality manager)
- page: Line clearance (/WIKI-5), its History tab; then Views → Wiki (/views/wiki-home); then Settings → Track (/track)
- shots:
  1. The stage strip goes down. Omar clicks the page's History tab; it opens with the History's own strip in the middle of the frame: PUBLISHED › NEEDS A CHECK › PUBLISHED.
  2. In one frame: the row "Last checked", today's date; under the page's steps, the History. PUBLISHED, created (the hub's mark: the demo made the page). "Flag as out of date → NEEDS A CHECK", by hand, Ken Boudreau. Under NEEDS A CHECK: "“Check a wiki page” began", Ken Boudreau; "Changed Page: Edited by Ken Boudreau"; Omar Haddad, "Check the page is current", decided: “Confirm it is current”, signed; "Changed Last checked". Then "Confirm it is current → PUBLISHED", Omar Haddad, with "Note when it was checked: ✓ done" and "Move to Published: ✓ done"; PUBLISHED, where it is now.
  3. The Wiki view: every page Published; "Pages waiting for a check 0".
  4. After the last sentence, the track: the banner "The track verifies: … events, each chained to the one before, every signature valid."
- callouts:
  - [Automation] "Checked today: the date the check wrote" on the row "Last checked"
  - [Person decides] "Signed by Omar, on the page" on the History's row "Check the page is current … signed"
  - [Rule] "Any wiki editor can flag it" on the History's move "Flag as out of date → Needs a check, by hand, Ken Boudreau"
  - [Automation] "Each flag starts its check again" on the History's row "“Check a wiki page” began"
  - [Automation] "Flagged pages wait here for their check" on "Pages waiting for a check"
  - [Automation] "Every move, on the audit trail" on the banner "The track verifies"
- narration: "So is the page right? It says so itself: checked today, and signed by Omar. The next time it falls behind, anyone can flag it... and Nova sends it round again. Nobody keeps a list of pages to review."
- backed by:
  - checked today: WikiPage.toml field `checked` ("Last checked"), written by wiki-check.toml edge "Confirm it is current", `[[edge.do]]` "Note when it was checked" (`checked = "{{run.today}}"`)
  - signed by Omar: the History lists the decision with its signer and "signed" (practicehub/journey.py `Hub.record_journey`; practicehub/web/journey_pages.py), and the Signatures tab the signature itself; WikiPage.toml `[[signature]]` "I have checked this page is current"; wiki-check.toml (`signer = "person"`)
  - anyone can flag it: WikiPage.toml transition "Flag as out of date" names no role (whoever may change the page); every active person is a wiki-editor (packs/medical-device/pack.py `_wiki()`); on the History, Ken (a wiki editor, not an owner) made the flag, by hand
  - the hub sends it round again: WikiPage.toml (`workflow = { id = "wiki-check", when = "record.status == 'needs-check'" }`: each flag starts the check again); the History's "“Check a wiki page” began" under the flag; tests/test_module_workflows.py `test_a_flagged_page_is_walked_by_its_check_and_each_flag_is_one_pass`
  - nobody keeps a list: modules/wiki/views/wiki-home.toml ("Pages waiting for a check": the wiki-check work open or claimed); the work itself is in the owner's list, with its date (wiki-check.toml `due = "7d"`)
  - the audit trail: practicehub/track.py (`append`: each event's hash covers the one before; `verify`)

## Scene 9: Who did what

- sign in as: none (a story card)
- page: a story card (recap)
- shots:
  1. Recap card. Title: "One page, checked and signed". Three columns build in turn. People: "Ken: 1 question, 1 flag, 1 fix"; "Omar: 1 check, 1 signature". The agent: "1 answer, from the page". The hub: "Routed 1 check to a named owner"; "Set 1 due date"; "Noted when it was checked"; "Wrote the audit trail".
  2. The line under them: "A page you can trust."
- callouts:
- narration: "So, who did what? Ken asked, flagged and fixed. Omar checked, and signed. An agent answered a question. And Nova did the rest: it sent the check to a named owner with a due date, noted the day it was done... and wrote it all down."
- backed by:
  - every number is counted from this half's own stretch of the track, on a rehearsal's hub, by out/v3/wiki/split_facts.py (its report: out/v3/wiki/split-facts.md)
  - Ken: 1 question (`comment.added` on WIKI-5), 1 flag (the move Published to Needs a check, by hand), 1 fix (`record.updated` of the page's body)
  - Omar: 1 signature, the only event in the stretch that carries a person's signature ("I have checked this page is current")
  - 1 answer: `mention.answered` by an agent (on a rehearsal's hub it is the stand-in's "I can't answer this" reply: see UI gaps; the final build's real model answers)
  - routed 1 check, 1 due date: the one piece of work given to a named person in the runs this half started (wiki-check's "Check the page is current", to Omar Haddad, `due = "7d"`)
  - noted when it was checked: `action.ran` of step `checked`, "Note when it was checked" (`record.update` setting `checked` to the day; modules/wiki/workflows/wiki-check.toml, an `[[edge.do]]` of "Confirm it is current")
  - counted on the clean rehearsal of 2026-11-30: 21 events from Ken's comment to the run's end, the track verifying (out/v3/wiki/split-facts.md)
  - none of it bolted on: the automation is the workflow's own `[[edge.do]]` entry (docs/workflows.md "States and edges")

## Scene 10: The company added the wiki

- sign in as: omar (Omar Haddad, Regulatory and quality manager)
- page: Settings → Practice (/settings/practice), at "Who the practice is"
- shots:
  1. "Who the practice is": Kind medical device; Pack "ironbound: a custom overlay on the medical-device pack, version 4".
  2. An inset at the right shows the company's own pack file, packs/ironbound/pack.toml, from its first line ("A custom overlay: it changes only what it says here"), with two lines lit: `base = "medical-device"` and `modules = ["wiki", "wiki-sop"]`. It stays up while the narration says the shared pack didn't change.
  3. On the last sentence the inset goes. Below, "Its modules, and why each is here": Document control, Quality, Inventory and Product lifecycle, "the medical-device pack builds on it"; Wiki, "the ironbound overlay adds it; Wiki to SOP builds on it"; Wiki to SOP, "the ironbound overlay adds it".
- callouts:
  - [Rule] "An overlay on the shared pack" on the Pack line, "a custom overlay on the medical-device pack"
  - [Rule] "Two of these, added by this company" on the table "Its modules, and why each is here"
- narration: "One more thing. The medical device pack doesn't come with a wiki. This company added it, in its own pack file... and the shared pack didn't change for anyone else. One core, a pack, and modules on top."
- backed by:
  - the medical device pack doesn't come with a wiki: packs/medical-device/pack.toml (`requires = ["dms>=9", "qms>=9", "inventory>=12", "plm>=9"]`: no wiki); its demo writes the wiki pages only where the WikiPage type is installed (packs/medical-device/pack.py `_wiki()`: `if not hub.record_type("WikiPage"): return`)
  - this company added it, in its own pack file: packs/ironbound/pack.toml (`base = "medical-device"`, `modules = ["wiki", "wiki-sop"]`); shown by practicehub/web/server.py `page_practice` ("Its modules, and why each is here", from practicehub/pack.py `module_reasons`) and `_pack_facts` ("a custom overlay on the medical-device pack"); tests/test_medical_device.py `test_the_practice_says_it_is_an_overlay_on_its_pack_and_why_each_module_is_here`
  - the shared pack didn't change: packs/ironbound/pack.toml lines 1-4 ("A custom overlay: it changes only what it says here"); docs/customizing.md, "2. Your own practice on a shipped pack: an overlay"
  - one core, a pack, modules on top: docs/customizing.md, sections 2 and "5. A capability any practice can install: a module"; modules/wiki/module.toml and modules/wiki-sop/module.toml (an overlay module "knows nothing about any one practice")

## Scene 11: Close

- sign in as: none (end card)
- page: a story card (close)
- shots:
  1. End card: "Nova" / "Agents prepare. People decide. Nova does the rest." Under it: [CTA line: owner supplies; blank until then]
- callouts:
- narration: "Nova. Agents prepare. People decide... Nova does the rest."
- backed by: the series' close; no new claim.

## UI gaps

- **The wiki agent's reply does not arrive on an open page.** Eight seconds after the agent answered, Ken's open page still showed only his comment; it showed after a reload. Scene 4 runs the agent in its preparation and opens on the page loaded again.
- Fixed since Part A, and on camera now: the due badge reads the full days ("Due in 7d", C1); the page's History credits the hub with the page it made and ends where the page is (fx-wikihist), so scene 8 proves the walk on it; only the signed check writes "Last checked" (fx-wikicheck: the page shows no Last checked until then).
- **A callout on a record's status line sits where the stage strip is.** Scenes 5 and 6 place those labels below the line (`place = "below"`).
- **Omar's Your work is crowded.** An Urgent band of three (Ken's overdue QN-031 reading, escalated to him, and two adverse-event reviews) sits above ten rows ready for him; the walk's row is the only one given to him by name. Scene 7's box scrolls it into view.
- **The stand-in can't answer the wiki agent's mention.** In a rehearsal the wiki agent escalates ("No agent can do this step; a person must") and its reply reads "I can't answer this: … A person should look." Only the medical-device pack's complaint and MDR skills have a stand-in (packs/medical-device/pack.py `STANDINS`). Scene 4 boxes the reply's by-line, never its words, so the shot holds; the final build runs the real model, whose answer should be checked before the sweep. A stand-in entry for the wiki agent's mention would make rehearsals read right (a pack fix).
- **A mention typed off camera never forms.** When scene 3 is played off camera (`--scenes` without 3), the recorder fills the comment box, so "@wiki" never becomes a mention and scene 4's prep finds no reply. Rehearse scene 4 with scene 3 on camera.

## Open questions

- **The track's banner in scene 8 has no words of its own.** The narration ends on "Nobody keeps a list of pages to review."; the banner is held after it, with its callout, by an end hold of 2 s (`hold = 3` at pace 1.5). Drop it, or keep it as the proof's last frame?
- **The wiki agent's real answer.** The question is the earlier script's ("who signs the line clearance?"); the final recording should confirm the real model answers it from step 4, and the script never quotes it.
