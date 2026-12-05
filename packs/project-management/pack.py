"""A project-based organisation. The pack itself is lean (who the work is for, its directors and its people); the work is
the project-management module's. What is here is the clients' demo: who the work is for, a client, an internal team and a
community. A practice that wants projects, a handbook, a statement of work and contacts requires the modules and makes its
own data: overlays/openteams does (scripts/demo.py)."""

from nova import schema


def summarize(rec: dict) -> str | None:
    if rec.get("resourceType") == "Client":
        return f"{rec.get('name', '')} ({rec.get('kind', '')})"
    return None  # the core names the rest from their types


def demo(hub) -> None:
    people = [m for m in hub.members("person") if m.get("status") == "active"]
    owners = [m for m in people if hub.is_policy_owner(m)]
    if not owners:
        return
    me = {"id": "pack:project-management", "kind": "automation", "name": "Demo", "status": "active"}
    keeper = next((m for m in people if "account-manager" in (m.get("roles") or [])), owners[0])["id"]
    rt = hub.record_type("Client")
    for name, kind, contact, email in (
            ("Lakeshore Credit Union", "client", "Marie Dubois", "marie.dubois@lakeshore.example"),
            ("Our own engineering teams", "internal", "The platform group", None),
            ("Sandpiper open-source community", "community", "The maintainers' list", "maintainers@sandpiper.example")):
        rec = {}
        for field, v in {"name": name, "kind": kind, "contact_name": contact, "email": email, "responsible": keeper,
                         "active": True}.items():
            if v is not None:
                f = rt.field(field)
                rec = schema.set_in(rec, schema.locate(rec, f["path"], f["with"]).split("."), v, f["with"])
        hub.create_record(me, "Client", rec)


# ------------------------------------------------------------------------------------------------------ upgrades
def upgrade_config_assistant(hub, actor):
    """3: the configuration assistant. Added where it is not here, doing nothing yet (no skill, drafts nothing); what
    makes it draft (its skill and ``drafts_config``) is proposed, for a policy owner other than whoever proposed it to
    approve. Sponsored by a director who is a policy owner."""
    if hub.db.members.get("config-assistant") is not None or hub.pack.skills.get("config-drafting") is None:
        return {"agents_added": 0}
    sponsor = next((m["id"] for m in hub.members("person") if m["status"] == "active" and hub.is_policy_owner(m)),
                   None)
    if sponsor is None:
        return {"agents_added": 0, "agent_kept_out": "no policy owner here to sponsor the configuration assistant"}
    hub._create_member(actor, {"id": "config-assistant", "kind": "agent", "name": "Configuration assistant",
                               "title": "Explains how the practice is set up and drafts changes to it",
                               "sponsor": sponsor, "roles": [], "profile": {"max_risk": "low", "skills": []}})
    hub.propose_agent_profile(actor, "config-assistant",
                              {"max_risk": "low", "skills": ["config-assistant", "config-drafting"], "drafts_config": True},
                              "Project-management 3: the configuration assistant explains how the practice is set up "
                              "and, in a chat with a policy owner or someone who manages members, drafts changes a "
                              "person files and another policy owner approves")
    return {"agents_added": 1, "profiles_proposed": 1}


UPGRADES = {"3-config-assistant": upgrade_config_assistant}
