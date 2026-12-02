"""The series' closing panel: a schooner riding a calm swell, the name and the three beats at its left.

    html(spec) -> str                    the whole page (1920x1080, inline SVG and CSS; nothing is loaded from outside)
    plan(spec, n_sentences) -> {k: n}    as sentence k (1-based) starts, call window.reveal(n) on that page

A spec has three fields, each optional:

    title     the name, large at the left ("Schooner")
    beats     the three beats (words, or {who, text}), tinted agent violet, person teal and Schooner blue
    cta       a line under them; without one its line's height is kept blank, so the card never moves

How it builds, in steps (the page's interface is the story cards', pipeline/storycards.py):

    0   the sea, and the ship sailing in from the left edge (2.5 s, easing out): there when the page opens
    1   the title
    2-4 the beats, one a step; as each comes in, one sail takes a soft wash of its colour and keeps it: the headsails
        the first's, the foresail the second's, the mainsail the third's
    5   the call to action, when there is one

    window.STEPS       the last step's number
    window.reveal(n)   shows every step up to n; the same n, or a lower one, changes nothing. Several steps in one
                       call come 0.3 s apart; past the last step (reveal(1e9)) the finished card comes at once. It
                       returns the milliseconds the build takes to settle (0 when nothing changed).
    window.audit()     what a still of it measures (the smallest type, what is outside the frame's margin, how low
                       the words and the ship go), as the story cards' audit does

Its motion never stops: three layers of swell move to the left in seamless loops (the nearer ones faster), and the
ship, once in place, rides the middle one: it rises and falls with the crest under it and pitches with its slope.
Every frame of it reads as a still. Words and ship stay above y = 800 (the burned-in captions' band); only the sea
goes below it, and only the sea runs off the frame.

    python3 marketing/videos/pipeline/closing.py     plan()'s examples, and the loops' periods
"""
from __future__ import annotations

import math
import re
from html import escape

W, H = 1920, 1080
MARGIN = 0.05           # of the frame, each side: nothing but the sea is drawn outside it
SMALLEST = 30           # px: no type under this
CAPTIONS = 800          # px from the top: words and ship end here; the burned-in captions' box starts at 836
GROUND = "#0f1b2d"

# The series' three, as the story cards tint them (pipeline/storycards.py, ACTORS): `tint` for type, `fill` for a mark
# (here, the wash a sail takes).
ACTORS = {
    "agent": {"fill": "#7c3aed", "tint": "#a78bfa"},
    "person": {"fill": "#0d9488", "tint": "#14b8a6"},
    "hub": {"fill": "#3b82f6", "tint": "#7dd3fc"},
    "other": {"fill": "#475569", "tint": "#cbd5e1"},
}
BEATS = [("agent", "Agents prepare."), ("person", "People decide."), ("hub", "Schooner does the rest.")]
SAILS = ["head", "fore", "main"]   # the sail each beat washes, in the beats' order

# ------------------------------------------------------------------------------------------------------- the sea
# Each layer is a curve that repeats every `length` px (a sum of sines whose wavelengths divide it), filled to the
# frame's foot and moved left by exactly one `length` a loop, so the loop has no seam. Nearer layers sit lower, swell
# higher and move faster. Their colours are opaque: each is its blue laid over the layer behind it (#1d4ed8 at 30 %
# over #16304f, then #3b82f6 at 18 % over that), so the hull under the middle one is hidden and nothing bands.
# (key, mean y, length px, seconds a loop, [(harmonic, amplitude px, phase)], colour)
SEA = [
    ("far", 738, 720, 12.0, [(3, 3.2, 0.4), (2, 2.4, 1.9), (5, 0.9, 0.2)], "#16304f"),
    ("mid", 777, 960, 9.6, [(2, 7.0, 0.0), (1, 2.6, 2.2), (3, 1.8, 4.1)], None),
    ("near", 872, 1440, 11.0, [(2, 11.0, 1.3), (1, 5.0, 0.3), (3, 3.0, 2.6)], None),
]
RIDE = "mid"        # the layer the ship rides
RIDE_HARMONIC = 2   # the component of it the ship follows: its period is the ride's (9.6 s / 2 = 4.8 s)
HEAVE = 5.0         # px the ship rises and falls each way
PITCH = 1.4         # degrees it pitches each way

# Where the ship is: the middle of its waterline, once it has sailed in. Its drawing is 560 px from the main boom's
# end to the bowsprit's tip, with that middle 250 px from the boom's end.
SHIP_X, SHIP_Y = 1450, 776
SAIL_IN = 1790      # px it sails in from: wholly out of the frame, its bowsprit just past the left edge
SAIL_IN_S = 2.5


def _mix(top: str, under: str, alpha: float) -> str:
    t = [int(top[i:i + 2], 16) for i in (1, 3, 5)]
    u = [int(under[i:i + 2], 16) for i in (1, 3, 5)]
    return "#" + "".join(f"{round(alpha * a + (1 - alpha) * b):02x}" for a, b in zip(t, u))


SEA_COLOURS = {"far": "#16304f"}
SEA_COLOURS["mid"] = _mix("#1d4ed8", SEA_COLOURS["far"], 0.30)
SEA_COLOURS["near"] = _mix("#3b82f6", SEA_COLOURS["mid"], 0.18)
CREST = "#93c5fd"   # the nearest layer's crest line, thin and faint


def _surface(length: float, waves, mean: float, u: float) -> float:
    return mean + sum(a * math.sin(2 * math.pi * k * u / length + p) for k, a, p in waves)


def _layer(key: str, mean: float, length: int, seconds: float, waves, _colour) -> str:
    """One layer of swell: an SVG as wide as the frame and one length more, its curve sampled every 3 px (the
    samples repeat with the curve, so the loop's two ends are the same picture), moved left one length a loop."""
    left, span = -40, W + length + 80
    step = length / round(length / 3)
    xs = [left + i * step for i in range(int(span / step) + 2)]
    pts = " ".join(f"{x:.2f},{_surface(length, waves, mean, x):.2f}" for x in xs)
    end = xs[-1]
    fill = f'<path d="M{pts} L{end:.2f},{H + 20} L{left},{H + 20} Z" fill="{SEA_COLOURS[key]}"/>'
    crest = (f'<path d="M{pts}" fill="none" stroke="{CREST}" stroke-opacity=".38" stroke-width="2" '
             f'stroke-linejoin="round"/>' if key == "near" else "")
    return (f'<div class="sea {key}" style="--len:{-length}px;--loop:{seconds:g}s">'
            f'<svg width="{span}" height="{H + 20}" viewBox="{left} 0 {span} {H + 20}" aria-hidden="true">'
            f'{fill}{crest}</svg></div>')


def _ride_keyframes() -> str:
    """The ship's heave and pitch, sampled from the swell under it: up as the crest of the ride's main component
    passes under its middle, and tilted with that crest's slope (bow up as it rises). One period of that component,
    in 48 stops (between them the motion is a straight line, a fiftieth of a pixel from the curve at most)."""
    key, mean, length, seconds, waves, _ = next(x for x in SEA if x[0] == RIDE)
    k, a, p = next(w for w in waves if w[0] == RIDE_HARMONIC)
    period = seconds / k
    v = length / seconds
    stops = []
    for i in range(49):
        t = period * i / 48
        theta = 2 * math.pi * k * (SHIP_X + v * t) / length + p
        heave = HEAVE * math.sin(theta)                 # with the water: its y goes down as the surface goes down
        pitch = PITCH * math.cos(theta)                 # the slope, + when the surface falls toward the bow
        stops.append(f"{100 * i / 48:.3f}%{{transform:translate(0,{heave:.3f}px) rotate({pitch:.4f}deg)}}")
    return "@keyframes ride{" + "".join(stops) + "}", period


# ------------------------------------------------------------------------------------------------------- the ship
# Drawn sailing right, in px: x from the main boom's end (0) to the bowsprit's tip (560), y up from the waterline
# (0, negative above it). Two masts raked aft, the mainmast (aft) the taller; gaff main and foresail; jib and
# staysail from the bowsprit and stem head to the foremast; a long low hull with a raking stem, a little sheer and a
# counter stern; a pennant at the main masthead.
MAIN = ((190, -25), (161, -425))   # the mainmast: foot at the deck, head
FORE = ((328, -27), (305, -362))


def _on(mast, y):
    """The point on a mast at height y."""
    (x0, y0), (x1, y1) = mast
    return x0 + (x1 - x0) * (y - y0) / (y1 - y0), y


def _p(*pts):
    return " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)


def _ship() -> str:
    hull_c, top_c, stripe_c = "#e2e8f0", "#94a3b8", "#3b82f6"
    under_c = SEA_COLOURS[RIDE]   # where the swell dips below the waterline, it reads as water hugging the hull
    sail_c, shade_c, spar_c, line_c = "#f8fafc", "#d3dce8", "#a7b4c6", "#a7b4c6"

    # the hull, above and below the water (the middle layer of swell hides what is under it)
    hull = ("M26,-38 C140,-28 330,-23 462,-50 C458,-33 446,-11 418,0 "
            "Q404,26 340,30 L120,30 Q92,28 84,0 C68,-8 50,-16 38,-22 Z")
    sheer = "M26,-38 C140,-28 330,-23 462,-50"

    mt, mth = _on(MAIN, -52), _on(MAIN, -330)          # main: tack, throat
    mpk, mcl = (44, -394), (3, -66)                     # peak, clew
    ft, fth = _on(FORE, -50), _on(FORE, -300)
    fpk, fcl = (205, -350), (204, -58)
    jhd, jtk, jcl = _on(FORE, -336), (551, -62), (432, -96)    # jib: head, tack, clew
    shd, stk, scl = _on(FORE, -252), (454, -54), (360, -60)    # staysail

    def gaff_sail(tack, throat, peak, clew, roach, shade_in):
        """A four-sided sail: luff up the mast, head along the gaff, a leech with a little roach, foot on the boom.
        Its shade is the band along the leech, its inner edge curving like the sail's belly."""
        mx, my = (peak[0] + clew[0]) / 2 - roach, (peak[1] + clew[1]) / 2
        outline = f"M{_p(tack)} L{_p(throat)} L{_p(peak)} Q{_p((mx, my))} {_p(clew)} Z"
        # the shade: from a point along the gaff to one along the boom, bowed toward the luff
        g = (peak[0] + (throat[0] - peak[0]) * shade_in, peak[1] + (throat[1] - peak[1]) * shade_in)
        b = (clew[0] + (tack[0] - clew[0]) * shade_in, clew[1] + (tack[1] - clew[1]) * shade_in)
        cx, cy = (g[0] + b[0]) / 2 + 14, (g[1] + b[1]) / 2
        shade = f"M{_p(peak)} L{_p(g)} Q{_p((cx, cy))} {_p(b)} L{_p(clew)} Q{_p((mx, my))} {_p(peak)} Z"
        return outline, shade

    def head_sail(head, tack, clew, shade_in):
        """A three-sided sail: luff up its stay, a leech and a foot each with a little curve."""
        lx, ly = (head[0] + clew[0]) / 2 - 6, (head[1] + clew[1]) / 2 + 2
        fx, fy = (tack[0] + clew[0]) / 2, (tack[1] + clew[1]) / 2 + 7
        outline = f"M{_p(head)} L{_p(tack)} Q{_p((fx, fy))} {_p(clew)} Q{_p((lx, ly))} {_p(head)} Z"
        t = (clew[0] + (tack[0] - clew[0]) * shade_in, clew[1] + (tack[1] - clew[1]) * shade_in + 4)
        cx, cy = (head[0] + t[0]) / 2 + 8, (head[1] + t[1]) / 2 + 8
        shade = (f"M{_p(head)} Q{_p((cx, cy))} {_p(t)} Q{_p(((t[0] + clew[0]) / 2, (t[1] + clew[1]) / 2 + 3))} "
                 f"{_p(clew)} Q{_p((lx, ly))} {_p(head)} Z")
        return outline, shade

    main = gaff_sail(mt, mth, mpk, mcl, 9, 0.36)
    fore = gaff_sail(ft, fth, fpk, fcl, 7, 0.36)
    jib = head_sail(jhd, jtk, jcl, 0.42)
    stay = head_sail(shd, stk, scl, 0.42)

    def sail(name, shape):
        outline, shade = shape
        return (f'<path d="{outline}" fill="{sail_c}"/><path d="{shade}" fill="{shade_c}"/>'
                f'<path class="wash {name}" d="{outline}"/>')

    sails = sail("head", stay) + sail("head", jib) + sail("fore", fore) + sail("main", main)

    def spar(a, b, w):
        return f'<line x1="{a[0]:.1f}" y1="{a[1]:.1f}" x2="{b[0]:.1f}" y2="{b[1]:.1f}" stroke-width="{w}"/>'

    spars = "".join([
        spar(MAIN[0], MAIN[1], 5), spar(FORE[0], FORE[1], 5),
        spar((450, -46), (562, -61), 4.5),                       # bowsprit
        spar(_on(MAIN, -50), (0, -64), 4), spar(_on(FORE, -48), (200, -56), 3.5),   # booms
        spar(mth, mpk, 3.5), spar(fth, fpk, 3),                  # gaffs
    ])
    rig = "".join([
        spar((560, -61), (416, -2), 1.4),                        # bobstay
        spar(_on(MAIN, -415), _on(FORE, -352), 1.2),             # spring stay, masthead to masthead
    ])
    pennant = ('<path class="pennant" d="M161,-430 Q133,-430 104,-424 Q133,-421 161,-419 Z" '
               'fill="url(#pen)"/>')

    return f"""
<defs>
  <linearGradient id="pen" x1="1" x2="0" y1="0" y2="0"><stop offset="0" stop-color="#7c3aed"/>
    <stop offset="1" stop-color="#14b8a6"/></linearGradient>
  <clipPath id="hullclip"><path d="{hull}"/></clipPath>
</defs>
<g class="dry">
<g class="rig" stroke="{line_c}" stroke-linecap="round" opacity=".7">{rig}</g>
{sails}
<g class="spars" stroke="{spar_c}" stroke-linecap="round">{spars}</g>
{pennant}
</g>
<g class="hull">
  <path d="{hull}" fill="{hull_c}"/>
  <g clip-path="url(#hullclip)">
    <rect x="0" y="-9" width="480" height="4" fill="{stripe_c}"/>
    <rect x="0" y="-5" width="480" height="40" fill="{under_c}"/>
  </g>
  <path class="dry" d="{sheer}" fill="none" stroke="{top_c}" stroke-width="3" stroke-linecap="round"/>
</g>"""


# ------------------------------------------------------------------------------------------------------- spec
def words(text) -> str:
    return escape(re.sub(r"\b(ISO|CFR|21) (?=\d|CFR)", "\\1\u00a0", "" if text is None else str(text)))


def _who(who) -> str:
    who = str(who or "").strip().lower()
    who = {"people": "person", "persons": "person", "agents": "agent", "automation": "hub", "the hub": "hub",
           "schooner": "hub"}.get(who, who)
    return who if who in ACTORS else "other"


def _beats(spec: dict) -> list[tuple[str, str]]:
    """The beats: the series' three, or the spec's own (words, or {who, text}); three at most, one for each sail."""
    given = spec.get("beats")
    given = list(given) if isinstance(given, (list, tuple)) else ([] if given in (None, "") else [given])
    out = []
    for k, beat in enumerate(given[:3]):
        if isinstance(beat, dict):
            out.append((_who(beat.get("who")), str(beat.get("text", ""))))
        else:
            out.append((BEATS[k][0], str(beat)))
    return out or BEATS


def _cta(spec: dict) -> str:
    return str(spec.get("cta") or "").strip()


def steps(spec: dict) -> int:
    """The last step: the title, a step for each beat, and the call to action when there is one."""
    spec = spec or {}
    return 1 + len(_beats(spec)) + (1 if _cta(spec) else 0)


def plan(spec: dict, n_sentences: int) -> dict[int, int]:
    """{sentence (1-based): the step to reveal as it starts}. The title on sentence 1, a beat on each of the next
    three, the call to action on the one after; with fewer sentences they share them, the later steps doubling up
    first, so the last step is reached by the last sentence and the title still comes alone when it can."""
    last, n = steps(spec), int(n_sentences)
    if n < 1:
        return {}
    out: dict[int, int] = {}
    for step in range(1, last + 1):
        sentence = step if last <= n else math.ceil(step * n / last)
        out[sentence] = step
    return out


# ------------------------------------------------------------------------------------------------------- the page
CSS = """
*{box-sizing:border-box}
html,body{margin:0;width:100%;height:100%;background:#0f1b2d;color:#f8fafc;overflow:hidden;
  font-family:"Ubuntu Sans","Ubuntu","DejaVu Sans",sans-serif;font-kerning:normal;text-rendering:geometricPrecision}
body{--s:1}
h1,p{margin:0;padding:0;font-weight:400}

/* the sea: three layers, each moved left one length a loop */
.sea{position:absolute;left:-40px;top:0;will-change:transform;animation:swell var(--loop) linear infinite}
.sea svg{display:block}
@keyframes swell{from{transform:translateX(0)}to{transform:translateX(var(--len))}}

/* the ship: sails in, then rides */
.ship{position:absolute;left:{ship_left}px;top:{ship_top}px;width:{ship_w}px;height:{ship_h}px;
  animation:sail {sail_s}s cubic-bezier(.37,.55,.45,1) both}
.ship svg{display:block;overflow:visible}
@keyframes sail{from{transform:translateX(-{sail_in}px)}to{transform:none}}
.ride{animation:ride {ride_s}s linear infinite}
{ride}
.pennant{animation:flutter 1.7s ease-in-out infinite alternate}
@keyframes flutter{
  from{d:path("M161,-430 Q133,-431 104,-425 Q133,-421 161,-419 Z")}
  to{d:path("M161,-430 Q131,-427 105,-421 Q134,-418 161,-419 Z")}}
.wash{opacity:0;fill:var(--c);transition:opacity 1.6s ease calc(var(--b,0s) + .25s)}
.wash.on{opacity:.18}
.wash.head{--c:{head}}.wash.fore{--c:{fore}}.wash.main{--c:{main}}

/* the words: at the left, as on every card; the script below sets their height */
.content{position:absolute;left:180px;top:100px;width:960px;
  text-shadow:0 0 22px rgba(15,27,45,.9),0 0 6px rgba(15,27,45,.6)}
.bar{width:96px;height:8px;border-radius:4px;background:linear-gradient(90deg,#7c3aed,#0f766e);
  margin-bottom:calc(var(--s)*40px)}
h1{font-size:max(80px,calc(var(--s)*168px));font-weight:700;letter-spacing:-.035em;line-height:1;
  margin-bottom:calc(var(--s)*36px);text-wrap:balance}
h1.long{font-size:max(64px,calc(var(--s)*120px));line-height:1.04}
.beats{font-size:max(40px,calc(var(--s)*58px));line-height:1.25;font-weight:600;letter-spacing:-.01em}
.beats span{display:block;color:var(--t)}
.cta{font-size:38px;line-height:1.35;min-height:1.35em;margin-top:calc(var(--s)*30px);font-weight:500;
  text-wrap:balance}
{actors}

/* what builds: off until its step is revealed. --b is its step's place in the call */
.content [data-step]{opacity:0;transform:translateY(16px);
  transition:opacity .6s ease var(--b,0s),transform .6s ease var(--b,0s)}
.content [data-step].on{opacity:1;transform:none}
"""

JS = """
(function () {
  var d = document, body = d.body, content = d.querySelector('.content');
  var TOP = 64, FLOOR = {floor}, GAP = 0.3;

  // The words at full size, or as much smaller as it takes to end above the sea (type keeps its floor), placed
  // in the middle of the space above it.
  function tall() { return content.getBoundingClientRect().height; }
  function scale(s) { body.style.setProperty('--s', s); }
  if (tall() > FLOOR - TOP) {
    var lo = 0.5, hi = 1;
    for (var i = 0; i < 9; i++) {
      var mid = (lo + hi) / 2;
      scale(mid);
      if (tall() > FLOOR - TOP) hi = mid; else lo = mid;
    }
    scale(lo);
  }
  var h = tall();
  content.style.top = Math.round(Math.max(TOP, Math.min((TOP + FLOOR) / 2 - h / 2, FLOOR - h))) + 'px';

  var els = [].slice.call(d.querySelectorAll('[data-step]'));
  var last = 0, cur = 0;
  els.forEach(function (e) { e._k = parseInt(e.getAttribute('data-step'), 10) || 0; if (e._k > last) last = e._k; });

  window.STEPS = last;
  window.reveal = function (n) {
    n = Number(n);
    var to = Math.min(Math.floor(n), last);
    if (!(to > cur)) return 0;                      // the same step, a lower one, or not a number: nothing changes
    var whole = n > last, from = cur, wait = 0;     // past the last step: the finished card, at once
    cur = to;
    els.forEach(function (e) {
      var k = e._k;
      if (k > from && k <= to) {
        var b = whole ? 0 : (k - from - 1) * GAP;   // seconds after the call's first step
        e.style.setProperty('--b', b + 's');
        e.classList.add('on');
        wait = Math.max(wait, b + (e.classList.contains('wash') ? 1.85 : 0.6));
      }
    });
    body.setAttribute('data-shown', cur);
    return Math.round((wait + 0.15) * 1000);
  };

  // A still, measured: the smallest type showing, what is outside the frame's margin (the sea may be), how low
  // the words go, and where the ship is. For the preview; the recording does not call it.
  window.audit = function () {
    var W = innerWidth, H = innerHeight, mx = W * {margin}, my = H * {margin}, out = [], small = 1e9, low = 0;
    function box(r, what) {
      if (r.width < 1 || r.height < 1) return;
      if (r.left < mx - 0.5 || r.right > W - mx + 0.5 || r.top < my - 0.5 || r.bottom > H - my + 0.5) out.push(what);
    }
    function shown(e) {
      for (; e && e !== body; e = e.parentElement) if (getComputedStyle(e).opacity === '0') return false;
      return true;
    }
    var walk = d.createTreeWalker(content, NodeFilter.SHOW_TEXT);
    for (var t = walk.nextNode(); t; t = walk.nextNode()) {
      var p = t.parentElement, said = t.nodeValue.trim().slice(0, 40);
      if (!said || !p || !shown(p)) continue;
      var size = parseFloat(getComputedStyle(p).fontSize);
      if (size < small) small = size;
      var range = d.createRange(); range.selectNodeContents(t);
      var r = range.getBoundingClientRect();
      box(r, said);
      low = Math.max(low, r.bottom);
      if (p.scrollWidth > p.clientWidth + 1) out.push('too wide: ' + said);
    }
    var ship = {left: 1e9, right: -1e9, top: 1e9, bottom: -1e9};   // what of it is above the water
    d.querySelectorAll('.ship .dry').forEach(function (e) {
      var r = e.getBoundingClientRect();
      ship = {left: Math.min(ship.left, r.left), right: Math.max(ship.right, r.right),
              top: Math.min(ship.top, r.top), bottom: Math.max(ship.bottom, r.bottom)};
    });
    box({left: ship.left, right: ship.right, top: ship.top, bottom: ship.bottom, width: ship.right - ship.left,
         height: ship.bottom - ship.top}, 'the ship');
    return {smallest: small === 1e9 ? null : Math.round(small * 10) / 10, outside: out, lowest: Math.round(low),
            ship: {left: Math.round(ship.left), right: Math.round(ship.right), top: Math.round(ship.top),
                   bottom: Math.round(ship.bottom)},
            scale: +getComputedStyle(body).getPropertyValue('--s'), steps: last, step: cur};
  };
})();
"""

# the ship's own box on the page: its drawing's x from -10 to 580 and y from -470 to 40, the middle of its waterline
# (250, 0) at the frame's SHIP_X, SHIP_Y
BOX = (-10, -470, 600, 520)


def html(spec: dict) -> str:
    """The closing panel as a whole page. Open it at 1920x1080; window.reveal(n) builds it."""
    spec = spec or {}
    title = str(spec.get("title") or "Schooner")
    beats = _beats(spec)
    cta = _cta(spec)
    ride, period = _ride_keyframes()

    actors = "\n".join(f".{who}{{--t:{a['tint']}}}" for who, a in ACTORS.items())
    washes = {sail: ACTORS[who]["fill"] for sail, (who, _) in zip(SAILS, beats)}
    css = (CSS.replace("{actors}", actors).replace("{ride}", ride).replace("{ride_s}", f"{period:g}")
           .replace("{sail_s}", f"{SAIL_IN_S:g}").replace("{sail_in}", str(SAIL_IN))
           .replace("{ship_left}", str(SHIP_X - 250 + BOX[0])).replace("{ship_top}", str(SHIP_Y + BOX[1]))
           .replace("{ship_w}", str(BOX[2])).replace("{ship_h}", str(BOX[3]))
           .replace("{head}", washes.get("head", "transparent")).replace("{fore}", washes.get("fore", "transparent"))
           .replace("{main}", washes.get("main", "transparent")))
    floor = 700   # the words end above the sea's farthest crest
    js = JS.replace("{floor}", str(floor)).replace("{margin}", str(MARGIN))

    ship = _ship()
    for k, sail in enumerate(SAILS):   # each sail's wash comes with its beat's step (none for a beat not given)
        ship = ship.replace(f'class="wash {sail}"', f'class="wash {sail}" data-step="{k + 2}"' if k < len(beats)
                            else f'class="wash {sail}"')
    vb = f"{BOX[0] - 250} {BOX[1]} {BOX[2]} {BOX[3]}"
    ship_svg = (f'<div class="ship"><svg width="{BOX[2]}" height="{BOX[3]}" viewBox="{vb}" aria-hidden="true">'
                f'<g class="ride"><g class="above" transform="translate(-250 0)">{ship}</g></g></svg></div>')

    sea = {key: _layer(key, mean, length, secs, waves, c) for key, mean, length, secs, waves, c in SEA}
    beat_html = "".join(f'<span class="{who}" data-step="{k + 2}">{words(text)}</span>'
                        for k, (who, text) in enumerate(beats))
    last = 2 + len(beats)
    cta_step = f' data-step="{last}"' if cta else ""
    content = (f'<div class="content"><div class="bar" data-step="1"></div>'
               f'<h1 class="{"long" if len(title) > 12 else ""}" data-step="1">{words(title)}</h1>'
               f'<p class="beats">{beat_html}</p>'
               f'<p class="cta"{cta_step}>{words(cta) or "&nbsp;"}</p>'
               f'</div>')
    body = sea["far"] + ship_svg + sea["mid"] + sea["near"] + content
    return ('<!doctype html><html lang="en"><head><meta charset="utf-8"><title>' + escape(title)
            + "</title><style>" + css + "</style></head><body>" + body + "<script>" + js + "</script></body></html>")


def loops() -> dict[str, float]:
    """Each motion's period in seconds."""
    out = {f"swell, {key}": secs for key, _, _, secs, _, _ in SEA}
    out["ride (heave and pitch)"] = _ride_keyframes()[1]
    out["pennant (there and back)"] = 3.4
    return out


if __name__ == "__main__":
    for spec, n, want in [
            ({}, 4, {1: 1, 2: 2, 3: 3, 4: 4}),                         # "Schooner. Agents prepare. People decide..."
            ({}, 6, {1: 1, 2: 2, 3: 3, 4: 4}),
            ({}, 3, {1: 1, 2: 2, 3: 4}),
            ({}, 2, {1: 2, 2: 4}),
            ({}, 1, {1: 4}),
            ({"cta": "x"}, 5, {1: 1, 2: 2, 3: 3, 4: 4, 5: 5}),
            ({"cta": "x"}, 4, {1: 1, 2: 2, 3: 3, 4: 5}),
            ({"beats": ["a", "b"]}, 4, {1: 1, 2: 2, 3: 3})]:
        got = plan(spec, n)
        print(f"{'ok ' if got == want else 'BAD'} plan({spec}, {n}) = {got}")
    for what, secs in loops().items():
        print(f"{what}: {secs:g} s")
