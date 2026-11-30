# Working on Practice Hub

Notes for anyone, human or agent, changing this code.

## Ground rules

- **Never bind ports 8080, 9980 or 11434**, and leave whatever else runs on the machine alone: other services use
  those ports. Using Ollama on 11434 as a client is fine. Practice Hub serves on 8200.
- **No secrets in git or in output.** `state/`, `.env`, `deploy/.env`, `.secret` and the generated Keycloak realm are
  gitignored. Secrets come from the environment.
- **Model output is data, never code.** There is no `eval`, `exec` or template engine over model output. Conditions
  use `practicehub/expr.py`.
- **The runtime is the standard library, pymongo and pypdf.** pypdf reads a PDF's words, in `practicehub/filetext.py`
  only. The database is MongoDB only (a replica set, for transactions; files in GridFS); there is no SQLite, not even
  for tests. pytest is for tests only.
- **The core knows nothing about any one practice.** Anything medical belongs in `packs/general-practice`.
  `tests/test_other_practice.py` fails if the core starts assuming patients.

## Where the rules live

| Rule | Code |
|---|---|
| Who may take an item (agents, sponsors, signing, criteria, risk, skills, data classes, separation of duties) | `Engine.eligibility` in `practicehub/engine.py`, the one place to read |
| Risk tiers (medium: sponsor notice; high: held for sponsor approval) | `Engine._finish`, `Engine._hold`, `Engine._decide_hold` |
| What a member sees of runs and the track | `practicehub/visibility.py` |
| What a subject withheld from whom (consent directive, lockbox), and the emergency override | `practicehub/restrictions.py` (base type `practicehub/base/Restriction.toml`) |
| Sponsors, kill switch, tokens, change control | `practicehub/hub.py` |
| Hash chain and signatures | `practicehub/track.py` |
| Collections, document shapes, indexes; transactions and files | `practicehub/db.py`, `practicehub/store.py` |
| Answer validation | `practicehub/fields.py`, plus the pack's `GUARDS`; a guard whose code is not running fails closed (`Hub.code_not_running`, checked in `Engine._complete`); a problem that is for a person (`FOR_A_PERSON`: not the model's to fix) sends the work to one at once, the model not asked again (`AgentRunner.handle`) |
| An agent's answer the hub refuses is on the track (`item.answer_refused`: the step, which answer, the hub's reasons, never the answer), written hub-side so a remote runner's is too, and the work's History says it above the one taken | `Engine._answer_refused` in `practicehub/engine.py`; the work line in `practicehub/journey.py` |
| What an agent may write outside its work (nothing, unless its profile has `direct_writes`) | `Hub.writes_directly`, `Hub.require_writer` in `practicehub/hub.py` |
| Which files a record may name, and who reads a file | `Hub._check_files_named`, `Hub.read_file` in `practicehub/hub.py` |
| Which files' words the hub reads (a PDF's text layer, office and text files; never a picture), and which field they fill (`from_file`, not over the writer's own words) | `filetext.text_of` in `practicehub/filetext.py`; `Hub._fill_from_files` in `practicehub/hub.py` |
| Where a picture goes: only to the model the agent's profile names as `vision_model` (a second policy owner approves it), fetched as the agent, and given with it only what the step asks and what its files are, never the records or earlier work the step reads; any other model is told it is not shown one | `Engine._file_context` in `practicehub/engine.py`; `AgentRunner._pictures` in `practicehub/agents/runner.py`; `ModelGateway.answer`, `picture_alone` in `practicehub/models.py`; `Hub.propose_agent_profile` |
| How a picture is read first: by the model the agent's profile names as `reading_model` (a second policy owner approves it), only where the step's skill says how (`[reading]`): its words, and a form's fields by name when its words are that form's. The step is then answered from what was read by the profile's `model`, shown neither the picture nor anything else the step reads, and the words go in the skill's `words` field as read, never as the answering model would have them, as do the fields the form gives the answer (its `answer`), which the answering model is not asked; one the step requires that was not read goes to a person, unasked. A picture is read once a step; one that cannot be read goes to a person | `ModelGateway.read`, `read_fields`, `read_answer` in `practicehub/models.py`; `parse_reading`, `reading_form` in `practicehub/pack.py`; `AgentRunner.handle` in `practicehub/agents/runner.py` |
| Who brings an agent into a thread (only a person: an agent's `@` names only people), who may be mentioned where (grants and the subject's directive), and how an agent answers (in the thread, or says why it cannot) | `Mentions.resolve`, `Mentions.may_see`, `Mentions.answerers` and `Mentions.reply` in `practicehub/mentions.py`; `AgentRunner.answer_mention` in `practicehub/agents/runner.py` |
| What an agent may do in a chat (only what both it and the person may: the types, moves and workflows both have, the records neither is kept from, the fields both may read and write; always as itself, under its own grants and profile), who reads a chat (its person only), and what the track keeps of it (ids, never what was said) | `Chat.may_reach` and `Offer` in `practicehub/chat.py` |
| What an agent's model thought: kept beside the track, one record per attempt, written only by the agent holding the work and never after its attempt ended; shown in the History to whoever may see the step, never for a run withheld from them; in a chat, to its person only. A model whose thinking goes round in a loop is stopped | `Engine.think` in `practicehub/engine.py`; `_Journey.thought_lines` in `practicehub/journey.py`; `_Thought` in `practicehub/chat.py`; `Thinking` in `practicehub/models.py` |
| Who reads a queued message (data classes, and a subject's directive on the file it is about) | `Hub.may_read_message`, `Hub.message_restricted` in `practicehub/outbox.py` |
| A record in a locked state: people change nothing but its state, and its own workflow is not started on it again | the `locked` check in `Hub.update_record`; `Engine.start_over_refusal` in `practicehub/engine.py` |
| An event nothing started on is not dropped | `Engine.emit`, `Engine._unhandled` in `practicehub/engine.py` |
| `{{run.today}}` in a step's or edge's params and conditions is the practice's date when it is done, not the day its run began (which the run keeps) | `Engine._live_ctx` in `practicehub/engine.py` |
| A field's `show` may be a condition over the record: where it does not hold, the record's page, peek and list leave it out and its date is not the record's date (the value is kept); `people = true` reads role and member ids as names; a field only a move or a workflow writes is never under "Not filled in"; a board not grouped by a lifecycle keeps written values as written | `schema.shows`, `schema.record_date`, `Hub.named_by`, `App._group_words` |
| Blocks: parsing, who may propose (agents: prompt blocks only), workflow checks, version pinning | `practicehub/blocks.py`, `Hub.propose_block`, `Hub._block_problems`, `Engine.start` |
| A pack's code: pack.py and its `lib/*.py`, run only from the bytes one hash covers (pack.py's own when it is the whole of it), the hash sealed in the track at install or upgrade; a custom overlay brings none | `_code`, `code_sha256`, `_load_module`, `_layers` in `practicehub/pack.py` |
| What Python block code may do | `practicehub/sandbox.py` (static check and the child's audit hook) |
| Which engine runs a block, and what it is sent | `practicehub/backends.py` |
| What a model is asked for: every field of its step, in the step's order, one it may leave empty as null (a model's structured output writes the fields it must first, and a small model ends there) | `envelope`, `every_field` in `practicehub/models.py`; `fields.coerce` |
| A local model is never given a prompt cut to fit: Ollama is asked to refuse one its window does not hold (`truncate`, `shift` false), and the work goes to a person | `WHOLE_OR_NOTHING`, `_too_large` in `practicehub/models.py`; `AgentRunner.handle` |
| Which model an agent answers with (the one its profile names; a new agent is given the hub's default, a local Ollama model) | `ModelGateway.answer`, `default_model` in `practicehub/models.py`, `Hub._create_member` |
| Consent to commercial messages (CASL: express, implied for 2 years, withdrawn), checked at queue and at delivery | `Hub.consent_problem` in `practicehub/outbox.py`, a type's `[consent]` (`practicehub/schema.py`) |
| A message to an outside party's record goes to the address its type names (`contact`), copied onto the message when queued, and is refused with none there; the files it carries (`files`) are read by the connector that claimed it while it sends it or a person who may deliver it by hand, each read on the track; it is about the record its work was about, so that file's directives still hold | `Hub.message_address`, `Hub.message_files`, `Hub.outbox_file`, `Hub.message_about` in `practicehub/outbox.py`; `act_message_send` in `practicehub/engine.py`; a type's `contact` (`practicehub/schema.py`) |
| A record's key (its type's, given once, never reused by another type; a family of types shares one) and who is told what a key, a number or an `identifier` field (a document's number) names; `[[...]]` in formatted text links what they name | `LocalRecordStore.create` in `practicehub/records.py`, `CatalogMixin._key_problems` in `practicehub/catalog.py`, `Hub.find_key`, `Hub._find_identifier`, `Hub.names_starting`, `Hub.mention_ref`, `Hub._renamed` |
| A type under another: it inherits everything and only adds or narrows; no loops, at most eight deep; a parent's change that breaks a type under it is refused; an abstract type has no records of its own | `schema._merge`, `schema._narrows`, `CatalogMixin.type_parent`, `CatalogMixin._descendant_problems` in `practicehub/catalog.py`; `Hub._creatable` in `practicehub/hub.py` |
| Naming a type takes in its family (references, lists and search, views, workflow triggers and `for_each`, grants, directives, MCP and exports); a ref naming a type above a record's own finds it | `CatalogMixin.family`, `CatalogMixin.family_rx` in `practicehub/catalog.py`; `Hub.search_records`, `Hub.resolve_ref` in `practicehub/hub.py`; `Engine.on_record`; `Pipeline` in `practicehub/views_query.py`; `practicehub/restrictions.py`; `practicehub/mcp.py` |
| A type's own number (`[number]`): given once by the hub, in a series with no gaps (one for each record its `scope` names, which a numbered record keeps), never written by hand | `Hub._check_number_kept`, `Hub._take_number` in `practicehub/hub.py` |
| A family shares its key and counter, its number's series, each unique key (across the family of the type that set it) and its ids; a record moved within its family keeps its key and number; an abstract type's records change only by moving under it | `Hub._take_number`, `Hub._check_unique`, `Hub._check_id_free`, `Hub.convert_record`, the abstract check in `Hub.update_record`; `LocalRecordStore.create` (`key`); the `(number, number_of)` index in `practicehub/db.py` |
| A record in a final state: nothing changes it, no move leaves it; it is corrected by one record that reverses it | `Hub._sealed_write`, `Hub._check_reversal` in `practicehub/hub.py`; `schema.leaves`, `catalog.lifecycle_fit` |
| What a signature covers (its pins and the parts its type covers), nothing signed (a signature or a signed move) while a pin is behind, and the parts locked with their record | `Hub._record_digest`, `Hub._pinned`, `Hub.refuse_pins_behind`, `Hub._check_part_lock` in `practicehub/hub.py` |
| A closed period: nothing dated in it is written; only a signed move reopens it | `Hub._check_period`, `Hub.closed_through`, `Hub._sealed_write` in `practicehub/hub.py` |
| Exact numbers: a decimal is rounded half up to its places, stored exact, and carried as its exact text; a model is asked for one as a JSON number (it fills that; a string with a pattern it leaves empty), read back exactly | `practicehub/decimals.py`, `schema.exact`; `fields.json_schema`; the codec in `Store.__init__` (`practicehub/store.py`) |
| A table's rows, each checked against its columns | `schema._check_value` (the table branch), `RecordType.cells` in `practicehub/schema.py` |
| A type's checks (`[[check]]`): kept by every write, whoever writes | `Hub._check_record` in `practicehub/hub.py`, `schema._check_checks` |
| A move's checks (over the record, its parts and the records whose reference field points at it, `linked.<type>.<field>`, each read for the hub with its current signatures), kept by whoever moves it, a step included; a step whose answer the record's own field rules would refuse (its form or skill need not state them) is not finished; a check that names code (`CHECKS` in a pack.py) says its own words and, not loaded, refuses the move | `Hub.move_check_refusal`, `Hub.code_check_problems`, `Hub._linked_for_check`, the move checks in `Hub.update_record`; `Engine._refused_move` (`schema.field_problems`); `moves.move_refusal`; `CatalogMixin._part_problems` |
| A view's numbers: worked out in the database over the records the reader may read; a value withheld from them is not added up, a path hidden from them shows "needs access" | `records_numbers`, `Pipeline`, `_rights` in `practicehub/views_query.py`; `masks_for` in `practicehub/restrictions.py` |
| The sign-offs a view lists: a person's signatures, on records the reader may read and not withheld from them | `signature_rows` in `practicehub/views.py` |
| A move's stamp: who made it and when, written by that move alone (a workflow's move: whoever did the step) and covered by a signature that makes it | `Hub.stamped`, `Hub._check_stamps_kept` in `practicehub/hub.py`; `schema._stamp_fields` |
| `unique` over a reference compares the record it names, however it is written | `Hub._check_unique` in `practicehub/hub.py` |
| A portal kind about a person's own record: only one of theirs its condition offers them now, checked again on sending | `Portal.about_choices`, `Portal.book` in `practicehub/portal.py` |
| A file a person sends on the portal: kept only when its own bytes are a PDF or picture its upload takes, every file checked before any is kept, each a record about them that its type's workflow takes in; a large body only from a signed-in person | `Portal.upload`, `upload_problems` in `practicehub/portal.py`; `PortalApp.body_limit` in `practicehub/web/portal_app.py` |
| A step done by a move is refused to whoever wrote the record before the move (`not_by = ["record.editors"]`); the fields that move writes do not make its mover an editor | `Hub.revision_authors` in `practicehub/hub.py`; `Engine.eligibility`; `_step_by_move` in `practicehub/moves.py` |
| Who a `not_by` keeps off by the record's people, for a step and for a signature alike: `record.editors`, `record.<reference field>.editors`, `record.<member field>` (one or a list; a field its type does not have keeps everyone off). A signature's holds wherever it is given (signing it, a move signed with it), and the sign tab says why | `Hub.not_by_refusal` in `practicehub/hub.py`; `Engine.eligibility`; `Hub.sign_record`; `MovesMixin.move_refusal` in `practicehub/moves.py`; `schema._signature_not_by` |
| A view's widget over a table's rows (`rows`) counts each row once, its measure a column of the rows or a net of two, worked out exactly; a record withheld from the reader adds none of its rows and the widget says how many it left out; a reference followed from a row needs the type it names | `views_query.columns_of`, `Pipeline.build` and `records_numbers` in `practicehub/views_query.py`; `views.widget` |
| A view of one record (`of`) counts only records about it, by its own type or one above it, and their sign-offs; over a period (`period`) its condition reads `period.from`, `period.through` and `period.before`, the year so far when none is given; it counts nothing for no record, refuses a record of another type, and is in no sidebar | `views.context`, `views.compute`, `views.rows_for`, `views.signature_rows` in `practicehub/views.py`; `Pipeline` (`about`, `fixed`) in `practicehub/views_query.py`; `Hub.record_views` |
| Records from a file: each written by the hub's own create or update as the person or service importing (an agent does not import), never into what the hub sets (a number, a stamp, a workflow's field, a file, a whole table); one transaction with a block per record, so every row's problem is reported and, with any, nothing is written (a dry run is the same, undone); a row finds its record by a unique key or its id and updates it as read; the file is kept and the import and each record's event name each other | `run`, `parse_mapping`, `_unmappable` in `practicehub/importer.py`; `Hub.unique_match`, `imported` in `Hub.create_record` and `Hub.update_record` |
| Approving an agent's answer held for its sponsor is doing that step, for `not_by`: whoever let it through does not take a step kept from whoever did it | `Engine._did`, `Engine._approved`, `Engine._decide_hold` in `practicehub/engine.py` |
| A task with `assign_to` and no `role` is that one person's own work: theirs if they are an active person, never taken, done or reassigned by anyone else (an agent included), with no `escalate_to` or `people_role`; with nobody to do it, it is raised | `workflows.parse`; `Engine._route`, `Engine.eligibility`, `Engine.may_reassign`, `Engine.release_claims_of`, `Engine._nobody_holds` in `practicehub/engine.py` |
| A person's signature on a record's page is the event `record.signed:<Type>` (its meaning, signer, sequence and version for `trigger.when`); a run it started may make a signed move by that signature (`record.update` with `by_signature`), as the signer, through a transition signed with that meaning, setting the state field alone | `Hub.sign_record` in `practicehub/hub.py`; `Engine.on_record`, `_move_by_signature` in `practicehub/engine.py` |

If you change one of these, add or update a test in `tests/test_rules.py` that states the rule (the rules the
2026-11-24 review panel found broken are stated in `tests/test_panel_fixes.py`).

## Checks before you finish

```sh
scripts/test-mongo.sh   # a one-node MongoDB replica set on 127.0.0.1:27118; every test gets its own database
.venv/bin/python -m pytest -q
scripts/test-parallel.sh     # or: the suite in one shard per core, all on one shared test MongoDB (ph-test-mongo-shared, kept running); runs queue for slots, half the cores by default (PH_TEST_SLOTS)
python3 -m practicehub.cli --state /tmp/ph init --demo --force && \
  python3 -m practicehub.cli --state /tmp/ph agents run --once && \
  python3 -m practicehub.cli --state /tmp/ph verify
```

Commit only when asked. End commit messages with:
`Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`
