"""Read a video script written to the series format (FORMAT.md) into scenes the pipeline can render.

The script is for people: what each scene shows, which callouts it boxes, and the exact words spoken. What the
browser does in a scene comes from the video's directions file (directions/<slug>.toml) when it has one; without
one, a scene signs in as its member, opens its page (a /path in its "page:" line), and boxes each callout's quoted
element as the sentence that names it is spoken.
"""
import re
from dataclasses import dataclass, field
from pathlib import Path

CALLOUT = re.compile(r'^\[(Agent at work|Person decides|Automation|Rule)\]\s*"(.+?)"\s*(?:on\s+(.*))?$')
KINDS = {"Agent at work": "agent", "Person decides": "person", "Automation": "automation", "Rule": "rule"}


@dataclass
class Callout:
    kind: str          # agent, person, automation or rule
    label: str         # the words shown on screen
    on: str            # the element, as the script describes it
    target: str = ""   # the text or selector the box is drawn round (directions, or the quoted part of `on`)


@dataclass
class Scene:
    n: int
    name: str
    member: str | None        # None: a card, not a hub page
    page: str
    path: str | None          # the URL path, when the page line gives one
    shots: list[str]
    callouts: list[Callout]
    narration: str
    backed_by: str
    raw: dict = field(default_factory=dict)

    @property
    def portal(self) -> bool:
        """A scene on the portal's public pages ("sign in as: none: the portal's public form"): no one signs in, but
        it is a page, not a card."""
        who = (self.raw.get("sign in as") or {}).get("value", "")
        return self.member is None and "portal" in who.lower()


@dataclass
class Script:
    title: str
    meta: dict
    scenes: list[Scene]
    gaps: list[str]
    questions: list[str]
    path: Path

    @property
    def slug(self) -> str:
        return self.meta.get("slug") or self.path.stem

    @property
    def pack(self) -> str:
        return (self.meta.get("pack") or "medical-device").split()[0]


def _bullets(lines: list[str]) -> dict:
    """The scene's '- key: value' bullets, each with its indented sub-list."""
    out, key = {}, None
    for ln in lines:
        m = re.match(r"^- ([a-z ]+):\s*(.*)$", ln)
        if m:
            key = m.group(1).strip()
            out[key] = {"value": m.group(2).strip(), "items": []}
        elif key and re.match(r"^\s+(?:\d+\.|-)\s+", ln):
            out[key]["items"].append(re.sub(r"^\s+(?:\d+\.|-)\s+", "", ln).strip())
        elif key and ln.strip() and out[key]["items"]:
            out[key]["items"][-1] += " " + ln.strip()
        elif key and ln.strip():
            out[key]["value"] += " " + ln.strip()
    return out


def _unquote(s: str) -> str:
    s = s.strip()
    if len(s) >= 2 and s[0] == '"' and s[-1] == '"':
        return s[1:-1]
    return s


def _target(on: str) -> str:
    """The text to box: the first quoted phrase in the element's description ("the note “...”", 'the "Review by"
    field'), else nothing (the directions give it, or the callout shows as a caption-free banner)."""
    m = re.search(r'"([^"]+)"', on or "") or re.search(r"“([^”]+)”", on or "")
    return m.group(1) if m else ""


def parse(path: str | Path) -> Script:
    path = Path(path)
    text = path.read_text()
    title = re.search(r"^# (.+)$", text, re.M).group(1).strip()
    parts = re.split(r"^## ", text, flags=re.M)
    meta = {}
    for ln in parts[0].splitlines():
        m = re.match(r"^- ([a-z ]+):\s*(.*)$", ln)
        if m:
            meta[m.group(1).strip()] = m.group(2).strip()
    scenes, gaps, questions = [], [], []
    for part in parts[1:]:
        head, *body = part.splitlines()
        if head.lower().startswith("ui gaps"):
            gaps = [re.sub(r"^- ", "", ln) for ln in body if ln.startswith("- ")]
            continue
        if head.lower().startswith("open questions"):
            questions = [re.sub(r"^- ", "", ln) for ln in body if ln.startswith("- ")]
            continue
        m = re.match(r"Scene (\d+):\s*(.*)", head)
        if not m:
            continue
        b = _bullets(body)
        who = b.get("sign in as", {}).get("value", "")
        # the member id, without the note that may follow it ("omar: the switch from Kayla is a cut")
        member = re.match(r"[\w.-]+", who).group(0) if who and not who.lower().startswith("none") else None
        page = b.get("page", {}).get("value", "")
        pm = re.search(r"\((/[^)\s,;]*)\)", page) or re.match(r"^(/[^\s,;]*)", page)
        callouts = []
        for item in b.get("callouts", {}).get("items", []):
            cm = CALLOUT.match(item)
            if cm:
                on = (cm.group(3) or "").strip()
                callouts.append(Callout(KINDS[cm.group(1)], cm.group(2), on, _target(on)))
        scenes.append(Scene(int(m.group(1)), m.group(2).strip(), member, page, pm.group(1) if pm else None,
                            b.get("shots", {}).get("items", []), callouts,
                            _unquote(b.get("narration", {}).get("value", "")),
                            b.get("backed by", {}).get("value", ""), b))
    return Script(title, meta, scenes, gaps, questions, path)


def card_text(scene: Scene) -> tuple[str, list[str]]:
    """A card scene's title and lines: the quoted phrases of its shots, the first being the title."""
    quoted = []
    for shot in scene.shots:
        quoted += re.findall(r'"([^"]+)"', shot)
    if not quoted:
        return scene.name, []
    return quoted[0], quoted[1:]


if __name__ == "__main__":
    import sys
    s = parse(sys.argv[1])
    print(s.title, s.meta)
    for sc in s.scenes:
        print(f"{sc.n} {sc.name!r} as={sc.member} path={sc.path} shots={len(sc.shots)} "
              f"callouts={[(c.kind, c.label, c.target) for c in sc.callouts]}\n   {sc.narration[:90]}")
    print("gaps", len(s.gaps), "questions", len(s.questions))
