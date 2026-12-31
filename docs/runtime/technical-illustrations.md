# Custom visuals and technical illustrations

For an analysis, annotated plan, comparison, illustrated brief or interactive scenario that needs a custom layout, use `illustrate(design="visual")`.
It returns [reference compositions](../../src/theos/prompts/illustrations/visual.md) and a [working comparison](../../src/theos/services/illustrations/visual.html).
Replace the fictional data with verified evidence. Use the same preparation and publication steps below for either guide.
Keep the primary finding legible in a still preview. Local controls can change the view. Real actions remain in trusted chat controls.

Theos can create a custom technical illustration when a process, relationship, or change benefits from a drawing.
The default style uses shallow oblique objects, thin opaque faces, restrained colors, horizontal external labels, and compact phone layouts.
The conversation model writes a self-contained HTML/SVG fragment. JavaScript controls update the drawing locally.

## Generation and review

The application registers `illustrate` when task sandbox tools are enabled.
A call without arguments returns the [design guide](../../src/theos/prompts/illustrations/guide.md) and a working starter fragment.
The model writes its fragment under `/workspace` with `run_command`.
It calls `illustrate(path=..., title=..., description=...)` to prepare a review.

The service builds the delivery document and transfers its checker to a temporary sandbox directory.
The checker uses the existing Python Playwright and Chromium installation. It renders 736px and 320px in light and dark themes, with reduced motion and phone touch controls.
It checks document overflow, annotated bounds, SVG clipping, label size and collisions, connector crossings, control overlap, touch targets, marked button states, and JavaScript errors.
Failed checks return issues and screenshot inputs. They do not produce a publishable review.

Successful checks return a review ID and queue four screenshot inputs for the next model request.
The model inspects alignment, perspective, silhouette, opacity, text readability, and connector anchors.
It fixes the source and prepares another review if needed.
The next `illustrate(review_id=...)` call can publish only after all four image inputs appear in that conversation's model history.
The review binds the document bytes by SHA-256. Later source edits do not change it.

Automated geometry checks depend on the fragment's annotations. They cannot establish complete visual quality or factual accuracy.
The initial view supplies the four review images. The checker also clicks up to eight marked presentation-state buttons and checks their geometry.
It does not exhaustively explore arbitrary input combinations or capture every possible animation frame.

## Delivery and isolation

Browser chat embeds the published version through `/api/illustrations/{id}/frame`.
The frame has its own content policy, an opaque sandbox origin, inline local controls, and no service connections or external resources.
The main page retains its existing script policy and limits embedded pages to its own origin.
Frame resizing accepts only messages from the matching frame with its current channel identifier.
The title and expandable text description remain outside generated code.

Telegram sends the desktop light PNG as a document with the title and text description in a bounded caption.
When `web_url` is configured, its button opens `/?illustration={id}` in the private browser workspace.
The owner must sign in. Telegram does not run interactive controls.
Terminal clients retain the ordinary file event. They do not execute the illustration.

The private file catalog stores the document and review images.
Existing attachment checkpoints retain their exact versions and review metadata for recovery.
Publication can use these saved bytes without reconnecting to a sandbox.
The service needs no separate model, external design account, new database table, or additional sandbox dependency.

## Source

- [Document and layout runtime](../../src/theos/services/illustrations/)
- [Application tool](../../src/theos/services/illustrations/tools.py)
- [Browser component](../../web/src/components/TechnicalIllustration.jsx)
