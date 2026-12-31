import { createElement as h, useState } from "react";
import { chartColors, chartData, exactNumber } from "./chart-data.js";
import { ExactValues } from "./visuals.js";

// Artwork is decorative and local. A generated answer can select a motif,
// never supply markup or coordinates to the page.
function Vignette({ art }) {
  const accent = "var(--accent)",
    gold = "var(--chart-output)";
  const path = (key, d, fill, other = {}) =>
    h("path", { key, d, fill, ...other });
  const circle = (key, cx, cy, r, fill, opacity = 1) =>
    h("circle", { key, cx, cy, r, fill, opacity });
  const stroke = (key, d, color, other = {}) =>
    path(key, d, "none", {
      stroke: color,
      strokeWidth: 1.8,
      strokeLinecap: "round",
      ...other,
    });
  const nights = art === "night";
  let shapes;
  if (art === "day" || nights) {
    shapes = [
      circle("glow", 94, 42, 38, gold, 0.09),
      circle("sky", 94, 42, 28, gold, 0.16),
      nights
        ? path("moon", "M99 23a19 19 0 1 0 13 29 20 20 0 0 1-13-29", gold)
        : circle("sun", 94, 42, 18, gold),
      nights
        ? stroke(
            "stars",
            "M37 28h8m-4-4v8m19-18h5m-2.5-2.5v5M134 31h6m-3-3v6",
            accent,
          )
        : stroke(
            "birds",
            "M16 39q6-1 9 4 2-6 8-7m9-12q5 0 7 3 2-5 7-5",
            accent,
          ),
      path("ridges", "M1 82l47-34 19 12 12-6 18 11 33-19 29 16v20z", accent, {
        opacity: 0.33,
      }),
      path("hills", "M0 75q32-23 72-7t88-10v24Q83 111 0 75", accent, {
        opacity: 0.65,
      }),
      path(
        "trees",
        "M8 78q65 19 113-1l7-14h-2l6-14 6 14h-2l5 9 3-2 6-12 6 13 4 6Q100 119 8 78",
        accent,
      ),
    ];
  } else if (art === "journey") {
    shapes = [
      path("land", "M6 45Q20 7 94 30T151 73Q124 108 53 91T6 45", accent, {
        opacity: 0.1,
      }),
      stroke("route", "M25 76C-1 19 116 103 74 53S129 6 135 31", accent, {
        strokeDasharray: "4 5",
      }),
      circle("end", 135, 31, 13, gold, 0.2),
      circle("finish", 135, 31, 6, gold),
      circle("start", 25, 76, 5, accent),
    ];
  } else if (art === "research") {
    shapes = [
      ...[0, 1, 2].map((i) =>
        path(i, "M25 32l76-18 34 36-76 22Z", "var(--surface)", {
          transform: "translate(0 " + (24 - i * 12) + ")",
          stroke: accent,
          strokeWidth: 1.6,
        }),
      ),
      stroke("lines", "M45 35l40-10M50 41l56-13M56 47l24-6", accent),
      circle("glass", 102, 56, 20, "var(--surface)", 0.9),
      stroke("lens", "M102 36a20 20 0 1 1-.01 0M116 70l19 18", gold, {
        strokeWidth: 4,
      }),
    ];
  } else return null;
  return h("svg", { viewBox: "0 0 160 108", "aria-hidden": true }, shapes);
}

export function EditorialLead({ text, headline, context, art }) {
  const copy = h(
    "p",
    { className: "openui-answer-summary", key: "copy" },
    text,
  );
  if (!headline?.trim()) return copy;
  return h("header", { className: "openui-lead" }, [
    h("div", { className: "openui-lead-title", key: "title" }, [
      h("div", { key: "heading" }, [
        context && h("p", { key: "scope" }, context),
        h("h3", { key: "headline" }, headline),
      ]),
      h(Vignette, { art, key: "art" }),
    ]),
    copy,
  ]);
}

// Components are additive parts, never percentages of unrelated quantities.
export function Composition({ title, labels, series, unit }) {
  const [part, setPart] = useState(null);
  const rows = chartData(labels, series);
  if (!rows || rows.some((r) => r.values.some((v) => v === null || v < 0)))
    return h(
      "p",
      {},
      "This comparison needs complete, nonnegative amounts in one unit.",
    );
  const totals = labels.map((_, i) =>
    rows.reduce((sum, row) => sum + row.values[i], 0),
  );
  if (totals.some((n) => !Number.isFinite(n)))
    return h("p", {}, "Check the component amounts.");
  const active = rows[part] ? part : null;
  const max = Math.max(...totals) || 1;
  const format = (v) => exactNumber(v) + " " + unit;
  return h("figure", { className: "openui-visual openui-composition" }, [
    h("figcaption", { key: "title" }, title),
    h(
      "div",
      {
        className: "openui-chart-legend",
        role: "group",
        "aria-label": "Compare totals or one part",
        key: "buttons",
      },
      [null, ...rows.keys()].map((i) =>
        h(
          "button",
          {
            type: "button",
            "aria-pressed": active === i,
            onClick: () => setPart(i),
            key: i ?? "total",
          },
          [
            i !== null &&
              h("span", {
                style: { background: chartColors[i] },
                key: "swatch",
              }),
            i === null ? "Total" : rows[i].name,
          ],
        ),
      ),
    ),
    h(
      "div",
      { "aria-live": "polite", key: "values" },
      labels.map((label, i) =>
        h("div", { className: "openui-composition-row", key: i }, [
          h("div", { key: "label" }, [
            label,
            h(
              "strong",
              { key: "value" },
              format(active === null ? totals[i] : rows[active].values[i]),
            ),
          ]),
          h(
            "div",
            {
              className: "openui-composition-track",
              key: "bar",
              "aria-hidden": true,
            },
            rows.map((row, j) =>
              h("span", {
                key: j,
                style: {
                  backgroundColor: chartColors[j],
                  width:
                    (active === null || active === j
                      ? 100 * (row.values[i] / max)
                      : 0) + "%",
                },
              }),
            ),
          ),
        ]),
      ),
    ),
    h(ExactValues, {
      key: "table",
      title,
      columns: ["Option", ...rows.map((r) => r.name), "Total"],
      rows: labels.map((l, i) => [
        l,
        ...rows.map((r) => format(r.values[i])),
        format(totals[i]),
      ]),
    }),
  ]);
}
