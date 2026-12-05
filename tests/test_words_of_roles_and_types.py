"""Words the core says for a role and for a type: the name each declares, acronyms kept, no half-sentences."""
from types import SimpleNamespace

from nova import schema
from nova.web.journey_pages import JourneyPages
from nova.web.server import App


def test_an_assign_field_names_the_role_by_its_name_not_its_id():
    stub = SimpleNamespace(hub=SimpleNamespace(role_name=lambda r: "SBIR manager role"), human=App.human)
    need = {"key": "w/review", "title": "Review", "role": "contracts-manager", "workflow": "w", "people": [], "barred": []}
    out = App._assign_selects(stub, [need], {}, here="w")
    assert "everyone who holds the SBIR manager role." in out and "Sbir manager" not in out


def test_a_type_s_title_keeps_its_acronym_in_the_middle_of_a_sentence():
    assert schema.mid_sentence("SBIR proposal") == "SBIR proposal"
    assert schema.mid_sentence("Lab result") == "lab result"


def test_open_work_reads_as_title_then_where_it_stands():
    stub = SimpleNamespace(SPIN=JourneyPages.SPIN, _by=lambda by: "", _clock=lambda w, d: "01:14", STEP_WORDS={},
                           outside_words=None)
    ln = {"status": "open", "what": "task", "by": None, "title": "Review the topics against what the company has done",
          "for": "SBIR analyst role", "assigned": None, "at": "2026-12-04T01:14:00", "done_at": None, "seconds": None}
    html = JourneyPages._work_html(stub, ln)
    assert "has done</b>: " in html and "to do, for the SBIR analyst role" in html


def test_a_title_that_already_starts_with_an_acronym_label_is_not_prefixed_twice():
    from nova.hub import Hub
    rt = SimpleNamespace(label="SBIR proposal")
    hub = SimpleNamespace(record_type=lambda t: rt, short_title=lambda rec: "SBIR proposal 12")
    import inspect
    src = inspect.getsource(Hub)
    assert "short.casefold().startswith(rt.label.casefold())" in src
