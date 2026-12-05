"""Wiki: what a page says about itself in a list, and demo pages."""


def summarize(rec: dict) -> str:
    if rec.get("resourceType") == "WikiSpace":
        from nova.markup import plain
        words = plain(rec.get("description") or "", 140)
        return f"{rec.get('name', '')}: {words}" if words else str(rec.get("name", ""))
    if rec.get("resourceType") != "WikiPage":
        return ""
    from nova.markup import plain
    words = plain(rec.get("body") or "", 140)
    title = str(rec.get("title", ""))
    return f"{title}: {words}" if words else title


def _ref(v):
    v = v.get("reference") if isinstance(v, dict) else v
    return v if isinstance(v, str) and "/" in v else None


def check_page_tree(record: dict, hub, before=None) -> list[str]:
    """wiki.page-tree, a rule of every write of a wiki page: a page under a page is owned by it, and a page at the top of the
    tree is owned by a space. The write already fills one from the other (``Hub.owner_follows_parent``), so only a disagreement
    reaches here, such as an owner given by hand that is not the page it sits under."""
    owner, up = _ref(record.get("owned_by")), _ref(record.get("parent"))
    if up:
        return [] if owner == up else ["A page under another page is owned by it: change its Under, not only its owner."]
    if owner and not owner.startswith("WikiSpace/"):
        return ["A page at the top of the tree is owned by a space: pick the space it belongs to, or the page it sits under."]
    return []


CHECKS = {"wiki.page-tree": check_page_tree}


def upgrade_spaces(hub, actor):
    """wiki-14-spaces: every page tree an older version left becomes a space: one wiki space for each page at the top of a tree,
    named after it (its words are the space's description's first line), and every page is owned by the page it sits under or,
    at the top, by its space. A page's member field Owner is its Keeper (the Page's field was renamed). Written straight to the
    record, by Nova, to each page's History. None until WikiSpace and the owner of a page are in force; then a batch of pages a
    call, in id order from where the last stopped."""
    page, space = hub.record_type("WikiPage"), hub.record_type("WikiSpace")
    if page is None or space is None or not page.owner or page.field("keeper") is None:
        return None
    rows = hub.db.records.find({"type": "WikiPage", "_id": {"$gt": hub.upgrade_state.get("after") or ""}},
                               sort="_id", limit=hub.UPGRADE_BATCH, fields=["_id"])
    made, owned = [], []
    for row in rows:
        hub.upgrade_state["after"] = row["_id"]
        ref = row["_id"]
        rec = hub.records.read(*ref.split("/", 1)) or {}
        was, said = dict(rec), []
        if "owner" in rec:
            kept = rec.pop("owner")
            if kept and not rec.get("keeper"):
                rec["keeper"] = kept
            said.append("keeper")
        if not _ref(rec.get("owned_by")):
            up = _ref(rec.get("parent"))
            if up and hub.records.read(*up.split("/", 1)):
                rec["owned_by"] = {"reference": up}
            else:
                rec.pop("parent", None)  # a parent that is not there: the page is at the top
                home = hub.create_record(actor, "WikiSpace", {"name": str(rec.get("title") or "Pages")[:100]})
                rec["owned_by"] = {"reference": f"WikiSpace/{home['id']}"}
                made.append(f"WikiSpace/{home['id']}")
            said.append("owned_by")
        if rec == was:
            continue
        rec = hub.records.update("WikiPage", rec["id"], rec)
        why = "The wiki module 14 gave it its owner" + (" and its keeper" if "keeper" in said else "")
        hub._write_version(page, rec, actor, None, comment=why)
        hub.track.append(actor, "record.updated", ref, data={"changed": said, "comment": why})
        owned.append(ref)
    return {"spaces_made": made, "pages_owned": owned, "more": len(rows) == hub.UPGRADE_BATCH}


UPGRADES = {"wiki-14-spaces": upgrade_spaces}


def demo(hub) -> None:
    """Demo only: every person writes in the wiki, the policy owners own it, and two spaces have a few pages."""
    from nova.hub import member_ref

    owners = [m for m in hub.members("person") if hub.is_policy_owner(m)]
    if not owners:
        return
    hub.authz.write([("role:wiki-owner", "assignee", member_ref(m["id"])) for m in owners]
                    + [("role:wiki-editor", "assignee", member_ref(m["id"])) for m in hub.members("person")
                       if m["status"] == "active"])
    me = {"id": "module:wiki", "kind": "automation", "name": "Wiki demo", "status": "active"}
    owner = owners[0]["id"]

    spaces = {}

    def space(name, about):
        spaces[name] = hub.create_record(me, "WikiSpace", {"name": name, "description": about})
        return spaces[name]

    def page(title, body, parent=None, status="published", labels=(), space=None):
        """A page under another page (owned by it) or, with ``space`` and no parent, at the top of that space."""
        data = {"title": title, "body": body.strip(), "status": status, "keeper": owner, "labels": list(labels)}
        data["owned_by"] = {"reference": f"WikiPage/{parent['id']}"} if parent else {"reference": f"WikiSpace/{space['id']}"}
        if parent:
            data["parent"] = {"reference": f"WikiPage/{parent['id']}"}
        return hub.create_record(me, "WikiPage", data)

    sop = next((r for r in hub.records.search("Document", limit=50) if r.get("number") == "SOP-014"), None) \
        if hub.record_type("Document") else None
    sop_link = f"[[Document/{sop['id']}|SOP-014, handling a critical lab result]]" if sop else "SOP-014"

    clinic = space("Clinic", "How the clinic works, for everyone who works here: the handbook and how we do things.")
    it_space = space("IT", "Accounts, devices and backups.")
    home = page("Clinic handbook", """
How this clinic works, for everyone who works here. Start with [[Onboarding]] if you are new.

## In this space

- [[Onboarding]]: your first week
- [[On-call guide]]: evenings, weekends and who to call
- [[Booking rules]]: how long each kind of visit takes
""", labels=["handbook"], space=clinic)
    page("Onboarding", """
Welcome. In your first week:

1. Get your account and sign in to Nova with your own name.
2. Read and sign the controlled documents you work under (**Records → Controlled documents**).
3. Shadow a colleague for one clinic.

## Who to ask

| About | Ask |
|---|---|
| Accounts and devices | the [[IT and systems]] page |
| Clinical questions | the physician on call: see the [[On-call guide]] |
""", home, labels=["onboarding", "new staff"])
    page("On-call guide", f"""
## Evenings and weekends

The physician on call carries the on-call phone from 17:00 to 08:00, and all weekend.

## A critical lab result

Follow {sop_link}: call the patient the same day. If the physician is away, the covering physician decides.

> Never leave a critical result in an inbox overnight.
""", home, labels=["on-call", "lab"])
    booking = page("Booking rules", """
| Visit | Length |
|---|---|
| Follow-up | 15 minutes |
| New patient | 30 minutes |
| Annual physical | 45 minutes |

Book a longer visit when the patient brings a list. ~~Double-booking~~ is not allowed.
""", home, labels=["booking"])
    hub.update_record(me, f"WikiPage/{booking['id']}", {"status": "needs-check"})  # a wiki owner checks it
    it = page("IT and systems", """
Accounts, devices and backups. Nova keeps every record in one database; see [[Backups]].
""", labels=["it"], space=it_space)
    page("Backups", """
A backup runs every night. To check one:

```
nova backup --to /backups/tonight
nova verify
```

Restores are done by IT only, and every restore is written to the track.
""", it, labels=["backup"])

    # how-tos the clinic writes together; one it wants under document control becomes a controlled document through
    # the wiki-sop module (a PDF of the page, filed as a draft for review)
    how = page("How we work", """
How the clinic does things day to day, written together. A page here is not controlled: when one has to be approved,
released and signed, a document author files it as a controlled document (**Make a controlled document** on its page,
with the wiki-sop module).
""", home, labels=["how-to"])
    page("Hand hygiene", """
## When

Clean your hands **before** touching a patient, **before** a clean or aseptic task, **after** contact with body
fluids, **after** touching a patient, and **after** touching their surroundings.

## How

1. Use alcohol hand rub unless your hands are visibly dirty.
2. Rub every surface of both hands for 20 to 30 seconds, until dry.
3. If your hands are visibly dirty, or after caring for a patient with diarrhoea, wash with soap and water for
   40 to 60 seconds, and dry with a single-use towel.

## Checklist for each room

- [x] Hand rub at the door and at the sink
- [x] Soap and paper towels stocked
- [ ] Poster at the sink

> [!note]
> Gloves are not a substitute for clean hands. Clean your hands before you put gloves on and after you take them off.
""", how, labels=["how-to", "infection control"])
    page("Cleaning the treatment rooms", """
## Between patients

1. Wipe the couch, the trolley top and anything the patient touched with a detergent wipe.
2. Change the couch roll.
3. Empty the sharps bin when it is three-quarters full.

## At the end of the day

| Surface | With | Who |
|---|---|---|
| Floors | mop and detergent | cleaner |
| Sinks and taps | detergent wipe | clinic nurse |
| Fridge (vaccines) | do not clean: report anything spilt | clinic nurse |
""", how, status="draft", labels=["how-to", "infection control"])
