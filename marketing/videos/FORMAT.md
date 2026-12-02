# Video script format (shared by every video in the series)

One file per video: `<slug>.md`. Plain Markdown, in exactly this shape, so the render pipeline can read it.

```
# <Video title>

- slug: <slug>
- length: <target seconds> s (narration at about 150 words a minute)
- pack: <pack or overlay installed for it, e.g. medical-device, ironbound, harbourview>
- audience: <one line: who this video is for>
- promise: <one sentence: what the viewer knows or believes after it>
- story: <STORY.md's brief for this video, and the workflows it walks from first state to last>
- before recording: <the install it needs, who signs on camera, and the stage strip's stages in order>

## Scene <n>: <short name>

- sign in as: <member id> (<name>, <title>)
- page: <URL path, or the clicks from the sidebar that reach it>
- shots:
  1. <what the camera shows / the action taken, one per line, in order>
- callouts:
  - [Agent at work] "<label shown on screen>" on <the page element it boxes>
  - [Person decides] "<label>" on <element>     (a signature, a gate, a review)
  - [Automation] "<label>" on <element>         (the hub did this by itself when the work moved)
  - [Rule] "<label>" on <element>               (something the hub refuses or enforces)
- narration: "<the exact words spoken in this scene>"
- backed by: <for each claim the narration makes: the file (and line or name) in the repo that shows the hub does it>
```

A scene that is a graphic, not a hub page, is a story card: `sign in as: none (a story card)` and
`page: a story card (<kind>)`, where the kind is problem, map, chapter, recap or close. Its shots say what the card
shows and in what order it builds. STORY.md gives the kinds, the stage strip and the seven beats every video follows.

Rules for every script:

- Follow STORY.md: open on the problem, walk each workflow from its first state to its last, and show what the hub
  does by itself at each move.
- Mark what the hub did by itself with an [Automation] callout: a record it opened, a date it worked out, work it
  put in someone's list, stock it held, people it asked or told.

- Keep to what the hub really does. Each claim in the narration has a "backed by" entry. If the UI cannot show something, change the script, never the product, and list it under "## UI gaps" at the end of the file.
- Say the medical device pack is "written to ISO 13485 and 21 CFR 820". Never "compliant", "certified", "validated" or "FDA-approved".
- Agents read, draft and suggest; people decide and sign. An agent never signs.
- Mark every place an agent acts with an [Agent at work] callout. Where no agent acts in a workflow, say once what does the legwork there: the workflow's own automations.
- A scene's narration covers its shots. Typing and dialogs take two to three times longer on screen than they read on paper: give each on-screen beat a sentence of its own, keep typed text short, and fill a long form at speed or in a cut.
- Fictional names only (the demo's). No real company names, logos or trademarks.
- End the file with "## UI gaps" (or "none") and "## Open questions" (or "none").

## Directions, rehearsals and the final build

- What the browser does in each scene is in the video's directions file, `directions/<slug>.toml`. DIRECTIONS.md is
  its cookbook: every action, the targets that work, and the timing rules.
- Each action is keyed to a sentence of its scene (`at = N`). A sentence ends at ".", "!", "?", "..." or "…", and at a
  line break; initials and "e.g." don't end one. `tools/sentences.py` numbers a script's sentences as `at` counts them.
- A callout with no `on` boxes its first quoted phrase.
- Iterate with `build.py --rehearse`: the stand-in model, no voice and no GPU. It writes a silent video, contact
  sheets and a report of every target it couldn't find.
- A final build needs the narration spoken first (`sweep.py`): it stops and lists any sentence not yet spoken.

## Narration that sounds like a person

The user asked for narration that is as lifelike as possible. The voice model does part of that. The words do the rest:

- Write for the ear, not the page. Use short sentences and contractions ("it's", "you'll", "doesn't"). One idea per sentence. Talk to the viewer as "you", like a colleague walking them through the screen.
- Leave room. Put an ellipsis or a line break where a speaker would pause, and leave a beat after anything the viewer should notice on screen.
- Don't say anything the screen already shows in words, like reading a table aloud. Say why it matters.
- Write numbers and codes the way they're spoken, and give the spoken form in brackets the first time:
  - ISO 13485 [I-S-O thirteen four eighty-five]
  - 21 CFR 820 [twenty-one C-F-R eight-twenty]
  - CAPA [KAP-uh]
  - SOP [S-O-P]
  - UDI [U-D-I]
  - eMDR [e-M-D-R]
  - REQ-3 [requirement three]
- Each scene's narration fits its shots: about 2.5 words a second, never more.
