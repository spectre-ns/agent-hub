# Practice Hub videos: storyboard

Eight narrated videos. The first follows one piece of work through the hub from start to finish. The second shows
the medical device pack as a whole. The other six each go into one module. Every video is recorded on a real
Practice Hub running the script's pack (the medical device pack, Ironbound's overlay on it for the wiki, or
Tidewater's CRM overlay on the accounting office pack), in its own scratch database, and is driven in a browser. The narration
is paced to what is on screen, and callouts are drawn on the page during the recording only.

Three colours of callout are used in every video:

- **Agent at work** (violet): an agent read, sorted, drafted or suggested something.
- **Person decides** (teal): a named person decided, and signed where the step needs a signature.
- **Rule** (slate): something the hub checks or refuses, whoever asks.

Agents read, draft and suggest. People decide and sign. No video shows an agent signing, because no agent can. The
medical device pack is written to ISO 13485 and 21 CFR 820. The videos are not regulatory advice, and every company
and person in them is made up.

## The series

| # | Video | Script | Length | Where agents come in |
|---|---|---|---|---|
| 1 | Practice Hub: one piece of work, start to finish | scripts/overview.md | 188 s | the workflow marks the steps an agent may do (2); the complaint agent reads and sorts (4); its sponsor is told (5); the agent drafts the reports and lists what it doesn't know (7) |
| 2 | A quality system for medical devices, on one platform | scripts/medical-device.md | 121 s | the complaint agent reads (3); it drafts and lists what it doesn't know (4); who decides what (6) |
| 3 | Design inputs you can trace (PLM) | scripts/plm.md | 112 s | none, on purpose: scene 1 says so ("No step here is open to an agent") |
| 4 | One module, three levels (inventory) | scripts/inventory.md | 118 s | the complaint agent triaged the complaint that puts a lot on hold (4); scene 2 says the supplier work is people's |
| 5 | Quality, signed by the right people (QMS) | scripts/qms.md | 108 s | none, on purpose: scene 1 says so ("no step here is open to an agent") |
| 6 | Document control (DMS) | scripts/dms.md | 130 s | none, on purpose: scene 2 says so ("No step here is open to an agent") |
| 7 | The company wiki, and a page that becomes an SOP | scripts/wiki.md | 105 s | the wiki agent answers Ken from the page, and reads nothing else; Ken flags the page stale and a person checks it (3, 4) |
| 8 | From a first question to a client (CRM) | scripts/crm.md | 120 s | the enquiry agent reads the enquiry and drafts a reply (2); the relationship agent drafts a follow-up that Anne edits and sends (6) |

Scene numbers are in brackets. The lengths are the scripts' targets. Each video's timeline.json gives its narration
time as spoken.

## 1. Overview: one piece of work

The high-level video. It follows one complaint about a device from the moment it comes in to the moment it is
closed:

1. **Title.** A title card ("Agents do the legwork. Named people decide and sign. It's all on the record.") fades
   to the SpiroLite device page.
2. **The workflow.** States hold the work and moves carry it on. Some steps an agent may do, and the signed ones
   are always a person's.
3. **A complaint comes in.** Kayla logs it. The day it was received starts the clocks.
4. **The agent reads it.** The complaint agent reads and sorts it. It may say "may be reportable", never "is".
5. **Its sponsor is told.** The risk is medium, so the agent's sponsor (a person) is asked to look.
6. **A person decides, and signs.** Omar decides for each regulator and signs with his passphrase. The work goes
   to a named person.
7. **The agent drafts the reports.** Each report is due 30 days from the day the complaint was received. The agent
   drafts it and lists what it doesn't know, and a person reviews it and files it.
8. **The audit trail.** Every event lands on the record's track, each one chained to the one before, and process
   analytics shows where work waits.
9. **One core, packs and modules.** The pack says what kind of business this is, and modules add the parts it needs.
10. **Cards.** The pack is written to ISO 13485 and 21 CFR 820 (not regulatory advice), and the same core runs an
    accounting office.
11. **Close.** "Practice Hub" / "Agents prepare. People decide.", with a blank line kept for the call to action.

## 2. Medical device pack

The whole pack in one pass. Design controls are reviewed by someone off the project. The complaint agent reads the
complaint, and a person decides reportability and signs. The agent drafts the report and a person files it. A
production lot is released by quality, never by its builder. Scene 6 is a card built from the decision table in
docs/medical-device.md: the agents' line ("Agents read and draft") and six of the table's decisions a person holds,
each with who decides and, where it is signed, what the signature means. The Close card follows.

## 3 to 8. The modules

Each module video opens on its own record type and ends on the rule it is about.

- **PLM.** A requirement written by one person and approved by another. The hub refuses a set that isn't fully
  approved. June runs a verification and Paul signs that it passed. An approved requirement changes only under a
  change order.
- **Inventory.** One module at three levels. At the device maker: a signed policy, an approved supplier, required
  receiving tests, an order approved by someone other than its writer, and two receipts (one passes and one is
  held). The goods-receipt shortcut is refused. A complaint triaged by the agent puts a lot on hold, and a person
  signs the disposition.
- **QMS.** The lead auditor signs the audit report, and auditors don't audit their own work. A CAPA names the record
  it came from. A complaint can raise a CAPA too. Top management signs the management review.
- **DMS.** A procedure is revised, not edited. Someone other than its writer approves it and signs, and everyone who
  must read it signs that they did. Unread copies go overdue, and a document doesn't go stale. No agent appears, and
  scene 2 says so.
- **Wiki.** The company wiki. A page that has gone stale is checked and signed by a wiki owner. A page is filed into
  document control as a controlled document and approved like any other. An overlay (Ironbound Medical Devices)
  adds the wiki to the pack, shown in its pack.toml.
- **CRM.** On Tidewater's accounting office (the tidewater-crm overlay). Sam asks about the firm's services on its
  portal. The enquiry agent reads it first and drafts a reply; Anne owns it, edits the reply and sends it, qualifies
  it and marks it won, and Won opens the client and its engagement. Follow-ups come round on their date with a draft
  from the relationship agent. With no consent on her contact record, Dana's commercial email isn't sent, and it
  comes back to Anne.

## How a video is made

One command builds one video from its script (see README.md). It works in this order:

1. **Narration.** Each sentence is spoken by a local neural voice (Chatterbox, on the GPU). The spoken forms come
   from lexicon.toml, and the captions keep the written forms. Each clip is cached by sentence and checked by a
   local Whisper model. A sentence heard wrong is spoken again with another seed (sweep.py).
2. **Pacing.** A scene's shots are timed to its sentences. When a scene runs faster than 2.5 words a second, the
   pauses widen; the voice is never sped up or slowed down.
3. **Recording.** A real hub runs on a scratch database of its own (scratch_video_*) and a free port above 8300, and
   a browser drives it as the scene's person. Callouts are drawn on the page during the recording only, and are
   never part of the product.
4. **Cards.** Title and closing cards, the decision table card and the pack.toml inset are pages of our own,
   recorded the same way (cards.py). The overview's title card is laid over the first hub page and fades from it.
5. **Assembly.** 1920x1080, H.264 with AAC at -16 LUFS. There are two files: one with captions burned in and one with
   soft subtitles, plus an .srt.

Rendered videos, audio and frames stay in out/, which is never committed.
