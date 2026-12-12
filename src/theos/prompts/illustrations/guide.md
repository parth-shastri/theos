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

## Frame contract

The host supplies theme tokens, native button styling, reduced motion handling, and resizing. Do not include html, head, body, meta, iframe, link, external scripts, resources, API requests, or navigation. No package installation is needed. Use inline CSS and JavaScript only. Scope your CSS to your fragment root. The frame has 16px padding. It may be narrower than 320px inside a phone conversation.

The optional base classes `illustration-flow`, `illustration-stage`, `illustration-link`, `illustration-controls`, `illustration-cue`, and `illustration-detail` provide a three-landmark route with mobile reflow. A flow alternates stage/link/stage/link/stage. Keep each stage's artwork SVG separate from its label block. Other compositions may use custom responsive CSS.

Mark each complete artwork with `data-figure`, each external label block with `data-label`, and each connector's actual SVG path or line with `data-connector`. Do not nest these annotations. Mark each presentation-state button with `data-check-state`; the checker clicks up to eight of them and checks their layouts. Controls must remain available without hover. Use visible names, aria-pressed for toggles, a meaningful SVG title/description, and aria-live="polite" for the selected detail. Keep labels and control targets readable and separated on phones.

## Review and publication

1. Call `illustrate(path=..., title=..., description=...)`. The description must explain the diagram in text, including the important relationships and any example assumptions.
2. The tool renders at 736px and 320px in light and dark themes. It checks horizontal overflow, bounds, label size, label collisions, connector crossings, marked button states, and JavaScript failures. A failed check returns issues and screenshot image inputs; fix the source and prepare again.
3. Inspect all four screenshot image inputs. Check silhouette, consistent perspective, opaque overlaps, readable text, label alignment, connector anchors and clearance, and balanced spacing. Automated bounds checks cannot judge all of these. If anything looks wrong, fix it and prepare again.
4. After the screenshots look correct, call `illustrate(review_id=...)` to publish that exact version. Publication requires all four images to have reached the model. Never publish in the same tool batch as preparation. Never use attach_file to bypass this workflow.

Browser chat shows the interactive drawing with a text description. Telegram receives a full-resolution PNG preview and a private browser link when the deployment has a web URL. Do not promise that Telegram itself supports interaction. Do not claim live visual quality without inspecting the screenshots. If rendering is unavailable, explain the limitation and give the text explanation.
