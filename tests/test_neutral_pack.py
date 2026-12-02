"""A practice that is none of the shipped ones (tests/packs/neutral, a boatyard) runs on the core as it stands: what
the core used to take from the clinic (a role, a data class, a word) it now takes from the practice."""

import pytest

from test_core_is_neutral import yard  # noqa: F401  (the boatyard, built once)


def _app(hub):
    from nova.web.server import App
    return App(hub, dev=True)


def test_a_new_workflow_starts_in_the_practice_s_own_words(yard, hub):  # noqa: F811
    """The workflow a new one starts from names this practice's subject, a role its author holds, the role that
    hears when work is stuck and the subject's data class, and it is a workflow the hub accepts as written."""
    boatyard, _ = yard
    source = _app(boatyard)._new_workflow(boatyard.member("mel"))
    for said in ('record = "Holder"', 'starters = ["dock-office"]', 'role = "dock-office"', 'role = "yard-lead"',
                 '"record:berths"'):
        assert said in source, said
    wf = boatyard.check_workflow(source)
    assert wf.record == "Holder" and {s.role for s in wf.steps if s.role} == {"dock-office", "yard-lead"}
    clinic = _app(hub)._new_workflow(hub.member("jo"))
    assert 'record = "Patient"' in clinic and hub.check_workflow(clinic).record == "Patient"
    for other in ("front-desk", "practice-manager", "demographics"):   # the clinic's words stay in the clinic
        assert other not in source


def test_the_outbox_is_read_under_the_practice_s_own_message_class(yard, hub):  # noqa: F811
    """Who reads the outbox is who reads the data class the practice files messages under ([practice]
    message_class), whatever it is called: the core names no class of its own."""
    boatyard, _ = yard
    assert boatyard.message_class == "messages" and hub.message_class == "correspondence"
    app = _app(boatyard)
    assert app._may_open_outbox(boatyard.member("una")) and not app._may_open_outbox(boatyard.member("mel"))
    code, _, body = app.handle("GET", "/outbox", {"cookie": "nova_as=mel"}, b"")
    assert code == 403 and b"members who read messages" in body and b"correspondence" not in body
    assert _app(hub)._may_open_outbox(hub.member("jo"))   # the front desk reads the clinic's correspondence


def test_setting_up_a_practice_names_its_pack():
    """``init`` has no pack it assumes."""
    from nova import cli
    with pytest.raises(SystemExit) as stopped:
        cli.main(["init"])
    assert stopped.value.code == 2
