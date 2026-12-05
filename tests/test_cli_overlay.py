"""`nova init --overlay <path | example name>` and `nova overlay status|review|upgrade`."""
import pytest

from nova import cli


@pytest.fixture
def scratch(tmp_path, monkeypatch):
    monkeypatch.setenv("NOVA_SECRET", "test-secret")
    monkeypatch.delenv("NOVA_ANCHORS", raising=False)
    return tmp_path / "state"


def test_init_overlay_by_example_name_stores_the_overlay(scratch, capsys):
    from nova.hub import Hub
    cli.main(["--state", str(scratch), "init", "--overlay", "harbourview"])
    assert "harbourview overlay" in capsys.readouterr().out
    hub = Hub(scratch)
    assert hub.db.get_setting("overlay").endswith("harbourview") and hub.db.get_setting("pack")
    cli.main(["--state", str(scratch), "overlay", "status"])
    assert "in force" in capsys.readouterr().out


def test_init_overlay_by_path(scratch):
    from nova import pack as packmod
    from nova.hub import Hub
    path = packmod.OVERLAYS_DIRS[0] / "harbourview"
    cli.main(["--state", str(scratch), "init", "--overlay", str(path)])
    assert Hub(scratch).db.get_setting("overlay") == str(path.resolve())


def test_unknown_overlay_and_missing_one(scratch, capsys):
    with pytest.raises(SystemExit, match="no overlay at nowhere"):
        cli.main(["--state", str(scratch), "init", "--overlay", "nowhere"])
    with pytest.raises(SystemExit) as stopped:
        cli.main(["--state", str(scratch), "init"])
    assert stopped.value.code == 2 and "name what to set up" in capsys.readouterr().err


def test_overlay_commands_need_an_overlay(scratch):
    from pathlib import Path
    neutral = Path(__file__).parent / "packs" / "neutral"   # a pack, not an overlay
    cli.main(["--state", str(scratch), "init", "--pack", str(neutral)])
    with pytest.raises(SystemExit, match="no overlay is installed"):
        cli.main(["--state", str(scratch), "overlay", "status"])
