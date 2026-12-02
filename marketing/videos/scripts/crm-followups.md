# Keeping in touch: follow-ups and consent that look after themselves

- slug: crm-followups
- length: 183 s (3:03) on the timeline (tools/sentences.py, the voice's own timing: Kokoro af_heart, pace 1.5, holds included), well under 6:00
- pack: tidewater-crm (the overlay in packs/tidewater-crm: accounting-office with the crm module; Tidewater Chartered Professional Accountants and its relationships demo)
- audience: partners and office managers at a small accounting firm who keep follow-ups in a spreadsheet, and worry about Canada's anti-spam law
- promise: nothing about keeping in touch depends on someone remembering: a follow-up comes round on its date with a draft ready, a named person sends it, no marketing email is queued without consent, a refusal comes straight back to a person with the reason, and a consent about to lapse is flagged while there is time to renew it.
- story: STORY.md, video 8, second half. The walk is a follow-up (crm-follow-up, brought round by crm-follow-up-due) from Logged to sent and Logged again; a second one the hub refuses, from Not sent to Logged; and a lapsing consent (crm-consent-expiry) from To renew to Renewed. The first half, an enquiry to a client, is scripts/crm.md.
- before recording: a fresh demo install of its own, from an empty state folder (`init --pack tidewater-crm --demo` on a scratch database: `--force` drops the configured one). Set every person's passphrase: Anne signs in with hers and signs nothing in this half. The hub runs as a firm runs it, without `--dev`, and with its clock off (`--tick-interval 0`), so the morning's check runs when the walk reaches it: one tick, off camera, in scene 4's prep. A daily schedule fires at the first tick after 07:00 by the practice's clock (Atlantic time), so the take is recorded after 07:00 there. Agents run on the real model, one agent at a time and only the relationship agent, before scene 5, and the recording cuts while it works. Scenes 3 to 7 are one walk, recorded in order; a second take needs a fresh install. No portal. The address bar stays out of frame. The stage strip changes with the workflow: scenes 2 to 6 read Logged, Being followed up, To send, Not sent; scene 7 reads To renew, Renewed; it is down for the proof. On a fresh install the meeting is INTR-1, the call INTR-2 and Raj Pillai CON-2. The walk log is out/v3/crm/walk.md.

## Scene 1: The problem

- sign in as: none (a story card)
- page: a story card (problem)
- shots:
  1. Problem card. Title: "Keeping in touch." Four lines build as they are named: "Who to call back, and when: a spreadsheet." "A date is missed. Nobody notices." "A marketing email, to someone who never agreed to one." "It can break Canada's anti-spam law."
  2. The foot line comes up under them, on the last sentence: "A spreadsheet. Whoever remembers."
- callouts:
- narration: "Most of a small firm's work comes from people it already knows. So keeping in touch matters... and it usually lives in a spreadsheet: who to call back, and when. Miss a date, and nobody notices. And there's a second trap. Send a marketing email to someone who never agreed to one... and you can break Canada's anti-spam law. What if Nova kept the dates... and checked the consent?"
- backed by:
  - the spreadsheet and the missed date are the series brief's (STORY.md, video 8), the series' framing of work done by hand; each is answered by a part of the walk: the dates by scenes 3 to 5 (the hub waits for the date, and brings it round), the consent by scenes 6 and 7 (the refusal, and the consent renewed before it lapses)
  - the anti-spam law: modules/crm/module.toml, its header ("A commercial message to a contact goes only with recorded consent (Canada's anti-spam law, CASL)"). "Can break", not "breaks": the video says what the hub checks, and gives no legal advice

## Scene 2: Keeping in touch, as a workflow

- sign in as: anne (Anne Saulnier, CPA, Partner)
- page: Settings > Workflows > Follow up an interaction (/workflows/crm-follow-up)
- shots:
  1. The workflow page, under the practice's name in the top bar ("Tidewater Chartered Professional Accountants settings"): its title, "Follow up an interaction", and its summary.
  2. Down the diagram, "Where it stops, and how it moves on", a stage a sentence: Logged, "Wait for the follow-up date"; Being followed up, "Draft the follow-up", marked AI; To send, "Send the follow-up", Relationship manager; under it "Send it by email" and "Email the contact", whose "if it fails" leads to Not sent.
  3. The stage strip comes up across the top as the workflow is named, nothing lit yet: Logged, Being followed up, To send, Not sent.
- callouts:
  - [Automation] "It waits for its date" on the Logged state box ("Wait for the follow-up date")
  - [Agent at work] "An agent may draft it" on the Being followed up state box ("Draft the follow-up", marked AI)
  - [Person decides] "A person sends it" on the To send state box ("Send the follow-up")
  - [Rule] "No consent: it comes back, not sent" on the Not sent state box
- narration: "This is Tidewater, an accounting firm in Nova Scotia, on Nova. Keeping in touch is a workflow here too. A follow-up waits for its date. An agent drafts it. And a person sends it... if Nova agrees they may be written to."
- backed by:
  - an accounting firm in Nova Scotia: packs/accounting-office/pack.toml `[practice]` (`name = "Tidewater Chartered Professional Accountants"`, `jurisdiction = "Nova Scotia, Canada"`); packs/tidewater-crm/pack.toml (`base = "accounting-office"`, `modules = ["crm"]`)
  - a workflow here too: modules/crm/workflows/crm-follow-up.toml (states `logged`, `follow-up`, `to-send`, `not-sent`); docs/workflows.md "States and edges"
  - a follow-up waits for its date: state `logged`, work `due` (`kind = "wait"`, "Wait for the follow-up date")
  - an agent drafts it: state `follow-up`, work `draft` (`role = "follow-up-drafter"`, `skill = "crm-follow-up-draft"`); the page marks it AI and lists it under "Agents may do" (practicehub/web/server.py `page_workflow`)
  - a person sends it: state `to-send`, work `send` (`persons_only = true`, role relationship-manager)
  - if the hub agrees they may be written to: edge `emailed`, `email` (`action = "message.send"`, `purpose = "commercial"`, `on_fail = "not-sent"`); practicehub/outbox.py `Hub.consent_problem`; the workflow's own summary on the page ("A commercial message goes only to a contact whose consent to it holds (CASL): the hub refuses it otherwise, and the follow-up is then Not sent until its owner follows it up another way or says it is not needed")

## Scene 3: Logged: a follow-up waits for its date

- sign in as: anne (Anne Saulnier, CPA, Partner)
- page: sidebar Views > Follow-ups due (/views/crm-follow-ups), then the meeting (INTR-1 [interaction one])
- shots:
  1. "Follow-ups due", before the morning's check has run: "Due now 2", the call and the meeting with Harbour Community Credit Union, dated the day itself and the day before; "Due in the next 7 days 1". The strip lights Logged.
  2. Click the meeting's date. INTR-1, the meeting "Annual partnership review…": LOGGED at "Wait for the follow-up date". Details: "When" (a Monday two weeks back), "Spoke with Ines Arsenault · Member services manager", "Follow up on" (the day before).
- callouts:
  - [Rule] "The date is kept on the meeting" on the row "Follow up on"
  - [Automation] "Nova waits for the date" on "Wait for the follow-up date"
- narration: "Two weeks ago, Anne met a credit union the firm works with... and set a date to follow up. Not in a calendar. The date's on the meeting itself, and Nova is watching it."
- backed by:
  - the meeting, two weeks ago, with a date to follow up: modules/crm/pack.py `demo()` (a meeting with Harbour Community Credit Union, a partner organisation, 14 days back, spoke with Ines Arsenault, `follow_up` the day before the install, logged by the lead); modules/crm/types/Interaction.toml (`part_of = "with"`; field `follow_up`, "Follow up on")
  - the hub is watching it: modules/crm/workflows/crm-follow-up.toml `[start]` to = "logged"; state `logged`, work `due` (`kind = "wait"`, "Wait for the follow-up date", until the date is marked as asked for)
  - the view: modules/crm/views/crm-follow-ups.toml ("Due now": the follow-up date has come and it is not followed up)

## Scene 4: The date comes round

- sign in as: anne (Anne Saulnier, CPA, Partner)
- page: INTR-1, after the morning's check (the recording is cut while the hub's clock is run once: `practicehub tick`)
- shots:
  1. INTR-1: BEING FOLLOWED UP at "Draft the follow-up", "Waiting for Follow-up drafter", and its due badge ("Due in 1d"). The strip lights Being followed up.
  2. One block, the move the hub made by itself: "After “Follow up”", by automation (the gear, not a person), "Moved on by itself, 2 automations ran". Under its header the sentence on the wait that ended, not boxed: "“Wait for the follow-up date” was over when it was changed by “Follow-up dates that have come”." Then its two lines, each as it is named: "Note the date it is followed up for: ✓ done", "Find the owner and whom to write to: ✓ Anne Saulnier, CPA follows it up with Ines Arsenault · Member services manager." (the contact a link). The run that noted the date ("The follow-up date came", "Note that the follow-up was asked for") is in the History tab, scene 8.
- callouts:
  - [Automation] "Each morning, by Nova itself" on the block's header line, "After “Follow up”" … "Moved on by itself, 2 automations ran"
  - [Automation] "It found the owner, and the recipient" on "Find the owner and whom to write to"
  - [Agent at work] "The draft goes to the relationship agent" on the status line ("Draft the follow-up", "Waiting for Follow-up drafter")
- narration: "Each morning, Nova checks which dates have come. This one has. So it finds who owns the relationship, and whom to write to... and hands the relationship agent a note to draft. It moved on by itself... and no person started any of it."
- backed by:
  - each morning: modules/crm/workflows/crm-follow-up-due.toml (`schedule = "daily 07:00"`, `for_each = "Interaction"`, where the follow-up date has come and is not marked; `[start]` "The follow-up date came", `asked`: "Note that the follow-up was asked for"); a daily schedule fires once a day, at the first tick after its time by the practice's clock: practicehub/engine.py `Engine.tick`, `_slot`
  - this one has: the demo's date is the day before the install, so the date is real on any recording day (STORY.md: shown from demo records whose dates have already come)
  - who owns the relationship, and whom to write to: crm-follow-up.toml edge `asked` (`taken`: "Note the date it is followed up for"; `who`: `action = "crm.follow-up-who"`, "Find the owner and whom to write to"); modules/crm/pack.py `follow_up_who` (the owner of whom it was with, else who logged it; the person spoken with, else the contact)
  - hands the relationship agent a note to draft: state `follow-up`, work `draft` (`role = "follow-up-drafter"`, `skill = "crm-follow-up-draft"`, `risk = "low"`, `due = "1d"`); the Relationship agent in modules/crm/pack.py `demo()`
  - it moved on by itself, and no person started any of it: the block is headed by "automation" and says "Moved on by itself, 2 automations ran" (practicehub/activity.py `record_activity`; practicehub/web/record_work.py `_activity_html`; a move the hub makes when a wait ends heads its own block); the run the morning's check started is "Follow-up dates that have come", by the hub (History)

## Scene 5: A draft, then a person

- sign in as: anne (Anne Saulnier, CPA, Partner)
- page: Your work (/), then INTR-1 > "Send it by email…", then Ines Arsenault (CON-1) and back (the recording is cut while the real relationship agent runs)
- shots:
  1. Anne's Your work, Ready for you: INTR-1 and INTR-2, each "Follow up an interaction", its due badge, Anne Saulnier, CPA, "given, not yet taken". The strip lights To send.
  2. Open INTR-1: TO SEND at "Send the follow-up". "Draft by Relationship agent": a subject and a body, in frame and not held to read.
  3. Click "Send it by email…". The dialog: "What follows", then "Email the contact", "Mark it followed up", "Move to Logged", "Wait for the follow-up date". At the end of the body she types her name. Click "Send it by email: done". Lower third from Your work to the end of the scene, so it is read before the send: "Demonstration. No email leaves Nova."
  4. As the send's sentence ends, click "Ines Arsenault · Member services manager" (Spoke with), so "Her contact gave consent on a signed form" is said over her page: "Consent to commercial messages Express", "How consent was given Signed partner form".
  5. Back to INTR-1: LOGGED, "Follow up an interaction, 2nd time", at "Wait for the follow-up date". The block "After “Send it by email”": "Email the contact", waiting to be sent; "Mark it followed up", done. The strip lights Logged again (from the click): the follow-up is back where it began.
- callouts:
  - [Automation] "In her list by name, draft ready" on the INTR-1 row in "Ready for you"
  - [Agent at work] "The relationship agent drafted it" on "Draft by Relationship agent"
  - [Person decides] "Anne reads it, and sends it" on the button "Send it by email: done"
  - [Rule] "Consent on record: a signed form" on Ines Arsenault's row "How consent was given"
  - [Automation] "Queued, marked done, waiting again" on the block "After “Send it by email”"
- narration: "When Anne opens her list, it's there, with a draft ready. She reads it, adds her name, and sends it. Her contact gave consent on a signed form... so Nova queues the email, marks the follow-up done, and waits for the next date."
- backed by:
  - in her list: crm-follow-up.toml state `to-send`, work `send` (`assign_to = "{{who.owner}}"`, `persons_only = true`, `due = "2d"`, `escalate_to = "relationship-manager"`); the owner is Harbour Community Credit Union's (`account_owner`, the lead: modules/crm/pack.py `demo()`)
  - with a draft ready: work `draft` and edge `drafted`; `review_of = "draft"` (Subject and Body start from it); modules/crm/skills/crm-follow-up-draft.toml ("A person reads, edits and sends it; you do not send anything"); tests/test_crm.py `test_a_due_follow_up_goes_to_the_owner_an_agent_drafts_and_a_person_sends`
  - her contact gave consent on a signed form: the demo's Ines Arsenault (`consent = "express"`, `consent_source = "Signed partner form"`); modules/crm/types/Person.toml `[consent]` (express lasts until withdrawn)
  - the hub queues the email, marks the follow-up done, and waits for the next date: edge `emailed` (`email`: `message.send`, `purpose = "commercial"`, to `who.to`; `done`: "Mark it followed up", only once the email is queued; to `logged`, where the next run waits: "Follow up an interaction, 2nd time")

## Scene 6: The one the hub refuses

- sign in as: anne (Anne Saulnier, CPA, Partner)
- page: INTR-2 [interaction two], the call, from Your work
- shots:
  1. INTR-2, the call "Asked about a referral card for new members.": TO SEND, "Spoke with Dana Comeau · Branch lead". Click "Send it by email…", then "Send it by email: done".
  2. INTR-2: NOT SENT at "The follow-up email was not sent", Anne Saulnier, CPA. The block "After “Send it by email”": "Email the contact", did not go through, and the reason beside it, "Dana Comeau · Branch lead has no consent to commercial messages on record". The strip lights Not sent. Hold.
  3. As "says no." ends, click "Dana Comeau · Branch lead" (Spoke with) in Details. Her page, for "Nobody ever recorded Dana's consent": "Not filled in Consent to commercial messages, Consent given on, How consent was given, Consent withdrawn on". Back to INTR-2.
  4. Under the block: "Followed up another way…" and "No follow-up needed…". Click "Followed up another way…". The dialog: "What follows", then "Mark it followed up", "Move to Logged", "Wait for the follow-up date". Click "Followed up another way: done".
  5. INTR-2: LOGGED at "Wait for the follow-up date". The block "After “Followed up another way”": "Mark it followed up", done. The strip lights Logged.
- callouts:
  - [Rule] "No consent on record: nothing is sent" on the block "After “Send it by email”", with the reason
  - [Automation] "Back with Anne, as Not sent" on the status line (NOT SENT, "The follow-up email was not sent", Anne Saulnier, CPA)
  - [Person decides] "Anne follows up another way" on the button "Followed up another way: done"
  - [Automation] "Marked done, and waiting again" on the block "After “Followed up another way”"
- narration: "The next one's to Dana [DAY-nuh], at the same credit union. Same kind of draft, same click. But this time Nova says no. Nobody ever recorded Dana's consent, so the email is never queued. And the follow-up isn't lost: it comes straight back to Anne, as Not sent, with the reason. So she phones Dana instead... and says so."
- backed by:
  - nobody ever recorded Dana's consent: Dana Comeau has no consent fields in modules/crm/pack.py `demo()` ("Dana has no consent on record, anywhere"); tests/test_crm.py `test_the_demo_s_refused_follow_up_is_to_someone_with_no_consent_anywhere`
  - the hub says no, and the email is never queued: practicehub/outbox.py `Hub.consent_problem` ("… has no consent to commercial messages on record"), asked by `message.send` before anything is queued; tests/test_crm.py `test_a_follow_up_to_a_contact_without_consent_is_refused_and_the_person_told` (no outbox row; the reason in words, with no action's name)
  - it comes straight back to Anne, as Not sent, with the reason: crm-follow-up.toml edge `emailed`, `email` (`on_fail = "not-sent"`); state `not-sent`, work `answer` ("The follow-up email was not sent", `assign_to = "{{who.owner}}"`, `persons_only = true`, `due = "2d"`); docs/workflows.md "A failure that must not move the record on"; she is also sent a notice that says why
  - she phones Dana instead, and says so: edge `another-way-instead` ("Followed up another way": `done-instead`, "Mark it followed up"; to `logged`); the other way out is `not-needed-instead` ("No follow-up needed")

## Scene 7: A consent about to lapse

- sign in as: anne (Anne Saulnier, CPA, Partner)
- page: Your work (/), then Raj Pillai (CON-2 [contact two]) > "Express: they said yes…", then Settings > Workflows > Implied consent lapsing
- shots:
  1. Anne's Your work, Ready for you: the row CON-2, "Implied consent lapsing", "Raj Pillai · Executive director", Anne Saulnier, CPA, "given, not yet taken". The strip changes to: To renew (lit), Renewed.
  2. Open it. Raj Pillai's page, at "Renew consent, or let it lapse". The block "After “Flagged”", by automation: "Flag the contact". Details: "Consent to commercial messages Implied"; "Consent given on" (two years back, less eighteen days); "How consent was given Sponsorship agreement"; "Consent implied consent lapses" and its date, eighteen days on.
  3. Under "Do it": "Express: they said yes…", "Implied: a new dealing renews it…", "Let it lapse…". Click "Express: they said yes…". Given on: the day. How it was given: "Said yes on a call with Anne". Click "Express: they said yes: done". Lower third from the dialog until the cut to the workflow: "Illustration only. Nothing here is legal advice."
  4. The block "After “Express: they said yes”": "Record the consent", done. Details: "Consent to commercial messages Express", the day, "Said yes on a call with Anne". The strip lights Renewed.
  5. "Let it lapse" is no longer offered on Raj's page, so the last sentence cuts to the workflow's own page (Settings > Workflows > Implied consent lapsing, /workflows/crm-consent-expiry): its summary, "… Once it lapses, the hub refuses commercial messages to them.", and the diagram's "Let it lapse" to Left to lapse.
- callouts:
  - [Automation] "Flagged this morning, by Nova" on the block "After “Flagged”"
  - [Rule] "Implied consent lasts two years" on the row "implied consent lapses"
  - [Person decides] "Anne records that he said yes" on the button "Express: they said yes: done"
  - [Automation] "His record now says express" on the block "After “Express: they said yes”"
  - [Rule] "Lapsed: Nova refuses" on the workflow's summary, "Once it lapses, the hub refuses commercial messages to them"
- narration: "And Nova looks ahead. Raj's [Rahj's] consent is the implied kind: it came with a sponsorship agreement, nearly two years ago... and it's about to lapse. This morning Nova flagged it, and put it in Anne's list. She asks him. He says yes. So she records it: express consent, the date, and how he gave it. Let it lapse, and Nova would refuse the next marketing email."
- backed by:
  - the implied kind, from a sponsorship agreement, nearly two years ago, about to lapse: modules/crm/pack.py `demo()` (Raj Pillai: `consent = "implied"`, given two years less 18 days before the install, `consent_source = "Sponsorship agreement"`); modules/crm/types/Person.toml `[consent]` (`lasts = { express = "", implied = "2y" }`)
  - this morning the hub flagged it, and put it in Anne's list: modules/crm/workflows/crm-consent-expiry.toml (`schedule = "daily 07:00"`, `for_each = "Person"`, implied consent that lapses within 30 days; `[start]` "Flagged", `flag`: "Flag the contact"; state `to-renew`, work `renew`: "Renew consent, or let it lapse", `assign_to = "{{record.account_owner}}"`, `persons_only = true`); tests/test_crm.py `test_implied_consent_lapsing_within_30_days_is_flagged_for_its_owner`
  - she records it: edge `express` ("Express: they said yes"; `record-consent`: "Record the consent", which writes consent express, its date and its source, and clears the flag)
  - let it lapse, and the hub would refuse: edge `lapse` ("Let it lapse"); `Hub.consent_problem` ("… implied consent (given …) lapsed on …"); the workflow's summary ("Once it lapses, the hub refuses commercial messages to them")
  - what counts as consent is the firm's to decide with its advisers: the hub records what Anne enters and checks it; the lower third says this is an illustration

## Scene 8: The record wrote itself

- sign in as: anne (Anne Saulnier, CPA, Partner)
- page: INTR-1's History tab, then INTR-2's History tab, then Settings > Outbox, then Settings > Track
- shots:
  1. The strip is down for the proof. INTR-1, History. Across the top, its stages; the legend of its marks (a person, an agent, a service, automation). Down the list as the sentence names them: "The follow-up date came", by automation; "Draft the follow-up", done, Relationship agent; "Send the follow-up", done, Anne Saulnier, CPA: "Send it by email".
  2. A cut to INTR-2, History, at "Send it by email" to NOT SENT, "did not go through": "Email the contact" and the reason, "Dana Comeau · Branch lead has no consent to commercial messages on record".
  3. A cut to the Outbox (Settings > Outbox, the page /outbox): its one row from the walk, the follow-up to Ines Arsenault, "Waiting for the connector"; none to Dana. Above it, the page's own words: "A commercial message whose consent no longer holds is refused, not delivered."
  4. A cut to the track (Settings > Track, the page /track): "The track verifies: … events, each chained to the one before, every signature valid."
- callouts:
  - [Automation] "Written as it happened" on the History list, from "The follow-up date came" down
  - [Rule] "The refusal is on the record too" on the line "did not go through" and its reason
  - [Rule] "Checked again when it's delivered" on the Outbox's sentence "refused, not delivered"
  - [Rule] "Each entry chained to the one before" on the track's banner, "The track verifies"
- narration: "And nobody wrote any of this down. Each follow-up carries its own history: the date that came round, the agent's draft, what Anne sent. The refused email is on record too, with the reason. Consent is checked twice: when a message is queued, and again when it's delivered. And every entry is chained to the one before."
- backed by:
  - each follow-up carries its own history: practicehub/journey.py `Hub.record_journey` (the stages across the top; each stage's work, marked by who did it; each move with its automations under it); docs/workflows.md "What the record page shows of a move"
  - the refused email is on record, with the reason: the same History on the interaction ("A move that did not go through stays in the stage it was tried from, with what went wrong")
  - consent is checked twice: practicehub/outbox.py, its header ("checked when the message is queued and again when it is delivered, so a withdrawal in between stops it") and `_refuse_if_no_consent`; tests/test_crm.py `test_a_follow_up_email_refused_at_delivery_shows_on_the_interaction_linked_to_the_outbox`. The second check is said and boxed on the Outbox's own sentence, not acted out
  - every entry is chained to the one before: practicehub/track.py (`append`: each event's hash covers the one before; `verify` checks the chain and the signatures); the Track page's banner (practicehub/web/server.py `page_track`)

## Scene 9: Who did what

- sign in as: none (a story card)
- page: a story card (recap)
- shots:
  1. Recap card. Title: "Keeping in touch". Three columns build in turn. Anne: "1 follow-up sent", "1 phone call instead", "1 consent renewed". The agent: "2 drafts". The hub: "Brought 3 dates round", "Found each owner", "Checked consent on 2 emails", "Refused 1 it couldn't send".
  2. The line under them: "None of it depended on anyone remembering."
- callouts:
- narration: "So, who did what? Anne sent one follow-up, made a phone call instead of the other, and renewed one consent. An agent drafted both messages. And Nova did the rest: it brought the dates round, found who owned each relationship, checked consent on every email... and refused the one it couldn't send. None of it depended on anyone remembering."
- backed by:
  - every number is counted from the walk as recorded, by marketing/videos/out/v3/crm/count.py, from the hub's own track and runs, on the meeting's, the call's and Raj Pillai's runs (this half has no enquiry); the card's numbers are counted again from the final recording's hub
  - Anne: the steps a person finished (`item.completed` by a person): "Send the follow-up" on the meeting ("Send it by email"), "The follow-up email was not sent" on the call ("Followed up another way"), "Renew consent, or let it lapse" on Raj Pillai ("Express: they said yes"). Her first move on the call, "Send it by email", is the one the hub refused; it is not counted as a follow-up sent
  - 2 drafts: the two steps an agent finished, "Draft the follow-up" on the meeting and on the call
  - brought 3 dates round: the three runs the morning's tick started (two follow-up dates, one lapsing consent); found each owner: "Find the owner and whom to write to", done on each follow-up
  - checked consent on 2 emails, refused 1: the two `message.send` of "Send it by email", one queued (to Ines Arsenault), one refused (to Dana Comeau: "has no consent to commercial messages on record")

## Scene 10: Close

- sign in as: none (end card)
- page: a story card (close)
- shots:
  1. End card: "Nova" / "Agents prepare. People decide. Nova does the rest." Under it: [CTA line: owner supplies; blank until then]
- callouts:
- narration: "Nova. Agents prepare. People decide... Nova does the rest."
- backed by: the series' close; no new claim.

## UI gaps

Seen again on the fixed build (crm 12, commit 6b1f626) on 2026-11-30, on a fresh scratch tidewater-crm install and in the voiced rehearsals. Fixed since Part A, and filmed as they now read: the due badge counts full days ("Due in 1d", "Due in 2d"); Raj's renewal is due the day his consent lapses ("Due in 17d"); both renewals ask for the date and how it was given; the Not sent step no longer sends Anne to the Outbox; the titles read "Meeting: …" and "Call: …"; "Due now" keeps each date on one line; Your work names the step that is waiting.

- Scene 4: "Find the owner and whom to write to: ✓" was followed by the meeting's summary, not what it found. Fixed (crm 12, commit 6b1f626): it reads "✓ Anne Saulnier, CPA follows it up with Ines Arsenault · Member services manager.", here and in the History. The box goes round the step's bold words only.
- Scene 4: under the block's header, the wait's sentence now names the daily run that ended it (commit fd086ab): "“Wait for the follow-up date” was over when it was changed by “Follow-up dates that have come”." Not boxed: the box goes round the header line and the two automations.
- A contact has no stage of its own, so "To renew" and "Renewed" show only in its History; the stage strip carries them in scene 7.

## Open questions

- The morning's tick. Scene 4's prep runs it (`tick = true`); a take after 07:00 Atlantic time, installed the same day, starts the three runs. Not on the 1st of a month after 09:00: the accounting office's monthly "Open last month's close" would come round too, for the demo's bookkeeping client ("started 4 scheduled run(s)").
- "Consent is checked twice" is said in scene 8 and boxed on the Outbox's own sentence, not acted out: one refusal is acted out (Dana's), as STORY.md asks.
- The recap card's numbers are 2026-11-30's walk on the stand-in model, counted for this half alone. They are counted again by out/v3/crm/count.py from the final recording's hub.
