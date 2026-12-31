# Technical illustrations

Use an illustration when spatial structure, a process, or a change becomes clearer through a drawing. Use plain text for simple facts and the existing chart components for data plots.

Create a fresh, self-contained HTML fragment with SVG artwork and small local interactions. Use `run_command` to write it under /workspace. The starter is a construction example, not a fixed design. Change the objects and their contents to explain this task.

## Style

- Draw recognizable documents, services, storage, queues, screens, or physical objects. Use their internal structure to explain their purpose. Avoid generic empty boxes.
- Use one consistent shallow oblique projection. A useful matrix is `matrix(.9 .162 -.315 .585 tx ty)`. Project artwork and internal marks together. Keep labels horizontal, outside the artwork.
- Use opaque `var(--background)` faces, `var(--side)` side faces, thin `var(--edge)` structural lines, and lighter `var(--rule)` internal lines. Keep strokes about 0.8–1.2 screen pixels. Avoid heavy shadows, gradients, tilted text, and decorative frames.
- Use `--foreground` for labels and `--muted-foreground` for secondary cues. Reserve `--viz-series-1` and `--viz-series-2` for meaningful highlights. Never hardcode light or dark colors. Do not encode meaning through color alone.
- Leave at least 16px between artwork and external text. Reserve connector lanes before laying out objects. Connect facing edges with 10–12px clearance. Never route a connector through a label.
- Calculate all projected corners, including side faces and stack offsets, before choosing a viewBox. Negative projected coordinates also need room. Keep the artwork inside that viewBox.
- Put 2–3 landmarks in a horizontal route at desktop width. On a phone, reflow the same objects into compact rows with labels beside them and links in the geometry column. Scale geometry only; keep text at least 12 screen pixels. Use normal 14px text for primary labels.
- Default to one dominant illustration and one selected detail. Native buttons can highlight a route or reveal a stage. Keep all user actions inside the illustration local; never call services or perform tasks from generated code.

{% include "illustrations/review.md" %}
