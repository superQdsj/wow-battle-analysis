"""Render a compact SVG chart from the frozen holdout summary."""
from html import escape
import json

from run import OUTPUT

LABELS = {
    "brief": "Brief single target", "single-var": "Variable single target",
    "hp103": "103M HP boss", "duo-short": "Short two-target", "duo-long": "Long two-target",
    "sustained": "Sustained four-target", "wide": "Seven-target",
    "waves-sudden": "Randomized short waves", "waves-long": "Long overlapping waves",
    "waves-long-bugs-off": "Long waves, bugs=0", "route": "Finite-health route",
}


def main():
    result = json.loads((OUTPUT / "holdout.json").read_text())
    cells = result["comparisons"]
    colors = {"dps": "#206b8d", "priority": "#9d500e", "duration": "#187d61"}
    rows = []
    for key, against in cells.items():
        data = against["unified/community"]
        rows.append((LABELS[key], [(metric, data[metric]) for metric in colors if metric in data]))
    bound = 2 + int(max(abs(end) for _, values in rows for _, test in values for end in test["ci_pct"]))
    width, height = 900, 623
    left, right = 225, 835
    zero = (left + right) / 2

    def x(value):
        return zero + value * (right - left) / (2 * bound)

    def line(x1, y1, x2, y2, color, thickness=1):
        return (f'<line x1="{x1:.2f}" y1="{y1:.2f}" x2="{x2:.2f}" y2="{y2:.2f}" '
                f'stroke="{color}" stroke-width="{thickness}"/>')

    def text(xpos, ypos, words, size=13, color="#263340"):
        return f'<text x="{xpos:.2f}" y="{ypos}" font-size="{size}" fill="{color}">{escape(words)}</text>'

    svg = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
           f'viewBox="0 0 {width} {height}" role="img" aria-labelledby="title">',
           '<title id="title">Unified APL against native SimC defaults in the independent holdout</title>',
           '<rect width="100%" height="100%" fill="#fff"/>',
           '<g font-family="system-ui,sans-serif">',
           text(25, 34, "Frozen unified APL versus SimC community", 24),
           text(25, 59, "Relative improvement (%) · larger is better · family-wise 95% Monte Carlo intervals"),
           text(25, 82, "Total DPS", color=colors["dps"]),
           text(140, 82, "Priority DPS", color=colors["priority"]),
           text(270, 82, "Time saved", color=colors["duration"])]
    step = 2 if bound < 15 else 5
    for tick in range(-bound // step * step, bound + 1, step):
        if abs(tick) > bound:
            continue
        svg.append(line(x(tick), 108, x(tick), 571, "#8f9aa3" if tick == 0 else "#e5e9ec"))
        svg.append(text(x(tick) - 11, 597, f"{tick:+d}" if tick else "0", 12))
    for i, (label, metrics) in enumerate(rows):
        y = 127 + 42 * i
        svg.append(text(25, y + 5, label))
        for j, (metric, test) in enumerate(metrics):
            ypos = y + (j - (len(metrics) - 1) / 2) * 9
            sign = -1 if metric == "duration" else 1
            lo, hi = sorted(sign * edge for edge in test["ci_pct"])
            center = sign * test["pct"]
            color = colors[metric]
            svg.append(line(x(lo), ypos, x(hi), ypos, color, 2))
            svg.append(f'<circle cx="{x(center):.2f}" cy="{ypos:.2f}" r="3.5" fill="{color}"/>')
    svg += ["</g>", "</svg>"]
    (OUTPUT / "holdout-effects.svg").write_text("\n".join(svg) + "\n")


if __name__ == "__main__":
    main()
