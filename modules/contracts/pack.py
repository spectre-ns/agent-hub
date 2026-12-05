"""Contracts: workflows for the work of winning and carrying out contracts. The first of them is SBIR: a monthly batch of new SBIR and STTR topics (collected by the clock from SBIR.gov's public API, or read
from an export a person attaches), an analyst agent's review of them against the company's own wiki pages, and the proposals a
person picks from it, taken through SME and management review to the agency's answer. Business data only, and nothing here knows
any one practice: which agencies, programs and words, who leads, and which pages are the company's are the practice's settings
(``[practice.contracts]``).

What it holds: ``ACTIONS`` (open the month's batch, read an export, keep a review or an application as the record's own body, accept a batch (one proposal for each topic the lead assigned on its page), tell the lead and the managers of a withdrawal or the agency's answer),
``PROVIDERS`` (what the analyst is shown: the topics, framed as words from outside, and the company's pages), ``GUARDS`` (the hard
rules on its drafts and on a person's decisions on them, and the monthly start's own words), ``STANDINS`` (the model-free analyst),
``TICKS`` (the collection, every 60 seconds, one page at a time) and ``demo``.

The agent only drafts. What it reads of a stranger's words reaches it through ``OUTSIDE`` (below), so the core checks that every
step of it leads to a person's own decision (``nova/web_access.py``), and nothing is written, made or moved before that."""


# ----------------------------------------------------------------------------------------------------------- actions
def _act(part, name):
    def run(engine, run, step, params, actor):
        return getattr(getattr(lib, part), name)(engine, run, step, params, actor)   # noqa: F821
    run.__name__ = name
    return run


def summarize(rec: dict) -> str:
    if rec.get("resourceType") == "ContractBatch":
        return f"Batch {rec.get('period', '')}: {rec.get('topic_count') if rec.get('topic_count') is not None else 'collecting'} new topic(s)"
    if rec.get("resourceType") == "ContractProposal":
        return f"Proposal {rec.get('topic_number', '')}: {rec.get('title', '')}"
    return ""


ACTIONS = {"contracts.open-batch": _act("collect", "act_open_batch"), "contracts.load-export": _act("collect", "act_load_export"),
           "contracts.stop-collecting": _act("collect", "act_stop_collecting"),
           "contracts.keep-review": _act("pages", "act_keep_review"), "contracts.keep-application": _act("pages", "act_keep_application"),
           "contracts.accept-batch": _act("assign", "act_accept_batch"), "contracts.tell": _act("tell", "act_tell")}


# --------------------------------------------------------------------------------------------------------- providers
def _provide_batch(engine, run, step, member):
    return lib.providers.provide_batch(engine, run, step, member)   # noqa: F821


def _provide_topic(engine, run, step, member):
    return lib.providers.provide_topic(engine, run, step, member)   # noqa: F821


def _provide_pages(engine, run, step, member):
    return lib.providers.provide_pages(engine, run, step, member)   # noqa: F821


PROVIDERS = {"contracts-batch": _provide_batch, "contracts-topic": _provide_topic, "contracts-pages": _provide_pages}

# What the core's check of outside work reads (nova/web_access.py): the providers whose words strangers wrote. A step an agent
# does that reads one is outside work, so its answer is only a draft a person decides on. contracts-pages is listed too: it carries
# the kept review, itself made of words from outside. Written as a literal table: it is read with ast, never run.
OUTSIDE = {"contracts-batch": "the titles and descriptions of solicitation topics (SBIR and STTR ones, for instance), written by the agencies and whoever republished them",
           "contracts-topic": "the title and description of one solicitation topic (an SBIR or STTR one, for instance) and its solicitation, written by the agency",
           "contracts-pages": "the company's own wiki pages and the batch's kept review of a month's topics, made of words from outside"}


# ------------------------------------------------------------------------------------------------------------ guards
def _review_guard(values, ctx, hub=None):
    return lib.guards.guard_review(values, ctx, hub=hub)   # noqa: F821


def _application_guard(values, ctx, hub=None):
    return lib.guards.guard_application(values, ctx, hub=hub)   # noqa: F821


def _start_guard(values, ctx, hub=None):
    return lib.guards.start_allowed(values, ctx, hub=hub)   # noqa: F821


GUARDS = {"contracts-review": _review_guard, "contracts-application": _application_guard, "contracts.start": _start_guard}


# ----------------------------------------------------------------------------------------------------------- stand-ins
def _review_standin(ctx):
    return lib.drafts.review_standin(ctx)   # noqa: F821


def _application_standin(ctx):
    return lib.drafts.application_standin(ctx)   # noqa: F821


STANDINS = {"contracts-review": _review_standin, "contracts-application": _application_standin}


# ------------------------------------------------------------------------------------------------------------ checks
def _ref(v):
    v = v.get("reference") if isinstance(v, dict) else v
    return v if isinstance(v, str) and "/" in v else None


def check_owned_in_tree(record: dict, hub, before=None) -> list[str]:
    """contracts.owned-in-tree, a rule of every write of a batch or a proposal: it is owned by the record it sits under (a
    batch under a wiki page is owned by that page; a proposal by its batch), and a batch at the top of the tree is owned by a
    wiki space. The write of a record fills the owner from the parent (``Hub.owner_follows_parent``), so only a disagreement
    reaches here."""
    owner, kind = _ref(record.get("owned_by")), record.get("resourceType")
    if kind == "ContractProposal":
        return [] if owner == _ref(record.get("batch")) else ["A proposal is owned by the batch it sits under: change its Batch, not only its owner."]
    up = _ref(record.get("parent"))
    if up:
        return [] if owner == up else ["A batch under a wiki page is owned by that page: change its Under, not only its owner."]
    if owner and not owner.startswith("WikiSpace/"):
        return ["A batch at the top of the tree is owned by a wiki space: pick the space, or the page it sits under."]
    return []


CHECKS = {"contracts.owned-in-tree": check_owned_in_tree}


# -------------------------------------------------------------------------------------------------------------- clock
def _collect(hub, now):
    return lib.collect.collect(hub, now)   # noqa: F821


TICKS = {"contracts.collect": {"every": 60, "run": _collect, "name": "Contract topics collection"}}


# ---------------------------------------------------------------------------------------------------------------- demo
def demo(hub) -> None:
    """The company's own pages and a month's stand-in batch, for a practice that names the setting ``stand_in = true``."""
    lib.demo.make(hub)   # noqa: F821


# ------------------------------------------------------------------------------------------------------------- upgrade
def upgrade_owners(hub, actor):
    """contracts-6-owners: each batch and proposal an older version left has its Owner (the member who keeps it) as its Keeper
    (the Page's member field was renamed), and an owner in the wiki: a batch under a wiki page is owned by it, a batch at the
    top by the practice's contracts space (a wiki space, made when it is not there), a proposal by its batch. Written straight to the
    record, sealed ones too, by Nova, to each record's History. None until the types that have an owner are in force; then a
    batch of records a call, in id order from where the last stopped."""
    batch, prop, space = hub.record_type("ContractBatch"), hub.record_type("ContractProposal"), hub.record_type("WikiSpace")
    if batch is None or prop is None or space is None or not batch.owner or not prop.owner or batch.field("keeper") is None:
        return None
    rows = hub.db.records.find({"type": {"$in": ["ContractBatch", "ContractProposal"]}, "_id": {"$gt": hub.upgrade_state.get("after") or ""}},
                               sort="_id", limit=hub.UPGRADE_BATCH, fields=["_id"])
    done = []
    for row in rows:
        hub.upgrade_state["after"] = row["_id"]
        ref = row["_id"]
        rec = hub.records.read(*ref.split("/", 1)) or {}
        rt = hub.record_type(rec.get("resourceType") or "")
        if rt is None:
            continue
        was, said = dict(rec), []
        if "owner" in rec:
            kept = rec.pop("owner")
            if kept and not rec.get("keeper"):
                rec["keeper"] = kept
            said.append("keeper")
        if not _ref(rec.get("owned_by")):
            up = _ref(rec.get("parent") if rt.id == "ContractBatch" else rec.get("batch"))
            if up and hub.records.read(*up.split("/", 1)):
                rec["owned_by"] = {"reference": up}
            else:
                try:
                    home = lib.pages.ensure_space(hub, actor, lib.config.settings(hub))   # noqa: F821
                except ValueError:
                    home = hub.create_record(actor, "WikiSpace", {"name": lib.config.settings(hub)["space"]})
                rec["owned_by"] = {"reference": f"{home['resourceType']}/{home['id']}"}
            said.append("owned_by")
        if rec == was:
            continue
        rec = hub.records.update(rec["resourceType"], rec["id"], rec)
        why = "The contracts module 6 gave it its owner" + (" and its keeper" if "keeper" in said else "")
        hub._write_version(rt, rec, actor, None, comment=why)
        hub.track.append(actor, "record.updated", ref, data={"changed": said, "comment": why})
        done.append(ref)
    return {"records_owned": done, "more": len(rows) == hub.UPGRADE_BATCH}


UPGRADES = {"contracts-6-owners": upgrade_owners}
