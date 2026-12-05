"""The code of the test connector: one of each hook table the loader reads."""


def _ping(engine, run, step, params, actor):
    return {"said": lib.helper.shout("ping")}   # noqa: F821


def _provide(engine, run, step, member):
    return "beacon says hello"


def _guard(values, ctx, hub=None):
    return []


def _standin(ctx):
    return {}


def _sync(hub, now):
    return None


def _show(hub, member, ref, record):
    return None


def _page(hub, member, query):
    return ""


def _act(hub, member, verb, fields):
    return None


ACTIONS = {"beacon.ping": _ping}
PROVIDERS = {"beacon-signals": _provide}
GUARDS = {"beacon-note": _guard}
STANDINS = {"beacon-note": _standin}
OUTSIDE = {"beacon-signals": "what the beacon sent, written by whoever runs it"}
UNREAD = {}
TICKS = {"beacon.sync": {"every": 60, "run": _sync, "name": "Beacon sync"}}
PANELS = {"beacon.state": {"of": "Widget", "show": _show}}
PAGES = {"beacon.stand-in": {"title": "Beacon stand-in", "show": _page, "act": _act}}
