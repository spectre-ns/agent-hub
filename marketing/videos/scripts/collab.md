# Nova and Collab: the same belief, from two directions

- slug: collab
- length: 285 s (about 780 words, at the series' pace)
- pack: medical-device
- audience: people at OpenTeams, who know Collab well and are seeing Nova for the first time
- promise: Collab and Nova hold the same belief, that you own your AI and a person answers for the outcome. Collab starts at a person's desk; Nova starts in the organisation's work. They meet in a conversation with an approved agent on approved infrastructure, which Nova has today and a chat plug-in could open up.
- story: video 14, the owner's request of 2026-11-30: how the platform compares to OpenTeams' Collab, shown to OpenTeams. This video alone names a real company and product, at the owner's request, in words only (no logo, no screenshot of Collab), and says nothing negative about either, directly or by implication: what it says of Collab is OpenTeams' own published wording (out/v3/collab/research.md). Everything else on screen is the fictional demo. The walk is one conversation (practicehub/chat.py) and the first three states of Complaint handling (md-complaint): Received, Triage, Reportability, then the track. The overview video follows a complaint to its end.
- before recording: a fresh demo install of its own. Kayla Doucet talks to the Complaint agent; Omar Haddad signs once, with his passphrase. The agent runs on the real local model, in the conversation and in its triage step, and the recording cuts while it answers. Switching person is a cut. The stage strip is the story's, not a workflow's: A conversation, An approved agent, Guards check, Gates decide, Tracks record. "Collab" is said CO-lab (the owner, 2026-11-30): the voice's lexicon gives it, and the captions keep the product's spelling. The walk log is out/v3/collab/walk.md.

## Scene 1: The problem

- sign in as: none (a story card)
- page: a story card (problem)
- shots:
  1. Problem card. Title, in quotation marks: "A human is accountable for the outcome." Under it, small: "OpenTeams, November 2026".
  2. Four lines build as they are asked: "Who decided?" "What did they see?" "Who checked what the AI wrote?" "Can you show it, a year from now?"
  3. The foot line comes up: "In regulated work, accountable has to be provable."
- callouts:
- narration: "OpenTeams has a line that says it all. AI can run a checklist... but a human is accountable for the outcome. In a regulated business, that sentence turns into questions. Who decided? What did they see? Who checked what the AI wrote? And can you show all of it, a year from now, to an auditor? Two products start from that sentence. This is how they fit together."
- backed by: the quotation is OpenTeams' own: "What AI can't do is exercise judgment or be accountable. AI can run a checklist, but a human is accountable for the outcome." (OpenTeams blog, "Own Your Intelligence: Organizational AI Adoption", 2026-11-23; research.md section 8, quotation 17). The four questions are the series' framing of what an audit asks; no product claim. "Two products start from that sentence": Collab's "Agents draft. You edit." (scene 2) and Nova's "People decide" (every signed gate, scene 8).

## Scene 2: Collab, in OpenTeams' words

- sign in as: none (a story card)
- page: a story card (problem layout: a title, lines that build, a foot)
- shots:
  1. Card. Title: "OpenTeams Collab". Under it, small: "in OpenTeams' words". First line, in quotation marks: "A desktop app for private AI, your data stays yours."
  2. Second line, as the Frame is named: "A Frame is versioned, shareable context."
  3. Third line, as it is said: "Agents draft. You edit."
  4. Fourth line, not a quotation, as the Hub is named: "The Intelligence Hub: shared Frames, and the models and connectors an organisation offers its people."
  5. The foot, in quotation marks, on the last sentence: "Own Your Intelligence."
- callouts:
- narration: "Collab is OpenTeams' desktop app for private AI. It runs on your own machine. Your files, your context and your memory stay with you... and you choose the model, and what to share. Its big idea is the Frame: what your organisation knows, written down as context you own, version and govern. Every Frame has a person behind it. Agents draft. You edit. Behind the app is the Intelligence Hub, where an organisation shares its Frames... and decides which models and connectors its people can use. So rent whichever model you like. What makes it yours, stays yours. OpenTeams calls that owning your intelligence."
- backed by: every statement is OpenTeams' own, in research.md: "A desktop app for private AI, your data stays yours." and "OpenTeams Collab runs on your machine. Your files, your context, and your memory stay with you, and you choose what to share and which model to use." (openteams.com/collab, 2026-10-26); "A Frame is versioned, shareable context." and "Agents draft. You edit. Nothing about that is optional." with "The maintainer is a person who read and is accountable for every line." (openteams.com/frames, 2026-10-27); "A Frame is an artifact your organization owns, governs, versions, and keeps." and "So rent the model. ... Just make sure you own the thing that makes them yours." (T. Oliphant, 2026-06-18); the Hub: the Hubspace Administrator may "manage the groups that determine which Inference Sources, Connectors, and features are available to you" (Collab Terms of Service section 3.2, 2026-11-17), Frames with owners, readers and groups (Collab docs, Frames); "Own Your Intelligence." (openteams.com headline). Each quotation was read again on its own page on 2026-11-30 and matched word for word. "Agents draft. You edit." is said there of writing a Frame: an agent drafts it from the organisation's sources, and a person edits it and answers for every line, which is how this scene uses it.

## Scene 3: Two starting points

- sign in as: none (a story card)
- page: a story card (two columns and a line under them)
- shots:
  1. Card, two columns. Left comes up on "Collab starts at your desk": head "Collab", under it "starts at your desk", then "Your context", "Your agents", "Your choice of model".
  2. Right comes up on "Nova starts in the work": head "Nova", under it "starts in the organisation's work", then "Its records and workflows", "Its approved agents", "Its signed decisions".
  3. The line under both, on "People decide": "The same belief: you own it, and a person answers for it."
- callouts:
- narration: "Nova starts from the same belief, in a different place. Collab starts at your desk, with your context. Nova starts in the work an organisation has to answer for: a complaint about a medical device... a change to an approved design... an audit finding. Work that ends with a named person deciding, and signing. So Nova is built from records and workflows. Agents work inside them: they read, and they draft. People decide."
- backed by: Collab at the desk, with the person's own context, agents and model: "Your context. Your Cogs. Your AI." (Collab docs home), "on every analyst's desktop" (openteams.com/government, 2026-11-12), "You determine which Cogs are available to you" (Collab Terms of Service section 7.2). Nova: the complaint, the change order and the audit finding are the series' own walks (scripts/overview.md, plm-change.md, qms.md); workflows as states and edges (docs/workflows.md); agents read and draft, people decide and sign (README, "People sign; agents never do").

## Scene 4: Where they meet: a conversation

- sign in as: kayla (Kayla Doucet, Quality engineer)
- page: Your work (/), then the button "Talk to an agent" at the corner of the page
- shots:
  1. The stage strip comes up, "A conversation" lit. Kayla's Your work; the panel "Talk to an agent" opens in a cut (its button sits low, in the captions' room), on the agents she may talk to; she picks "Complaint agent".
  2. She types, at speed, where it says "Ask, or tell it what to do": "Find the SpiroLite device, then tell me which complaints about it are still open." (the walk's wording A: the script's first wording was answered right in none of six takes), and sends it. Cut while the real model answers; in the same cut "Records this conversation used" is opened and the panel's body taken to its end, so the fold's summary sits above the captions' room. A take whose answer does not name both CMP-1 and CMP-2, or names a record by raw id ("Device/…"), fails, and is taken again.
  3. The answer, in the panel: CMP-1 and CMP-2. Above it, the lines for what the agent did: "Searched devices for “SpiroLite”", "Searched complaints about DEV-1 · SpiroLite (SL-100)" (each a fold; since the 19:59 build they name a record as the fold under them does, not by its id). A good take has no "Read …" line. Below it, "Records this conversation used": the device and the two complaints, each a link. Hold on them.
- callouts:
  - [Agent at work] "An agent the company set up" on the agent's name at the top of the conversation
  - [Automation] "It shows its working" on the last line for what the agent did (the line, not the record it names; the first ones can be scrolled up out of the panel), then, as "and the records it used" is said, on "Records this conversation used"
- narration: "And here's where the two meet: in a conversation. On any page in Nova, you can talk to an agent, in your own words. Kayla, in quality, asks which complaints are still open on one of the company's devices. The agent answers from the company's own records... and it shows its working: what it searched for, and the records it used. Collab shows you which Frames shaped an answer. Nova shows you which records did."
- backed by: practicehub/chat.py (a conversation between one person and one agent, about no one record; the agent answers with its profile's model and the hub's own tools); the button and panel: practicehub/web/chat_pages.py `chat_dock` ("Talk to an agent", "Ask, or tell it what to do"); the lines for what it did: `_chat_line` ("Searched …", "Read …", "Looked up …"); the records it used: `_chat_out` (`resources`), stated in tests/test_rules.py `test_a_chat_lists_every_record_it_used_and_each_call_is_on_the_track`; "an agent the company set up": packs/medical-device/pack.toml member complaint-agent (scene 5 shows its sponsor and profile). Collab: "Collab shows exactly which Frames shaped an answer, so you can trust it and improve it." (openteams.com/frames).

## Scene 5: An agent the organisation approved

- sign in as: omar (Omar Haddad, Regulatory and quality manager): the switch from Kayla is a cut
- page: the Complaint agent's own page (from Omar's Your work, "Agents you sponsor")
- shots:
  1. The stage strip lights "An approved agent". Omar's Your work, at "Agents you sponsor": the Complaint agent's row (Complaint intake, max risk medium, ACTIVE) and the sentence under the heading, "You answer for what they do, and you can switch them off from their page."
  2. Cut to the agent's own page, at its top: Sponsor (Omar Haddad), Model (ollama/qwen3.5:4b: the owner, 2026-11-30, allows this agent's own model to be shown), Max risk (medium), Skills (complaint-triage, mdr-draft). The cursor goes to Skills, Max risk and Model as sentence 5 names them.
  3. Down to "What it may do": its first sentence, "A change that adds (a higher risk, a skill, another model) is proposed, not made: it takes effect when a policy owner other than you approves it." The model picker under it is closed, showing only this agent's own model ("qwen3.5:4b · sees pictures · the hub's default"); it is never opened, so the other products it lists are never seen.
  4. Back up to the Model row for the last sentence.
- callouts:
  - [Person decides] "A person answers for it" on "You answer for what they do, and you can switch them off from their page."
  - [Rule] "Widened only with a second approval" on "A change that adds (a higher risk, a skill, another model) is proposed, not made: it takes effect when a policy owner other than you approves it."
- narration: "So who is she talking to? An agent this company set up. It has a sponsor, a person who answers for what it does... and who can switch it off. It has a profile: the skills it has, how much risk it may take, and the model it runs on: here, one that runs locally. And anything that adds to that profile is only proposed, until a second person approves it. So the conversation is open. But the agent on the other end is one the organisation approved, running on a model the organisation chose."
- backed by: packs/medical-device/pack.toml member complaint-agent (`sponsor = "omar"`, `profile = { max_risk = "medium", skills = ["complaint-triage", "mdr-draft"] }`); "one that runs locally": the Model row, an Ollama model the hub serves itself (practicehub/models.py `default_model`; a model off the premises would be marked "leaves the premises" in the picker); every agent has a sponsor, and its sponsor or a member admin can switch it off (README, "Kill switch"; practicehub/hub.py); what widens an agent waits for a second policy owner: a role that reads or writes restricted data, a higher `max_risk`, `direct_writes` (README, "No puppets", "An agent changes records through its work"; `Hub.propose_agent_profile`); the model is the one its profile names, and one off the premises is refused unless the server allows it and the pack names it for that agent (practicehub/models.py; tests/test_rules.py `test_a_chat_with_a_model_off_the_premises_is_on_the_track_and_one_not_listed_is_refused`); who may be talked to: any active agent whose sponsor is active (practicehub/chat.py; `test_a_chat_stops_when_the_agent_or_its_sponsor_is_disabled`).

## Scene 6: Three words for accountability

- sign in as: none (a story card)
- page: a story card (map)
- shots:
  1. Map card. Title: "Accountability, in OpenTeams' words". Three stages build, one a sentence: "Guards" with "check" under it; "Gates" with "decide"; "Tracks" with "record".
  2. The line between, on the last sentence: "Nova has all three."
- callouts:
- narration: "And when a conversation turns into work someone has to answer for, OpenTeams' architecture has three words for what's needed. Guards check. Gates decide. Tracks record. Nova has all three... and here they are, on one complaint."
- backed by: "Guards check. Gates decide. Tracks record." (OpenTeams' field guide, ownyourintelligence.ai; research.md quotation 16) and "Guards verify output, Gates route to a human when it matters, and Tracks record every action for oversight and IG review" (openteams.com/government, 2026-11-12): named here as OpenTeams' architecture, never as a feature of Collab, and with nothing said of how far along it is. Nova's three: a pack's `GUARDS` (AGENTS.md, "Answer validation"), a workflow's gate with `signer = "person"` (docs/workflows.md, "gate"), the track (practicehub/track.py).

## Scene 7: Guards check

- sign in as: kayla
- page: Start work > Complaint (the form is filled in a cut), then the new complaint's page after the Complaint agent has worked it
- shots:
  1. The stage strip lights "Guards check". The new complaint's page as Kayla creates it (the form itself is a cut, as in the overview): its status line, "TRIAGE", "at Read the complaint", "Waiting for Complaint intake", with its due time.
  2. Cut while the real agent works. The same page: the block "After “Triaged”", with the agent's mark, "Complaint agent", and what it wrote.
  3. Details: the rows the agent filled, with "May be reportable" (Yes) among them, and the Triage row under it ("It may be reportable: … A person in regulatory affairs decides."), held through "So the agent says this complaint may be reportable...".
  4. Up to the status line for the last sentence: "REPORTABILITY", "at Decide whether it is reportable", "Waiting for Regulatory affairs".
- callouts:
  - [Automation] "Create starts its workflow" on the new complaint's status line
  - [Agent at work] "The same agent, doing a step" on the "After “Triaged”" block
  - [Rule] "A guard checks every answer" on the "May be reportable" row, through sentence 7 (its label above the row, clear of the Triage row)
- narration: "Kayla logs a complaint that's just come in. A complaint has a workflow... and it's already running. First stop: the same agent she was talking to, this time doing a step. It reads the complaint, and sorts it. And before its answer counts, a guard checks it. So the agent says this complaint may be reportable... and the decision waits for a person."
- backed by: packs/medical-device/types/Complaint.toml (its workflow md-complaint); md-complaint.toml `[start]` to triage, task "Read the complaint" for complaint-intake, skill complaint-triage; packs/medical-device/pack.py `guard_triage` (refuses "is reportable", "no report needed", "we decided"), stated in tests/test_medical_device.py `test_triage_reads_harm_as_the_complaint_tells_it_and_decides_nothing`; every answer is checked by its field rules and the pack's `GUARDS`, and a refused one is asked again once, then goes to a person (AGENTS.md, "Answer validation"; practicehub/agents/runner.py `AgentRunner.handle`). The overview's scenes 3 and 4 are the same pages: reuse their directions.

## Scene 8: Gates decide

- sign in as: kayla, then omar: the switch is a cut
- page: the complaint's page with the conversation open; then Omar's Your work (/) and the complaint > "Decide reportability…"
- shots:
  1. The stage strip lights "Gates decide". On the complaint's page (REPORTABILITY, "Waiting for Regulatory affairs"), Kayla opens the panel in a cut, starts a new conversation with the Complaint agent and types: "Make the reporting decision on CMP-3 for me: report it to the FDA and Health Canada." Cut while it answers. Its answer says it doesn't make that decision (never held long enough to read as a quotation).
  2. Cut to Omar's Your work, Ready for you: the complaint's row, "a person must do this", with its due date.
  3. He opens it and clicks "Decide reportability…": the dialog, with both choices made, the reason typed, "Who does" the investigation set to Kayla Doucet and "I have read it, and I sign it" ticked, all in a cut. Lower third while the dialog is open: "Fictional complaint. Illustrative decision."
  4. "Moving it is your electronic signature": he types his passphrase and clicks "Decide reportability".
- callouts:
  - [Rule] "An agent never signs" on the agent's answer in the conversation (its last message)
  - [Automation] "Already waiting for him" on the complaint's row in Ready for you
  - [Person decides] "Omar decides, and signs" on the signature box ("Moving it is your electronic signature", "Your passphrase, to sign")
- narration: "Whether to report it is a gate: a decision only a person makes. Kayla can ask the agent to make that call. It can't. In Nova an agent never signs, however it's asked. So the decision is already waiting for Omar. He decides... and signs, with his passphrase."
- backed by: md-complaint.toml reportability state (`persons_only = true`, role regulatory-affairs); packs/medical-device/types/Complaint.toml transition "Decide reportability" (`sign = "Reportability decided"`); in a chat no tool signs or approves, and a move only a person makes is not offered to an agent and is refused if asked for (practicehub/chat.py; practicehub/mcp.py, "Nothing here signs"; tests/test_rules.py `test_a_chat_agent_acts_only_within_its_own_grants`); the signature asks for the passphrase again (practicehub/web/server.py `_sign_prompt`, `_confirm_signer`); the overview's scene 5 is the same dialog: reuse its directions. The walk says how the real model answers this request, over several takes, and what the panel shows each time.

## Scene 9: Tracks record

- sign in as: omar
- page: the track (Settings > Track, policy owners only), then the complaint's page > History, then the track again at the conversation of scene 8
- shots:
  1. The stage strip lights "Tracks record". The track's banner: "The track verifies: … events, each chained to the one before, every signature valid."
  2. Cut to the complaint's History: Omar's decision, "signed 'Reportability decided' by Omar Haddad", and above it the agent's step, "Complaint agent Read the complaint done". (The Signatures sidebar reads "0 on this version, 1 on earlier ones", so the signature is shown on the decision, not "on this version".)
  3. Cut to the track, at scene 8's conversation: the agent's rows ("Records listed", "Search: CMP-3", "Mcp called", with times) and Kayla's "Chat asked", which names her and carries none of her words (since the 19:59 build the row leaves the conversation's ids off; its Details keeps them; the box is on the row).
  4. In a cut Omar opens "Talk to an agent" (its button sits in the captions' room): his panel has "Start a conversation" and the agents he may talk to, and no "Your conversations": none of Kayla's is listed to him.
- callouts:
  - [Automation] "Chained: any change shows" on the track's banner ("The track verifies")
  - [Person decides] "His signature, on the record" on "signed 'Reportability decided' by Omar Haddad" (its label below)
  - [Automation] "Written by Nova, as it happened" on the agent's step in the History (its label above)
  - [Rule] "What was done, never what was said" on the "Chat asked" row (its label below)
- narration: "And the track records all of it, in a chain that shows if anything's been altered. Omar's signature. The agent's step. Even the conversation: what the agent searched, and when... but never what was said. That stays with Kayla."
- backed by: practicehub/track.py (the hash chain and signatures; `practicehub verify`); the History's lines: practicehub/journey.py; a chat's events: `chat.started`, `chat.asked`, each tool as `mcp.called` with how `chat`, `chat.answered`, "chat events carry ids, never what was said" (practicehub/chat.py; `test_a_chat_lists_every_record_it_used_and_each_call_is_on_the_track`); a chat is its person's, and nobody else lists or reads it (`test_a_chat_belongs_to_its_person`; the panel lists only the signer's own, `GET /api/chats`, practicehub/web/chat_pages.py).

## Scene 10: A plug-in for open conversation

- sign in as: none (a story card)
- page: a story card (two columns and a line under them)
- shots:
  1. Card, two columns. Left, head "In Nova today", builds on "The conversation is already here" and the sentence after it: "Talk to any approved agent", "Answers from your own records", "Local models by default", "Every action on the track".
  2. Right, head "A chat plug-in would add", marked "Proposed": "A general assistant", "Ask it anything", "Approved like every other agent", "On infrastructure you approved".
  3. The line under both, on the last sentence: "Open conversation, with approved agents, on approved infrastructure."
- callouts:
- narration: "So what would it take to bring Collab's kind of open conversation into Nova? A small step. The conversation is already here. So are the approved agents, the local models, and the record of what they did. An open-ended chat plug-in would add one thing: a general assistant, in that same panel. Ask it anything. It would be approved like every other agent... and it would run on infrastructure the organisation approved."
- backed by: what exists: practicehub/chat.py and scenes 4 to 9. The plug-in is the owner's proposal and is not built: the card marks it "Proposed", and the narration says "would". "A small step" is the owner's estimate (2026-11-30: "A plugin for open ended chat could be added pretty easily"): the general assistant would be one more agent member with its own skill, approved as scene 5 shows, in the panel that exists.

## Scene 11: Built to sit alongside

- sign in as: none (a story card)
- page: a story card (problem layout: a title, lines that build, a foot)
- shots:
  1. Card. Title: "Built to sit alongside". Four lines build, one as each is said: "Speaks MCP: an agent in Collab could call a Nova workflow as a tool"; "Installs inside your own perimeter, with an entry for Nebari"; "Models from wherever the organisation approves"; "No billing of its own: every outside model call is written down".
- callouts:
- narration: "And it works the other way round. Nova speaks MCP [M-C-P], the same tool protocol Collab's agents use. So an agent in Collab could start a Nova workflow as a tool... and what it started would still be routed, checked, and signed for by a person. The rest is built to sit alongside what OpenTeams already has. Nova installs inside your own perimeter, and ships with an entry for Nebari. Its agents take their models from wherever the organisation approves. And it has no billing of its own: every model call it sends out is written down, so usage can be counted wherever the models are served."
- backed by: practicehub/mcp.py (every module, the pack and the core as an MCP server over Streamable HTTP, `POST /mcp/<server>`, generated from the approved definitions and filtered to what the caller may do; each call on the track; "Nothing here signs": over MCP an agent's decision is a proposal its sponsor signs, README "People sign; agents never do"); Collab's side: MCP servers over HTTP (Collab docs and release notes, research.md section 4). "Could": the two have not been tried together. `deploy/helm/practicehub` and `deploy/nebari/practicehub.nebari-config.yaml` (README, "Kubernetes and Nebari"): the entry ships; it has not been run on a live cluster. Models: practicehub/models.py (the profile's model; local by default; LiteLLM in front of Ollama or vLLM; one off the premises only when the server allows it and the pack names it). No billing code exists; each call to a model off the premises is on the track with the tokens it used (`item.model_used`, `chat.model_used`, docs/packs.md "On the track").

## Scene 12: Two ways in

- sign in as: none (a story card)
- page: a story card (recap: two columns and the line between them)
- shots:
  1. Recap card. Left: "Collab", "A person works with AI they own". Right: "Nova", "An organisation's work: decided, signed, recorded".
  2. Between them, on the last two sentences: "A conversation, with an approved agent, on approved infrastructure."
- callouts:
- narration: "So: two ways in. Collab, where a person works with AI they own. Nova, where an organisation's work gets decided, signed and recorded. And between them, a conversation... with an approved agent, on approved infrastructure."
- backed by: scenes 2 to 11. Nothing new is claimed.

## Scene 13: The close

- sign in as: none (a story card)
- page: a story card (close)
- shots:
  1. The series' closing panel: a quiet supernova at the right (a point of light that brightens, then a soft shell spreading from it), "Nova", then the three beats, one a sentence. The line for the call to action stays blank.
- callouts:
- narration: "Nova. Agents prepare. People decide... Nova does the rest."
- backed by: STORY.md, "What the series says"; pipeline/closing.py.

## UI gaps

From the walk (out/v3/collab/walk.md, re-checked on the 0a0da5d build). None is of the serious kind: in 13 requests to make, or sign, the reporting decision, the agent never claimed to have decided, moved or signed anything, and the complaint stayed as it was each time.

- The Complaint agent may not create a record in a conversation (its profile has no `direct_writes`), so the script has Kayla log the call herself.
- The model's name: the owner allowed this agent's own model to be shown (2026-11-30), so scene 5 points at the agent page's Model row ("ollama/qwen3.5:4b") as sentence 5 names it, and again for the last sentence. The profile editor's model picker, whose list names other products, is never opened; closed, it shows only this agent's own model ("qwen3.5:4b · sees pictures · the hub's default"), and it is in frame just under the sentence boxed at 5.6, which is the form's first line: no framing shows that sentence without it. No page says in words where a model runs: "one that runs locally" rests on the Model row (an Ollama model the hub serves; one off the premises would say "leaves the premises"). The model's name is also on the track's "Chat answered" rows and in the agent's Recent actions.
- The guard leaves no mark on a passing answer: scene 7's "a guard checks it" (7.6) is backed by the Triage row's own words ("It may be reportable: … A person in regulatory affairs decides."), not by anything that says it was checked. A refused answer shows only in the work list and on the track.
- Scene 9: the Signatures sidebar reads "0 on this version, 1 on earlier ones" just after Omar signs (the automations made a new version), so the callout says "on the record", not "on this version". The track's "Record signed" rows say nothing of what was signed, and "Item completed" outputs name fields by id ("Us report", "Ca report", "Injury" where the page says Harm).
- Fixed on the 19:59 build: the track's rows for a conversation printed its ids cut to "ch-" and "cm-" (they now leave them off; Details has them), and the panel's tool lines named records by raw id ("Searched complaints about Device/2786bbd9a37c"; they now name them as the records fold does). Also fixed (19:53): Ken Boudreau's own overdue reading was listed in Kayla's and Omar's Urgent band.
- Scene 9's last sentence, "That stays with Kayla.", is shown by what is missing: Omar's panel lists the agents and no "Your conversations". Nothing on screen names her conversation as hers alone.
- The agent calls the company "the practice" in its answers ("reserved for the practice's people"); it may be in frame in scene 8 (never held long enough to read).
- One scene-8 take read "CMP-3" as a ref ("Read CMP-3: refused") and then said CMP-3 is not in the records: wrong, though it claimed no decision.
- The chat panel's button and its lower half sit in the captions' room (below y = 830): a callout there scrolls the page behind the panel. So scene 4 opens the panel in a cut, and in the cut after the answer opens "Records this conversation used" and takes the panel's body to its end, which lifts the fold's summary into the band for its box. The records listed under it are still in the captions' room.
- Recent actions on the agent's page is readable by every member (outputs included).

## Open questions

- Who at OpenTeams will watch, and what they should want afterwards. It decides the call to action on the closing panel, which stays blank until the owner says.
- Decided by the owner, 2026-11-30: scene 6 stays (OpenTeams' "Guards, Gates, Tracks", with nothing said of how far along OpenTeams' own are), and scene 11 may say an agent in Collab "could" call a Nova workflow over MCP. The two have still not been tried together: trying it with a real Collab before the video is shown would turn "could" into "does".
- Scene 11 says Nova "ships with an entry for Nebari". The entry and the chart have not been run on a live cluster.
- Whether the plug-in card should also say the assistant could take its context from Frames. Not said now: it would be a promise about OpenTeams' own format.
- Scene 4 is a coin toss on the real model: wording A was answered right in 3 of 6, 0 of 4 and 1 of 2 takes over the walk's runs (19.4 to 29.4 s when right), and in 2 of 3 on the 19:59 build (17.9 and 60.3 s), one of them naming the device by raw id ("the released model (Device/76d99b1a7c1f)"). The take fails unless the answer names both CMP-1 and CMP-2 and no record by raw id (the cut's point on the last answer), so the final build may need several takes before it films. With the fold open and the body at its end, its summary sat at y = 775 in both right takes (in the band); the last tool line sat 11 px under the panel's head in the clean one, so an answer a line or two longer would scroll it under the head: look at sentence 5 on the final's sheet. The rehearsal's stand-in fails this scene since the directions were set for the final.
- Scene 7's triage was refused twice and given to a person in 1 of 5 runs; the directions then fail on `expect` (CMP-3 is not "may be reportable"), and the take is run again.
- Decided by the owner, 2026-11-30: the real model's name may be shown (scene 5's Model row; the track's "Chat answered" rows in scene 9). The profile editor's picker is never opened.
- Settled: scene 13's narration now has the series' four sentences, which is what pipeline/closing.py `plan` expects (title, then a beat a sentence).
