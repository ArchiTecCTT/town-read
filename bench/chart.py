"""Draw the reach benchmark as one picture: docs/reach.svg, from the results the benchmark scripts left in data/experiments/.

  python -m bench.chart

Each dot is one city under one method: how many of the true complaints it found, against how many of its flags were right.
"""
import json

from townread import DATA, ROOT

SERIES = [("Savant, one read", "Savant, one read", "#338ced"), ("Snap reads every review", "Snap, every review once", "#e76624"),
          ("Snap reads every review, then each one it flags again, strictly", "Snap, every review twice", "#00a888")]
SURFACE, INK, SOFT, GRID, AXIS = "#191919", "#efefef", "#9c9c9c", "#303030", "#474747"
W, H, LEFT, RIGHT, TOP, BOTTOM, X0, Y0 = 880, 540, 64, 848, 150, 452, 20, 40
x = lambda p: LEFT + (p - X0) / (100 - X0) * (RIGHT - LEFT)
y = lambda p: BOTTOM - (p - Y0) / (100 - Y0) * (BOTTOM - TOP)


def results() -> dict[str, dict[str, tuple[float, float]]]:
    """market -> method -> (share of complaints found, share of flags right), in percent."""
    out = {"Metro Manila": {r["method"]: (100 * r["recall"], 100 * r["precision"]) for r in json.loads((DATA / "experiments" / "reach_results.json").read_text())}}
    for name, slug in (("Bangkok", "bangkok"), ("Jakarta", "jakarta")):
        d = json.loads((DATA / "experiments" / slug / "results.json").read_text())
        out[name] = {m: (100 * r["right"] / d["key"], 100 * r["right"] / r["flagged"]) for m, r in d["methods"].items()}
    return out


def svg(points: dict) -> str:
    text = lambda px, py, s, fill=SOFT, size=13, anchor="start", weight=400: (
        f'<text x="{px:.1f}" y="{py:.1f}" fill="{fill}" font-size="{size}" font-weight="{weight}" text-anchor="{anchor}">{s}</text>')
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" font-family="system-ui, -apple-system, \'Segoe UI\', sans-serif" role="img" '
           f'aria-label="Share of complaints found against share of flags that are right, for three methods in three cities">',
           f'<rect width="{W}" height="{H}" rx="10" fill="{SURFACE}"/>',
           text(LEFT - 40, 40, "One long read misses reviews. The small model reading every review does not.", INK, 17, weight=600),
           text(LEFT - 40, 64, "Finding every review that says the customer could not reach the clinic, in three cities. Each dot is one city.")]
    lx = LEFT - 40
    for _, label, colour in SERIES:  # the legend, one row
        out += [f'<circle cx="{lx + 6}" cy="92" r="5" fill="{colour}"/>', text(lx + 18, 96.5, label)]
        lx += 46 + 7.1 * len(label)
    out.append(text(LEFT - 40, TOP - 18, "Share of its flags that are right", size=12))
    for p in range(Y0, 101, 20):
        out += [f'<line x1="{LEFT}" x2="{RIGHT}" y1="{y(p):.1f}" y2="{y(p):.1f}" stroke="{AXIS if p == Y0 else GRID}" stroke-width="1"/>', text(LEFT - 10, y(p) + 4, f"{p}%", size=12, anchor="end")]
    for p in range(X0, 101, 20):
        out += [f'<line x1="{x(p):.1f}" x2="{x(p):.1f}" y1="{TOP}" y2="{BOTTOM}" stroke="{GRID}" stroke-width="1"/>', text(x(p), BOTTOM + 20, f"{p}%", size=12, anchor="middle")]
    out.append(text((LEFT + RIGHT) / 2, BOTTOM + 44, "Share of the true complaints it found", size=12, anchor="middle"))
    for method, label, colour in SERIES:
        dots = [points[m][method] for m in points]
        out += [f'<circle cx="{x(fx):.1f}" cy="{y(fy):.1f}" r="7" fill="{colour}" stroke="{SURFACE}" stroke-width="2"/>' for fx, fy in dots]
        left, top, low = min(fx for fx, _ in dots), max(fy for _, fy in dots), min(fy for _, fy in dots)
        if left < 60:   # a spread-out cluster: name it above its leftmost dot
            out.append(text(x(left) - 8, y(top) - 22, label, INK, 13, weight=600))
        else:           # a tight cluster near the right edge: name it to its left
            out.append(text(x(left) - 16, y((top + low) / 2) + 4.5, label, INK, 13, "end", 600))
    keys = json.loads((DATA / "experiments" / "bangkok" / "results.json").read_text())["key"], json.loads((DATA / "experiments" / "jakarta" / "results.json").read_text())["key"]
    out.append(text(LEFT - 40, H - 20, f"Answer keys from two other models: 147 complaints in Metro Manila, {keys[0]} in Bangkok, {keys[1]} in Jakarta.", size=12))
    return "\n".join(out) + "\n</svg>\n"


if __name__ == "__main__":
    (ROOT / "docs").mkdir(exist_ok=True)
    (ROOT / "docs" / "reach.svg").write_text(svg(results()))
    for market, methods in results().items():
        print(market, {label: tuple(round(v) for v in methods[m]) for m, label, _ in SERIES})
