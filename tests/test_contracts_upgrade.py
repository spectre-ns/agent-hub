"""A hub that ran the contracts module before its types were renamed (version 6: SbirBatch and SbirProposal, keyed SBIRB-1 and
SBIR-1) upgrades to version 8 and keeps its records: the same ids, keys, links and sealed ones too. The old module is the
current one written back with the old type names (the files copied and the two names put back), so the test follows the module.

The overlay of that hub says its old keys in ``[types.*]`` once the module brings the new types; the keys the records hold are then
the keys of the types."""

import re
import shutil
from pathlib import Path

import pytest

from nova import pack as packmod
from nova.hub import Hub, Invalid, member_ref

ROOT = Path(__file__).parent.parent
ACCOUNTING = ROOT / "tests" / "packs" / "accounting"
WORDS = '''
[types.ContractBatch]
key = "SBIRB"
label = "SBIR batch"
plural = "SBIR batches"

[types.ContractProposal]
key = "SBIR"
label = "SBIR proposal"
plural = "SBIR proposals"
'''
OLD_NAMES = (("ContractBatch", "SbirBatch"), ("ContractProposal", "SbirProposal"))
ME = {"id": "pack:contracts", "kind": "automation", "name": "Demo", "status": "active"}


def written_back(modules: Path) -> None:
    """The contracts module as version 6 had it: its types under their old names and keys, no ``replaces_types``."""
    d = modules / "contracts"
    for p in sorted(d.rglob("*")):
        if p.is_file() and p.suffix in (".toml", ".py", ".md"):
            text = p.read_text()
            for new, old in OLD_NAMES:
                text = text.replace(new, old)
            p.write_text(text)
    for new, old in OLD_NAMES:
        (d / "types" / f"{new}.toml").rename(d / "types" / f"{old}.toml")
    for t, key in (("SbirBatch", "SBIRB"), ("SbirProposal", "SBIR")):
        f = d / "types" / f"{t}.toml"
        f.write_text(re.sub(r'^key = "[A-Z]+"', f'key = "{key}"', f.read_text(), count=1, flags=re.M))
    m = d / "module.toml"
    text = re.sub(r"^replaces_types = .*\n", "", m.read_text(), flags=re.M)
    m.write_text(text.replace('version = "8"', 'version = "6"', 1))


@pytest.fixture
def old(tmp_path, monkeypatch):
    monkeypatch.setenv("NOVA_SECRET", "test-secret")
    modules = tmp_path / "modules"
    shutil.copytree(ROOT / "modules", modules, ignore=shutil.ignore_patterns("__pycache__"))
    new_contracts = tmp_path / "contracts-new"
    shutil.copytree(modules / "contracts", new_contracts)
    written_back(modules)
    monkeypatch.setattr(packmod, "MODULES_DIR", modules)
    practice = tmp_path / "accounting"
    shutil.copytree(ACCOUNTING, practice, ignore=shutil.ignore_patterns("__pycache__"))
    (practice / "pack.toml").write_text('modules = ["wiki", "contracts"]\n' + (practice / "pack.toml").read_text())
    h = Hub(None, pack=str(practice))
    h.install(str(practice))
    lee = h.member("lee")
    h._create_member(lee, {"id": "kai", "kind": "person", "name": "Kai Murray", "roles": []})
    h.authz.write([("practice:main", "policy_owner", member_ref("kai")), ("role:contracts-lead", "assignee", member_ref("lee"))])
    space = made(h, "WikiSpace", {"name": "Opportunities"})
    owner = {"reference": f"WikiSpace/{space['id']}"}
    h.batches = [made(h, "SbirBatch", {"title": f"SBIR topics: month {i}", "keeper": "lee", "owned_by": owner,
                                                    "period": f"2026-0{i}"}) for i in (1, 2)]
    batch = f"SbirBatch/{h.batches[1]['id']}"
    h.proposals = [made(h, "SbirProposal", {"title": f"Topic {i}", "topic_number": f"A26-00{i}",
                                                         "owned_by": {"reference": batch}, "batch": {"reference": batch}})
                   for i in (1, 2)]
    h.pack_dir, h.new_contracts, h.modules = practice, new_contracts, modules
    return h


def made(h, rtype, data):
    try:
        return h.create_record(ME, rtype, data)
    except Invalid as exc:
        raise AssertionError(f"{exc}: {exc.problems}") from None


def move_to_new_module(h):
    shutil.rmtree(h.modules / "contracts")
    shutil.copytree(h.new_contracts, h.modules / "contracts")


def test_the_old_hub_has_the_old_types_and_keys(old):
    assert [b["meta"]["key"] for b in old.batches] == ["SBIRB-1", "SBIRB-2"]
    assert [p["meta"]["key"] for p in old.proposals] == ["SBIR-1", "SBIR-2"]
    assert old.module_version("contracts") == "6" and old.record_type("SbirBatch") and not old.record_type("ContractBatch")


def test_the_upgrade_keeps_the_records_and_their_keys_under_the_overlay_s_words(old):
    lee, kai = old.member("lee"), old.member("kai")
    move_to_new_module(old)
    old.approve_module_code(kai, "contracts")
    got = old.upgrade_module(lee, "contracts")
    assert got["retyped"] == {"ContractBatch": 2, "ContractProposal": 2}
    for b in old.batches:
        now = old.records.read("ContractBatch", b["id"])
        assert now["meta"]["key"] == b["meta"]["key"] and now["title"] == b["title"] and old.records.read("SbirBatch", b["id"])
    for p in old.proposals:
        now = old.records.read("ContractProposal", p["id"])
        assert now["meta"]["key"] == p["meta"]["key"] and now["batch"] == p["batch"] | {
            "reference": p["batch"]["reference"].replace("SbirBatch", "ContractBatch")}
        assert now["owned_by"]["reference"].startswith("ContractBatch/")
    assert not old.records.search("SbirBatch", limit=1) and not old.records.search("SbirProposal", limit=1)
    assert old.db.records.count({"type": {"$in": ["SbirBatch", "SbirProposal"]}}) == 0
    assert old._active_row("type", "SbirBatch") is None and old._active_row("type", "ContractBatch") is not None
    assert old.track.verify()["ok"]
    # the practice then says the keys its records have, in the overlay; the type the module brought takes them
    (old.pack_dir / "pack.toml").write_text((old.pack_dir / "pack.toml").read_text() + WORDS)
    old.review_pack(kai)
    done = old.upgrade_pack(lee)
    assert {(p["kind"], p["id"]) for p in done["proposed"]} >= {("type", "ContractBatch"), ("type", "ContractProposal")}
    for p in done["proposed"]:
        if p["kind"] == "type":
            old.approve(kai, "type", p["id"], p["version"])
    assert old.record_type("ContractProposal").key == "SBIR" and old.record_type("ContractBatch").key == "SBIRB"
    nxt = made(old, "ContractProposal", {"title": "Topic 3", "topic_number": "A26-003",
                                                      "owned_by": {"reference": f"ContractBatch/{old.batches[1]['id']}"},
                                                      "batch": {"reference": f"ContractBatch/{old.batches[1]['id']}"}})
    assert nxt["meta"]["key"] == "SBIR-3"  # the counter the old type left goes on
    assert old.find_key(None, "SBIR-1")["ref"] == f"ContractProposal/{old.proposals[0]['id']}"
