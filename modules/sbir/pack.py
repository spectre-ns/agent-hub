"""SBIR opportunities: a monthly batch of new SBIR and STTR topics (collected by the clock from SBIR.gov's public API, or read
from an export a person attaches), an analyst agent's review of them against the company's own wiki pages, and the proposals a
person picks from it, taken through SME and management review to the agency's answer. Business data only, and nothing here knows
any one practice: which agencies, programs and words, who leads, and which pages are the company's are the practice's settings
(``[practice.sbir]``).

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
    if rec.get("resourceType") == "SbirBatch":
        return f"SBIR batch {rec.get('period', '')}: {rec.get('topic_count') if rec.get('topic_count') is not None else 'collecting'} new topic(s)"
    if rec.get("resourceType") == "SbirProposal":
        return f"SBIR proposal {rec.get('topic_number', '')}: {rec.get('title', '')}"
    return ""


ACTIONS = {"sbir.open-batch": _act("collect", "act_open_batch"), "sbir.load-export": _act("collect", "act_load_export"),
           "sbir.stop-collecting": _act("collect", "act_stop_collecting"),
           "sbir.keep-review": _act("pages", "act_keep_review"), "sbir.keep-application": _act("pages", "act_keep_application"),
           "sbir.accept-batch": _act("assign", "act_accept_batch"), "sbir.tell": _act("tell", "act_tell")}


# --------------------------------------------------------------------------------------------------------- providers
def _provide_batch(engine, run, step, member):
    return lib.providers.provide_batch(engine, run, step, member)   # noqa: F821


def _provide_topic(engine, run, step, member):
    return lib.providers.provide_topic(engine, run, step, member)   # noqa: F821


def _provide_pages(engine, run, step, member):
    return lib.providers.provide_pages(engine, run, step, member)   # noqa: F821


PROVIDERS = {"sbir-batch": _provide_batch, "sbir-topic": _provide_topic, "sbir-pages": _provide_pages}

# What the core's check of outside work reads (nova/web_access.py): the providers whose words strangers wrote. A step an agent
# does that reads one is outside work, so its answer is only a draft a person decides on. sbir-pages is listed too: it carries
# the kept review, itself made of words from outside. Written as a literal table: it is read with ast, never run.
OUTSIDE = {"sbir-batch": "the titles and descriptions of SBIR and STTR topics, written by the agencies and whoever republished them",
           "sbir-topic": "the title and description of one SBIR or STTR topic and its solicitation, written by the agency",
           "sbir-pages": "the company's own wiki pages and the batch's kept review of a month's topics, made of words from outside"}


# ------------------------------------------------------------------------------------------------------------ guards
def _review_guard(values, ctx, hub=None):
    return lib.guards.guard_review(values, ctx, hub=hub)   # noqa: F821


def _application_guard(values, ctx, hub=None):
    return lib.guards.guard_application(values, ctx, hub=hub)   # noqa: F821


def _start_guard(values, ctx, hub=None):
    return lib.guards.start_allowed(values, ctx, hub=hub)   # noqa: F821


GUARDS = {"sbir-review": _review_guard, "sbir-application": _application_guard, "sbir.start": _start_guard}


# ----------------------------------------------------------------------------------------------------------- stand-ins
def _review_standin(ctx):
    return lib.drafts.review_standin(ctx)   # noqa: F821


def _application_standin(ctx):
    return lib.drafts.application_standin(ctx)   # noqa: F821


STANDINS = {"sbir-review": _review_standin, "sbir-application": _application_standin}


# -------------------------------------------------------------------------------------------------------------- clock
def _collect(hub, now):
    return lib.collect.collect(hub, now)   # noqa: F821


TICKS = {"sbir.collect": {"every": 60, "run": _collect, "name": "SBIR collection"}}


# ---------------------------------------------------------------------------------------------------------------- demo
def demo(hub) -> None:
    """The company's own pages and a month's stand-in batch, for a practice that names the setting ``stand_in = true``."""
    lib.demo.make(hub)   # noqa: F821
