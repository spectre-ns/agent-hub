"""The code of the kit module: what a widget's page leads with. A thin root has no code; its domain module does."""


def facts(rec, today=None):
    """The headline facts of a widget; None for any other subject, so the core's own take over."""
    if rec.get("resourceType") != "Widget":
        return None
    return {"Kit says": "widget " + str(rec.get("id"))}
