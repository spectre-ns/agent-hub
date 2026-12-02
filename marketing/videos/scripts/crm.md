# From a first question to a client: nothing left to memory

- slug: crm
- length: 310 s by the build's own count (tools/sentences.py: words / 2.5 + 0.3 s a sentence, with its pauses; the words alone about 270 s); the clean loose rehearsal of 2026-11-30 ran 397 s, 82 s of it page loads on a loaded machine (each scene within about 1 s of its plan without them); scene 9's signing has since gone into a cut, and its own clean rehearsal ran 33 s (from 53)
- pack: tidewater-crm (the overlay in packs/tidewater-crm: accounting-office with the crm module; Tidewater Chartered Professional Accountants and its relationships demo)
- audience: partners and office managers at a small accounting firm who keep enquiries in a shared inbox and type a new client in again by hand
- promise: nothing between a first question and a client waits on someone finding the time: the portal files the enquiry, an agent reads it and drafts a reply, a named person answers and decides, consent is checked before the reply is queued, and Won opens the client and its engagement, with nothing typed twice, for a partner to accept and sign.
- story: STORY.md, video 8, first half. The walk is an enquiry (crm-enquiry) from New to Won, and what Won opens, the client and its engagement, up to a partner's signed acceptance (engagement: Waiting for a partner to accept it, to Writing the letter, and no further). The follow-ups and consent are the second half: scripts/crm-followups.md.
- before recording: a fresh demo install of its own, from an empty state folder (`init --pack tidewater-crm --demo` on a scratch database: `--force` drops the configured one). Set every person's passphrase; only Anne signs on camera, once (scene 9). The hub and the portal run as a firm runs them, without `--dev`, and the hub's clock is off (`--tick-interval 0`); this half needs no tick. Agents run on the real model, one agent at a time and only the enquiry agent, and the recording cuts while it works: once before scene 2 (the demo's own waiting enquiry is read, so Sam's is alone in New), and once before scene 5. A pass of every agent would let the documents agent write Doucette Fisheries' engagement letter. Scenes 3 to 9 are one walk, recorded in order; a second take needs a fresh install. The address bar stays out of frame; switching from the portal to Anne is a cut. The stage strip changes with the workflow: it is down on the portal (scene 3); scenes 2 and 4 to 8 read New, To answer, Contacted, Qualified, Won; from the end of scene 8 it reads the engagement's, Waiting for a partner to accept it, Writing the letter, Sent to the client, Signed, In progress; scene 10 the enquiry's again, every chip ticked, until it comes down for the track. On a fresh install the enquiry is ENQ-7, the client CLI-14 (TW-0014) and the engagement ENG-23. The walk log is out/v3/crm/walk.md.

## Scene 1: The problem

- sign in as: none (a story card)
- page: a story card (problem)
- shots:
  1. Problem card. Title: "A question comes in." Four lines build as they are named: "It waits in a shared inbox." "Someone reads it, and works out what he needs." "Someone checks who he is." "If he says yes, someone types him in again."
  2. The foot line comes up under them, on the last sentence: "One inbox. Whoever finds the time."
- callouts:
- narration: "Sam runs a lobster boat out of Yarmouth [YAR-muth]... and his books are a shoebox. So one night, he writes to an accounting firm. At most small firms, that message sits in a shared inbox until a partner finds the time... to read it, work out what he needs, check whether he's already a client, and write back. And if he says yes, someone types him in all over again. What if none of that waited on anyone?"
- backed by:
  - Sam, his boat and his books are the walk's own enquiry (scene 3: "I run a lobster boat out of Yarmouth. My books are a shoebox. Could you do my bookkeeping each month?")
  - the four jobs are the series brief's (STORY.md, video 8), and each is answered by a part of the walk: the inbox by scenes 3 and 4 (the portal files it), the reading and sorting by scene 5 (the agent's kind, service and urgency), checking who he is by scene 5 (the agent's "On file", from the firm's own records), typing him in again by scene 8 (Won opens the client from what the enquiry knew). The shared inbox and the partner's time are the series' framing of work done by hand; no product claim

## Scene 2: The same job, as a workflow you can read

- sign in as: anne (Anne Saulnier, CPA, Partner)
- page: Settings > Workflows > Answer an enquiry (/workflows/crm-enquiry)
- shots:
  1. The workflow page: its title, "Answer an enquiry", and what it is for.
  2. Down the diagram, "Where it stops, and how it moves on": New, with its task "Read the enquiry" marked AI; To answer, "Answer the enquiry", Relationship manager; then Contacted, Qualified and Won.
  3. On the way down, hold on the automations drawn on the moves: "Note what was read in it" under Read; "Email the reply" under "Send the reply by email"; "Open what it became" under Won.
  4. The stage strip comes up across the top as the five stages are named, nothing lit yet: New, To answer, Contacted, Qualified, Won.
- callouts:
  - [Agent at work] "An agent may do this step" on the New state box ("Read the enquiry", marked AI)
  - [Person decides] "Every other step is a person's" on the To answer state box ("Answer the enquiry")
  - [Automation] "Automations, written into the move" on the box "Email the reply" under "Send the reply by email"
- narration: "Here's the same job in Schooner, at Tidewater, an accounting firm in Nova Scotia. An enquiry is a workflow you can read: five stages, from New to Won. An agent reads each one first. People answer, and decide. And every move carries its own automations... written right here, in plain words."
- backed by:
  - an accounting firm in Nova Scotia: packs/accounting-office/pack.toml `[practice]` (`name = "Tidewater Chartered Professional Accountants"`, `jurisdiction = "Nova Scotia, Canada"`); packs/tidewater-crm/pack.toml (`base = "accounting-office"`, `modules = ["crm"]`)
  - five stages, from New to Won: modules/crm/workflows/crm-enquiry.toml states `new`, `to-answer`, `contacted`, `qualified`, `won` (its two side states, `not-sent` and `lost`, are drawn too and are not on this walk's path)
  - an agent reads each one first: state `new`, work `read` (`role = "enquiry-reader"`, `skill = "crm-enquiry-read"`); the page marks it AI and lists it under "Agents may do" (practicehub/web/server.py `page_workflow`)
  - people answer, and decide: works `reply`, `answer`, `qualify` and `win` are `persons_only = true`, role relationship-manager
  - every move carries its own automations, in plain words: each `[[edge.do]]` has a `title` ("Note what was read in it", "Note who owns it", "Email the reply", "Note its estimated value", "Open what it became"); docs/workflows.md "States and edges" (states hold work, edges carry automations)

## Scene 3: Sam asks, on the portal

- sign in as: none: the portal's public form (no sign-in)
- page: the portal's form "Ask about our services" (/ask/enquiry)
- shots:
  1. The portal's form, "Ask about our services": "Tell us what you need. Someone at the practice reads it and contacts you. You do not need to be a client."
  2. Filled at speed: Your name "Sam Doucette"; Your email "sam@doucettefisheries.example"; Your business or organisation "Doucette Fisheries"; What you would like to ask "I run a lobster boat out of Yarmouth. My books are a shoebox. Could you do my bookkeeping each month?"
  3. Hold on "What we may email you" ("we only ever write to you about what you asked, unless you ask for our news as well"). Its two choices are "Only a reply to this" and "A reply, and the practice's news (you can stop it at any time)"; the list is the browser's own, so it is not drawn open. He picks "Only a reply to this".
  4. Click Send. "Sent": "Thank you. We have your message, and someone at the practice will reply. We write to you only about what you asked, unless you asked for our news." No strip on the portal.
- callouts:
  - [Rule] "Sam chooses what the firm may email" on the "What we may email you" field
- narration: "It starts where Sam is: on the firm's portal. He says who he is, and what he needs. Then the form asks what the firm may email him: only a reply... or its news as well. He chooses only a reply... and sends it."
- backed by:
  - he asks on the firm's portal, without signing in: modules/crm/module.toml `[portal.asks.enquiry]` ("Ask about our services"; its fields, and `done`, the words of the Sent page); practicehub/portal.py `Portal.ask`; docs/portal.md "What anyone may ask"; tests/test_crm.py `test_the_portal_s_pages_offer_the_enquiry_form_and_send_it`
  - what the firm may email him: the ask's consent field (label "What we may email you", choices `implied = "Only a reply to this"`, `express = "A reply, and the practice's news (you can stop it at any time)"`, and its own help); only those two may be picked: tests/test_crm.py `test_the_portal_s_enquiry_form_files_an_enquiry_with_their_consent_once_its_member_may`
  - the footer under the form is the overlay's own privacy line (packs/tidewater-crm/pack.toml `[portal] privacy`), so it may show

## Scene 4: New: filed, and already moving

- sign in as: anne (Anne Saulnier, CPA, Partner): a cut from the portal
- page: sidebar Views > Pipeline (/views/crm-pipeline), then the card "Enquiry from Sam Doucette" (ENQ-7 [enquiry seven])
- shots:
  1. The Pipeline, "Enquiries by stage": its columns New, To answer, Not sent, Contacted, Qualified, Won and Lost. "Enquiry from Sam Doucette" is alone in New. The strip comes back, New lit.
  2. Click the card. ENQ-7: NEW at "Read the enquiry", "Waiting for Enquiry reader", and its due badge (a day).
  3. Details: "How it came in The portal's enquiry form"; "Consent to messages A reply only"; "How consent was given They asked through the portal's enquiry form on" and the day.
- callouts:
  - [Automation] "The portal filed it" on the card "Enquiry from Sam Doucette" in the New column
  - [Automation] "Its workflow started, with a due date" on the status line ("Read the enquiry" and its due badge)
  - [Automation] "His consent, kept on the enquiry" on the rows "Consent to messages" to "How consent was given"
- narration: "Nobody at the firm has seen it yet. But the portal has already filed it as an enquiry... with his consent on the record. And its workflow has started: the first step has a due date, and it isn't a person's."
- backed by:
  - the portal filed it as an enquiry: `[portal.asks.enquiry]` (`type = "Enquiry"`; `[portal.asks.enquiry.values]` gives its title and `source = "The portal's enquiry form"`); written as the portal's own member, which the demo gives the enquiry-intake role (modules/crm/pack.py `demo()`); its History reads "created by Client portal"
  - with his consent on the record: the ask's `today = ["received", "consent_date"]` and `consent_source = "They asked through the portal's enquiry form on {{today}}"`; modules/crm/types/Enquiry.toml fields consent ("A reply only"), consent_date, consent_source and its `[consent]`
  - its workflow has started: Enquiry.toml `workflow = { id = "crm-enquiry", when = "record.status == 'new'" }`; crm-enquiry.toml `[start]` to = "new"
  - the first step has a due date, and it isn't a person's: work `read` (`due = "1d"`, role enquiry-reader, which only the Enquiry agent holds: modules/crm/pack.py `demo()`); the badge: practicehub/web/server.py `_urgency`
  - the board: modules/crm/views/crm-pipeline.toml (a board of Enquiry grouped by status)

## Scene 5: The agent reads it first

- sign in as: anne (Anne Saulnier, CPA, Partner)
- page: ENQ-7, after the enquiry agent has worked it (the recording is cut while the real agent runs)
- shots:
  1. The strip lights To answer. ENQ-7: TO ANSWER at "Answer the enquiry", "Waiting for Relationship manager". The block "After “Read”" by Enquiry agent: "Note what was read in it".
  2. Scroll to "Draft by Enquiry agent". Hold on its first rows: Kind of enquiry, Service, Urgency, Looks like spam, On file. The Subject and Body under them are in frame, never held long enough to read, and not read aloud.
  3. The sidebar's last line: "PIPEDA (Personal Information Protection and Electronic Documents Act) · data stays in Canada".
- callouts:
  - [Agent at work] "The enquiry agent read it" on the block "After “Read”"
  - [Rule] "Suggestions only: a person decides" on the box "Draft by Enquiry agent" (the pointer goes down Kind of enquiry, Service and Urgency)
  - [Rule] "No price, no date, nothing sent" on the draft's "Body" row (the box, not its words)
  - [Rule] "The firm's own model, in Canada" on the sidebar line "data stays in Canada"
- narration: "It's an agent's. The enquiry agent works out what kind of enquiry this is, which of the firm's services it's about, and how soon it needs an answer. Then it drafts a reply. That's all it may do. It can't promise a price or a date, and it can't send a thing. And it runs on the firm's own model, in Canada."
- backed by:
  - kind, service, urgency, and a reply: modules/crm/skills/crm-enquiry-read.toml (kind; service, from the practice's services only; urgency; spam with why; match; subject; body); crm-enquiry.toml edge `read` (`noted` writes kind, service, urgency, spam, spam_reason: "Note what was read in it"); the firm's services: packs/accounting-office/pack.toml `[practice.crm] services`; tests/test_crm.py `test_the_agent_reads_kind_service_urgency_spam_and_a_match_and_drafts_a_reply`
  - they read in words: Enquiry.toml `service` (`choices_from = "crm-services"`) and the labels of `kind` and `urgency`; tests/test_crm.py `test_what_an_enquiry_is_about_is_said_in_words_wherever_it_shows`
  - it can't promise a price or a date: modules/crm/pack.py `guard_enquiry_read`, in `GUARDS` (a draft that names a price, a date, a day or a time, promises an outcome, or says something was sent is refused); tests/test_crm.py `test_a_draft_reply_promising_a_price_a_date_or_an_outcome_or_saying_it_was_sent_is_refused`
  - it can't send a thing: modules/crm/module.toml role enquiry-reader ("Reads; writes nothing, sends nothing") and `[grants.enquiry-reader]` (read only); the step that sends is a person's (`persons_only = true`); tests/test_crm.py `test_the_guard_refuses_an_agent_s_reading_and_the_agent_never_decides_lost_or_won`
  - the firm's own model, in Canada: packs/tidewater-crm/pack.toml `[models] hosted = []` ("every agent works on the firm's own model, in Canada, and a profile naming a model off the premises is refused"); the sidebar's line: practicehub/web/server.py `_residency_line`; tests/test_crm.py `test_tidewater_crm_s_hub_says_its_data_stays_in_canada`
  - that's all it may do (the callout: suggestions only): Enquiry.toml (`by = "workflow"` on kind, urgency, spam, spam_reason, match: "a suggestion only"); the reply step reads the draft and a person changes it (`review_of = "read"`)

## Scene 6: To answer: Anne owns it, and replies

- sign in as: anne (Anne Saulnier, CPA, Partner)
- page: Your work (/), then ENQ-7 > "Send the reply by email…"
- shots:
  1. Anne's Your work, Ready for you: the row ENQ-7, "Answer an enquiry", its due badge, "a person must do this", "Waiting for Relationship manager".
  2. Open it. Click "Send the reply by email…". The dialog: "What follows", then "Note who owns it", "Email the reply", "Move to Contacted", "Qualify the enquiry". Hold on the list.
  3. Owner: she picks herself from the list (it offers only the relationship managers, Anne Saulnier, CPA and Rob MacIntyre, CPA; the list is the browser's own, so it is not drawn open).
  4. Subject and Body hold the agent's draft. At the end of the body she types her name, and under it: "P.S. I'll call you tomorrow morning."
  5. Click "Send the reply by email: done". ENQ-7: CONTACTED at "Qualify the enquiry", Anne Saulnier, CPA. The block "After “Send the reply by email”": "Note who owns it", done; "Email the reply", waiting to be sent. The strip lights Contacted. Lower third from the click to the end of the scene: "Demonstration. No email leaves Schooner."
- callouts:
  - [Automation] "Already in her list, due date set" on the ENQ-7 row in "Ready for you"
  - [Automation] "What this move will set off" on the dialog's "What follows" list
  - [Rule] "Only a relationship manager can own it" on the "Owner" list
  - [Person decides] "Anne owns it, and sends the reply" on the button "Send the reply by email: done"
  - [Automation] "Owner noted, reply queued" on the block "After “Send the reply by email”"
- narration: "By the time Anne looks, the enquiry is in her list, with a due date. She's a partner, and a relationship manager. She chooses to send the reply... and before she commits, Schooner shows what that move will set off. She makes herself the owner... adds what the agent couldn't, when she'll call... and sends it. So Schooner notes the owner. It checks that Sam may be written to: he asked for a reply. And it puts the email in the outbox."
- backed by:
  - in her list, with a due date: crm-enquiry.toml state `to-answer`, work `reply` (role relationship-manager, `assign_to = "{{record.owner}}"`: its owner when it has one, else anyone with the role; `due = "2d"`, `escalate_to = "relationship-manager"`); the demo gives the role to Anne and Rob (modules/crm/pack.py `demo()`); practicehub/engine.py `Engine._route`
  - the hub shows what the move will set off: the dialog's "What follows" (practicehub/web/server.py `page_answer`, from `Engine.outcome_follows`): the automations of edge `send` and the work it leads to
  - she makes herself the owner: work `reply`, field `owner` (`type = "member"`, `roles = ["relationship-manager"]`, `required = true`); edge `send`, `owned` ("Note who owns it"); every later step is `assign_to = "{{record.owner}}"`
  - adds what the agent couldn't: `review_of = "read"` (Subject and Body start from the draft); the guard on the agent's draft is scene 5's; a person's own reply is hers to word
  - it checks that Sam may be written to: edge `send`, `email` (`action = "message.send"`, `purpose = "commercial"`, to the enquiry, `on_fail = "not-sent"`); practicehub/outbox.py `Hub.consent_problem`, asked when the message is queued (practicehub/engine.py `act_message_send`); Enquiry.toml `contact = "email"` and `[consent]` (`lasts = { express = "", implied = "6m" }`); tests/test_crm.py `test_the_reply_goes_through_the_outbox_only_if_they_may_be_written_to`
  - it puts the email in the outbox: the page says "waiting to be sent" and links the message; the demo has no mail connector, so nothing leaves (the lower third says so)

## Scene 7: Contacted, Qualified, Won

- sign in as: anne (Anne Saulnier, CPA, Partner)
- page: ENQ-7, its work "Qualify the enquiry", then "Win the enquiry"
- shots:
  1. ENQ-7 at CONTACTED. Click "Done…" on "Qualify the enquiry". The dialog: Estimated value ("what the work is worth to the practice in a year, if you know"). She types 3600 and clicks Done.
  2. ENQ-7: QUALIFIED at "Win the enquiry". The block "After “Qualified”": "Note its estimated value". Under it, "Won…" and "Lost…". The strip lights Qualified.
  3. Click "Won…". The dialog: "Enquiry from Sam Doucette: from QUALIFIED to WON. This is the step “Win the enquiry”." Became is left empty; keep its help out of frame. Click Won. The strip lights Won.
  4. Once it is Won, Lost is no longer offered: click "View workflow". The enquiry's own diagram, every stage "or: Lost", the way it came numbered, and LOST at the foot. It closes at the end of the scene.
- callouts:
  - [Person decides] "Anne says it's worth taking on" on the "Estimated value" field
  - [Rule] "Lost has to say why" on the LOST state, in the enquiry's diagram (shot 4)
  - [Person decides] "Won is a person's call" on the dialog's button "Won"
- narration: "She calls Sam, as promised. It's work the firm can take on... so she marks it qualified, with what it's worth in a year. Then Sam says yes. One click: Won. If he'd said no, Schooner would have asked her why."
- backed by:
  - qualified, with what it's worth: crm-enquiry.toml state `contacted`, work `qualify` (field `value`, "Estimated value"), edge `qualified` (`valued`: "Note its estimated value"); Enquiry.toml `value` (a decimal, kept to the cent)
  - one click, Won: Enquiry.toml `[[lifecycle.transition]]` to won (`from = ["qualified"]`, `screen = "won"`); crm-enquiry.toml work `win` (`persons_only = true`) and edge `won`
  - Lost asks why: Enquiry.toml transition to lost (`requires = ["lost_reason"]`, open from every stage before the end); tests/test_crm.py `test_an_enquiry_is_read_answered_qualified_and_won_and_a_lost_one_says_why`

## Scene 8: What Won opens

- sign in as: anne (Anne Saulnier, CPA, Partner)
- page: ENQ-7 at Won, then its Became: the client Doucette Fisheries (CLI-14, /clients/<its id>), then its engagement (ENG-23)
- shots:
  1. ENQ-7: WON. The block "After “Won”" by Anne Saulnier, CPA: "Open what it became", done, and (with the core's fix) the client and the engagement it opened. Details: "Became Doucette Fisheries". Under them: "An Enquiry that is Won is not edited. It is kept as it is."
  2. Click "Doucette Fisheries". The client's page, its head: "Doucette Fisheries", "Client number TW-0014" (the next number on the day), "Email sam@doucettefisheries.example", "Services Monthly bookkeeping".
  3. In "On this client", click "Engagements 1": "Bookkeeping 2026 · Doucette Fisheries", "WAITING FOR A PARTNER TO ACCEPT IT". In the same frame, under it: "Linked here", Enquiries 1, "Enquiry from Sam Doucette", WON.
  4. Click the engagement. ENG-23: WAITING FOR A PARTNER TO ACCEPT IT at "Accept the engagement", "Waiting for Partner (CPA)", and its due badge. The strip changes to the engagement's: Waiting for a partner to accept it (lit), Writing the letter, Sent to the client, Signed, In progress.
  5. At the right: "Started by “Won” on Enquiry from Sam Doucette".
- callouts:
  - [Automation] "Won opened what the firm set up" on the block "After “Won”"
  - [Automation] "A client, numbered by Schooner" on the client's head ("Client number", "Email", "Services")
  - [Automation] "Its engagement, opened with it" on the row "Bookkeeping 2026 · Doucette Fisheries"
  - [Automation] "Sent to a partner, with a due date" on the engagement's status line ("Accept the engagement", "Waiting for Partner (CPA)" and its due badge)
  - [Automation] "Started by Won, on Sam's enquiry" on "Started by “Won” on Enquiry from Sam Doucette"
- narration: "Now watch what that click set off. Schooner opened Sam's business as a client: its own number, his email, the service he asked about. Nothing was typed twice. It opened this year's bookkeeping engagement. And it sent that to the partners to accept, with a due date. What Won opens is the firm's own setting."
- backed by:
  - the hub opened Sam's business as a client, from what the enquiry knew: crm-enquiry.toml edge `won`, `opened` (`action = "crm.won"`, "Open what it became"); modules/crm/pack.py `won` (in `ACTIONS`); packs/accounting-office/pack.toml `[[practice.crm.won]]` id client (a Business named for `record.organisation`, with its email, phone, services and a note of the enquiry and their consent); Became points at it; tests/test_crm.py `test_won_opens_the_client_and_the_engagement_the_practice_sets_up`
  - its own number: packs/accounting-office/types/Client.toml `[number]` (`field = "client_number"`, `pattern = "TW-{seq:04}"`: given once by the hub, never written by hand)
  - this year's bookkeeping engagement: `[[practice.crm.won]]` id engagement (`when = "record.service in ['t1', 'bookkeeping', 't2', 'gst-hst', 'payroll']"`, service from the enquiry, `year = "{{enquiry.year}}"`)
  - sent to the partners to accept, with a due date: packs/accounting-office/types/Engagement.toml (`initial = "acceptance"`, its `workflow`); packs/accounting-office/workflows/engagement.toml state `acceptance`, work `accept` (`role = "partner"`, `persons_only = true`, `due = "3d"`)
  - the firm's own setting: the `[practice.crm]` keys are the pack's, and crm names none of its types (modules/crm/pack.py, its header); with nothing set, Became is picked by hand: tests/test_crm.py `test_won_with_what_it_became_picked_opens_nothing`

## Scene 9: A partner accepts: a client

- sign in as: anne (Anne Saulnier, CPA, Partner)
- page: the engagement "Bookkeeping 2026 · Doucette Fisheries" (ENG-23), then "Accept the engagement…"
- shots:
  1. ENG-23, as scene 8 left it: WAITING FOR A PARTNER TO ACCEPT IT, "Waiting for Partner (CPA)".
  2. Click "Accept the engagement…". The dialog: "Bookkeeping 2026 · Doucette Fisheries: from WAITING FOR A PARTNER TO ACCEPT IT to WRITING THE LETTER."
  3. "Acceptance: what the partner considered", typed at speed: "No conflict. A sole owner's monthly books: we have the people and the time."
  4. "Moving it is your electronic signature: “I accept this engagement for the firm”". She ticks "I have read it, and I sign it" and types her passphrase. Cut: her click on "Accept the engagement" and the signed move are off camera (they took 15-25 s on a loaded machine, the dialog still all the while).
  5. ENG-23: WRITING THE LETTER at "Write the engagement letter", "Waiting for Document clerk". Details: "Accepted by Anne Saulnier, CPA", "Accepted on" and the day. At the right: "SIGNATURES 1 on this version". The strip lights Writing the letter; the chips after it are the rest of its own workflow: the letter sent, signed, in progress. Lower third, from here to the end of the scene (over the dialog it would cover the tick box and the passphrase): "Fictional firm and client. Illustrative decision."
  6. On the last two sentences: "Started by “Won” on Enquiry from Sam Doucette", then the client's banner, "Client number TW-0014".
- callouts:
  - [Person decides] "A partner accepts, and signs" on "Your passphrase, to sign"
  - [Automation] "Stamped: who accepted it, and when" on the rows "Accepted by" and "Accepted on"
- narration: "Taking on a client is a partner's decision... and a signed one. Anne's a partner, so it's hers to make. She says what she considered, and signs with her passphrase. From here, the engagement has a workflow of its own: the letter, Sam's signature, the books. A question on the portal... is now a client."
- backed by:
  - a partner's decision, and a signed one: engagement.toml summary ("A partner accepts it for the firm first, signed ... no letter goes out before") and work `accept`; Engagement.toml `[[signature]]` (`meaning = "I accept this engagement for the firm"`, `roles = ["partner"]`) and the transition "Accept the engagement" (`sign`, `asks`/`requires = ["acceptance_note"]`, `stamp = ["accepted_by", "accepted_on"]`)
  - Anne's a partner: packs/accounting-office/pack.toml member anne (`title = "Partner"`, `roles = ["partner"]`), the firm's only one
  - signs with her passphrase: practicehub/web/server.py `_sign_prompt` and `_confirm_signer` (every signature asks for the passphrase again; agents never sign); practicehub/track.py `append(signed=…)`
  - started by Won: the page's own line (docs/workflows.md "What the record page shows of a move": a started record's page says "Started by “<edge label>” on <record>")
  - a workflow of its own: engagement.toml (drafting: the documents agent writes the letter; proposed: the client signs on the portal; signed, active, closed). This video walks none of it past the acceptance

## Scene 10: The record wrote itself

- sign in as: anne (Anne Saulnier, CPA, Partner)
- page: ENQ-7's History tab, then Settings > Track (/track)
- shots:
  1. The strip is the enquiry's again, every chip ticked to Won. ENQ-7, History: across the top, NEW, TO ANSWER, CONTACTED, QUALIFIED, WON, and the legend of its marks (a person, an agent, a service, automation).
  2. Down the list as the sentence names them: "created by Client portal"; "Enquiry agent", "Read the enquiry", done; Anne's moves ("Send the reply by email", "Qualified", "Won"), each with its automations under it.
  3. The strip comes down. The track (Settings > Track, the page /track): "The track verifies: … events, each chained to the one before, every signature valid."
- callouts:
  - [Automation] "Written as it happened" on the History list, from "created by Client portal" down
  - [Rule] "Each entry chained to the one before" on the track's banner, "The track verifies"
- narration: "And nobody wrote any of this down. Sam's enquiry carries its own history: the portal that filed it, the agent that read it, each move Anne made, and every automation that ran... each entry chained to the one before."
- backed by:
  - the enquiry carries its own history: practicehub/journey.py `Hub.record_journey` (the stages across the top; each stage's work, marked by who did it; each move with its automations under it); docs/workflows.md "What the record page shows of a move"; the portal that filed it: the History's first line, "created by Client portal" (the portal's own member)
  - every entry is chained to the one before: practicehub/track.py (`append`: each event's hash covers the one before; `verify` checks the chain and the signatures); the Track page's banner (practicehub/web/server.py `page_track`)

## Scene 11: Who did what

- sign in as: none (a story card)
- page: a story card (recap)
- shots:
  1. Recap card. Title: "From a first question to a client". Three columns build in turn. People: "1 question", "4 decisions", "1 signature". The agent: "1 enquiry read", "1 reply drafted". The hub: "Filed the enquiry", "Routed 6 steps", "Checked consent on 1 email", "Opened the client and its engagement".
  2. The line under them: "Nothing was typed twice."
- callouts:
- narration: "So, who did what? Sam asked one question. Anne made the decisions that were hers: the reply, qualified, won, and accepting the client... and signed that one. An agent read the enquiry, and drafted the reply. And Schooner did the rest: it filed the enquiry, routed every step, checked Sam's consent, and opened the client and its engagement. Nothing sat in an inbox. Nothing was typed twice."
- backed by:
  - every number is counted from the walk as recorded, by marketing/videos/out/v3/crm/count.py, from the hub's own track and runs, on the enquiry's run and the engagement's (this half has no tick, so the follow-ups' and the consent's runs have done nothing); the card's numbers are counted again from the final recording's hub
  - 1 question: Sam's enquiry, created by the portal's member. 4 decisions: the steps a person finished (`item.completed` by a person): Answer the enquiry (the reply), Qualify the enquiry, Win the enquiry, Accept the engagement, all Anne's. 1 signature: the acceptance ("I accept this engagement for the firm")
  - 1 enquiry read, 1 reply drafted: the one step an agent finished, Read the enquiry, whose answer carries the drafted reply
  - filed the enquiry: the portal's ask (`[portal.asks.enquiry]`), as the portal's member; routed 6 steps: `step.activated` of a task, four on the enquiry (read, answer, qualify, win) and two on the engagement (accept, then the letter, left waiting for the document clerk)
  - checked consent on 1 email: the reply's `message.send`, queued; opened the client and its engagement: the two `record.created` of the Won move (CLI-14, ENG-23). The automations that ran on the enquiry are five ("Note what was read in it", "Note who owns it", "Email the reply", "Note its estimated value", "Open what it became")

## Scene 12: Close

- sign in as: none (end card)
- page: a story card (close)
- shots:
  1. End card: "Schooner" / "Agents prepare. People decide. Schooner does the rest." Under it: [CTA line: owner supplies; blank until then]
- callouts:
- narration: "Schooner. Agents prepare. People decide... Schooner does the rest."
- backed by: the series' close; no new claim.

## UI gaps

Seen on a scratch tidewater-crm install (crm 10, accounting-office 1.21) on 2026-11-30, each walked in a browser; out/v3/crm/walk.md gives the steps. None blocks the walk. The coordinator has these in hand: the shots box blocks and rows, not words that will change.

- "After “Won”" names nothing it opened (scene 8). Being fixed in the core: the block will name the client and the engagement and link them. Scene 8 boxes the block, and follows "Became" to the client either way.
- The due badge counts whole days down (scenes 4, 6 and 9): a two-day step reads "Due in 1d" a minute after it is routed. Being fixed in the core. The shots say "its due badge" and the narration names no number.
- A step with one way out has a dialog that only says "Done" (scene 7, "Qualify the enquiry"). Being fixed in the core: it will name the move and what follows.
- The enquiry's last two steps have no due date (scene 7). Being fixed (crm 11, FIX-CRM.md f): "Qualify the enquiry" and "Win the enquiry" get due dates. The recap's "Routed 6 steps" doesn't change; the narration claims no due date there.
- The portal's home clips its sign-in button. Being fixed (crm 11, FIX-CRM.md a). Scene 3 starts on the form either way.
- Your work names the workflow, not the step that is waiting (scene 6: "Answer an enquiry"). The shot quotes the row as it reads.
- Small things in frame (crm 11, FIX-CRM.md j): Your work names a client's record twice ("Engagement Bookkeeping 2026 · Doucette Fisheries · Doucette Fisheries": why scene 9 opens on the engagement's page, not the list); the engagement's page offers "Open last month's close" before any partner has accepted it (scene 9, in frame beside "Accept the engagement…").

## Open questions

- The real model's reading. Won opens the engagement only when the agent reads Sam's service as Monthly bookkeeping, so his message says "bookkeeping" in so many words, and scene 5's prep stops the build if it doesn't (`expect`). If the real model still reads it as something else, Anne can set Service on the enquiry before Won (the field is a person's to edit), or the take is redone. The script quotes no reading and no draft.
- The recap card's numbers are 2026-11-30's walk on the stand-in model, counted for this half alone. They are counted again by out/v3/crm/count.py from the final recording's hub.
