"use client";

import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { useBrowserStream } from "../hooks/useBrowserStream";
import { useWorkspace } from "../state/WorkspaceContext";
import { Icon } from "./Primitives";

const keys = new Set([
  "Enter",
  "Tab",
  "Backspace",
  "Delete",
  "Escape",
  "ArrowUp",
  "ArrowDown",
  "ArrowLeft",
  "ArrowRight",
  "Home",
  "End",
]);

export default function ConversationBrowser({ sessionId }) {
  const connection = useWorkspace();
  return <BrowserViewer sessionId={sessionId} connection={connection} />;
}

export function BrowserViewer({
  sessionId,
  connection,
  basePath = "/api",
  miniApp = false,
  active = true,
  onExpand,
  onResumed,
  onStatus,
}) {
  const {
    chat,
    json,
    api,
    browserPanel,
    setBrowserPanel,
    continueBrowser,
    perform,
    browserTarget,
    setBrowserTarget,
  } = connection;
  const isActive = useRef(active);
  isActive.current = active;
  const viewer = useRef(null);
  const sizeButton = useRef(null);
  const [maximized, setMaximized] = useState(false);
  const [state, setState] = useState(null);
  const [address, setAddress] = useState("");
  const [url, setUrl] = useState("");
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [retry, setRetry] = useState(0);
  const [channel, setChannel] = useState("browser");
  const [finished, setFinished] = useState(false);
  const [inputPending, setInputPending] = useState(false);
  const current = useRef({});
  const pending = useRef(false);
  const lifetime = useRef(null);
  const seen = useRef({ started: false, revision: -1 });
  const inputs = useRef([]);
  const inputTimer = useRef(null);
  const draining = useRef(false);
  const open = browserPanel === sessionId;
  current.current = { open, state };
  const path =
    basePath + "/sessions/" + encodeURIComponent(sessionId) + "/browser";
  const { screen, stream, metadata, hasFrame } = useBrowserStream({
    api,
    json,
    path,
    enabled: active && open && state?.started && !state?.blocked,
    revision: state?.revision,
    retry,
    accept,
    setError,
    setAddress,
  });

  useLayoutEffect(() => {
    const element = viewer.current;
    if (element.open) element.close();
    if (!open) {
      setMaximized(false);
      return;
    }
    if (maximized) element.showModal();
    // Inline visibility must not run the dialog's focus-and-scroll steps.
    else element.setAttribute("open", "");
    return () => {
      if (element.open) element.close();
    };
  }, [open, maximized]);

  function accept(next) {
    if (next.revision < (current.current.state?.revision ?? -1)) return;
    current.current.state = next;
    setState(next);
    onStatus?.(next);
    if (next.channel) setChannel(next.channel);
    if (
      (next.started && !seen.current.started) ||
      (next.human && next.revision !== seen.current.revision)
    )
      setBrowserPanel(sessionId);
    seen.current = { started: next.started, revision: next.revision };
  }

  useEffect(() => {
    const controller = new AbortController();
    lifetime.current = controller;
    let timer;
    async function poll() {
      let delay = 2500;
      try {
        if (!document.hidden && isActive.current && !pending.current) {
          const next = await json(path, {
            method: "GET",
            signal: controller.signal,
          });
          if (!controller.signal.aborted) accept(next);
        }
      } catch (failure) {
        if (failure.name !== "AbortError" && !controller.signal.aborted)
          setError(failure.message);
        delay = 5000;
      } finally {
        if (!controller.signal.aborted) timer = setTimeout(poll, delay);
      }
    }
    poll();
    return () => {
      controller.abort();
      clearTimeout(timer);
      clearTimeout(inputTimer.current);
      inputs.current = [];
      setInputPending(false);
    };
  }, [path, json, retry]);

  useEffect(() => {
    if (active) return;
    setText("");
    clearTimeout(inputTimer.current);
    inputs.current = [];
    setInputPending(false);
  }, [active]);

  async function act(action, body = {}) {
    if (pending.current) return;
    const controller = lifetime.current;
    pending.current = true;
    setBusy(true);
    setError("");
    try {
      const next = await json(path + "/" + action, {
        method: "POST",
        body: { revision: current.current.state.revision, ...body },
        signal: controller.signal,
      });
      if (controller.signal.aborted) return;
      accept(next);
      if (action === "resume") {
        setText("");
        // Bind continuation to this conversation, including during navigation.
        if (channel === "browser") perform(() => continueBrowser(sessionId));
        else {
          setFinished(true);
          onResumed?.(next);
        }
      }
    } catch (failure) {
      inputs.current = [];
      if (failure.name !== "AbortError" && !controller.signal.aborted)
        setError(failure.message);
    } finally {
      pending.current = false;
      if (!controller.signal.aborted) setBusy(false);
    }
  }

  const human = state?.human && !state?.blocked;
  const interactive = human && !busy && hasFrame;
  async function flushInputs() {
    inputTimer.current = null;
    if (draining.current || lifetime.current.signal.aborted) return;
    if (pending.current) {
      inputTimer.current = setTimeout(flushInputs, 100);
      return;
    }
    draining.current = true;
    try {
      while (
        inputs.current.length &&
        current.current.state?.human &&
        !lifetime.current.signal.aborted
      ) {
        if (inputs.current[0].action)
          await act("action", inputs.current.shift());
        else {
          const events = [];
          while (
            inputs.current.length &&
            !inputs.current[0].action &&
            events.length < 32
          )
            events.push(inputs.current.shift());
          try {
            await json(path + "/input", {
              method: "POST",
              signal: lifetime.current.signal,
              body: {
                stream: stream.current,
                revision: current.current.state.revision,
                events,
              },
            });
          } catch (failure) {
            inputs.current = [];
            if (!lifetime.current.signal.aborted) setError(failure.message);
            break;
          }
        }
      }
    } finally {
      draining.current = false;
      inputs.current = [];
      setInputPending(false);
    }
  }
  function input(value) {
    if (!current.current.state?.human || lifetime.current.signal.aborted)
      return;
    if (!stream.current || !hasFrame) return;
    if (value.action === "type") {
      value = { type: "input_keyboard", eventType: "char", text: value.text };
    } else if (value.action === "press") {
      const key = value.key.split("+").at(-1);
      const modifiers =
        (value.key.includes("Control+") ? 2 : 0) |
        (value.key.includes("Shift+") ? 8 : 0);
      input({
        type: "input_keyboard",
        eventType: "keyDown",
        key,
        code: key,
        modifiers,
      });
      input({
        type: "input_keyboard",
        eventType: "keyUp",
        key,
        code: key,
        modifiers,
      });
      return;
    } else if (value.action === "scroll") {
      value = {
        type: "input_mouse",
        eventType: "mouseWheel",
        x: 0,
        y: 0,
        deltaX: 0,
        deltaY: value.direction === "up" ? -500 : 500,
      };
    }
    setInputPending(true);
    const previous = inputs.current.at(-1);
    if (
      value.eventType === "char" &&
      previous?.eventType === "char" &&
      previous.text.length + value.text.length <= 4000
    )
      previous.text += value.text;
    else if (
      value.eventType === "mouseMoved" &&
      previous?.eventType === "mouseMoved"
    )
      inputs.current[inputs.current.length - 1] = value;
    else {
      if (inputs.current.length >= 256) {
        setError("Browser input is busy. Wait for the page before continuing.");
        return;
      }
      inputs.current.push(value);
    }
    if (draining.current) return;
    if (!inputTimer.current) inputTimer.current = setTimeout(flushInputs, 80);
  }
  function point(event) {
    const rect = event.currentTarget.getBoundingClientRect();
    return {
      x: Math.max(
        0,
        Math.min(
          metadata.current.deviceWidth,
          ((event.clientX - rect.left) * metadata.current.deviceWidth) /
            rect.width,
        ),
      ),
      y: Math.max(
        0,
        Math.min(
          metadata.current.deviceHeight,
          ((event.clientY - rect.top) * metadata.current.deviceHeight) /
            rect.height,
        ),
      ),
    };
  }
  function pointer(event, eventType) {
    if (!interactive || !metadata.current) return;
    event.preventDefault();
    const position = point(event);
    if (eventType === "mousePressed") {
      event.currentTarget.focus();
      event.currentTarget.setPointerCapture(event.pointerId);
    }
    if (event.pointerType === "touch") {
      input({
        type: "input_touch",
        eventType: {
          mousePressed: "touchStart",
          mouseMoved: "touchMove",
          mouseReleased: "touchEnd",
        }[eventType],
        touchPoints:
          eventType === "mouseReleased" ? [] : [{ ...position, id: 0 }],
      });
    } else
      input({
        type: "input_mouse",
        eventType,
        ...position,
        button:
          event.button === 2 ? "right" : event.button === 1 ? "middle" : "left",
        clickCount: event.detail || 1,
      });
  }
  const wheelInput = useRef(null);
  wheelInput.current = (event) => {
    if (!interactive || !metadata.current) return;
    event.preventDefault();
    const rect = screen.current.getBoundingClientRect();
    input({
      type: "input_mouse",
      eventType: "mouseWheel",
      x: Math.max(
        0,
        ((event.clientX - rect.left) * metadata.current.deviceWidth) /
          rect.width,
      ),
      y: Math.max(
        0,
        ((event.clientY - rect.top) * metadata.current.deviceHeight) /
          rect.height,
      ),
      deltaX: Math.max(-10000, Math.min(10000, event.deltaX)),
      deltaY: Math.max(-10000, Math.min(10000, event.deltaY)),
    });
  };
  useEffect(() => {
    const element = screen.current;
    if (!element) return;
    const wheel = (event) => wheelInput.current(event);
    element.addEventListener("wheel", wheel, { passive: false });
    return () => element.removeEventListener("wheel", wheel);
  }, [state?.started, state?.blocked, screen]);
  return (
    <dialog
      ref={viewer}
      closedby={maximized ? "closerequest" : "none"}
      role={maximized ? "dialog" : "region"}
      aria-modal={maximized || undefined}
      data-maximized={maximized ? "true" : undefined}
      onKeyDownCapture={(event) => {
        if (event.key !== "Escape" || !maximized || event.isComposing) return;
        event.preventDefault();
        event.stopPropagation();
        setMaximized(false);
        sizeButton.current?.focus();
      }}
      onCancel={(event) => {
        event.preventDefault();
        setMaximized(false);
        sizeButton.current?.focus();
      }}
      id="conversation-browser"
      className="conversation-browser"
      data-human={human ? "true" : undefined}
      hidden={!open}
      aria-labelledby="browser-panel-title"
    >
      <div className="browser-panel-heading">
        <div>
          <h2 id="browser-panel-title">
            <Icon name="globe" /> Browser
          </h2>
          <p role="status">
            {busy
              ? "Updating browser…"
              : state?.human
                ? "You’re in control"
                : state?.blocked
                  ? "You’re controlling another conversation"
                  : state?.started
                    ? channel === "telegram-private"
                      ? "From your Telegram chat"
                      : "Theos’s browser"
                    : "Ready when your task needs it"}
          </p>
        </div>
        <div className="browser-heading-actions">
          <button
            ref={sizeButton}
            className="soft-button browser-size-toggle"
            aria-label={maximized ? "Minimize browser" : "Maximize browser"}
            aria-expanded={maximized}
            onClick={() => {
              if (!maximized) onExpand?.();
              setMaximized((value) => !value);
            }}
          >
            {maximized ? "Minimize" : "Maximize"}
          </button>
          <button
            className="icon-button"
            aria-label="Hide browser"
            title="Hide browser"
            onClick={() => {
              setText("");
              setBrowserPanel(null);
              if (browserTarget) setBrowserTarget(null);
            }}
          >
            <Icon name="close" />
          </button>
        </div>
      </div>
      {state?.reason && (
        <p className="browser-handoff-reason">{state.reason}</p>
      )}
      <div className="browser-panel-toolbar">
        {human && (
          <button
            className="icon-button"
            aria-label="Go back in browser"
            title="Back"
            disabled={!interactive}
            onClick={() => input({ action: "back" })}
          >
            <Icon name="back" />
          </button>
        )}
        <span className="browser-address" title={address}>
          {address || "Your private browser"}
        </span>
        <button
          className="icon-button"
          aria-label="Refresh browser preview"
          title="Refresh preview"
          disabled={busy}
          onClick={() => {
            setError("");
            setRetry((value) => value + 1);
          }}
        >
          <Icon name="refresh" />
        </button>
      </div>
      <div className="browser-panel-scroll">
        <div className="browser-viewport">
          {state?.started && !state?.blocked ? (
            <img
              ref={screen}
              className="browser-screen"
              style={{
                visibility: hasFrame ? "visible" : "hidden",
                touchAction: human ? "none" : "auto",
              }}
              draggable={false}
              alt="Current browser page"
              tabIndex={human ? 0 : -1}
              aria-label={
                human
                  ? "Browser page. Click to focus a field, then type, paste, or use the private input."
                  : "Browser preview"
              }
              onPointerDown={(event) => pointer(event, "mousePressed")}
              onPointerUp={(event) => pointer(event, "mouseReleased")}
              onPointerMove={(event) => pointer(event, "mouseMoved")}
              onPointerCancel={(event) => pointer(event, "mouseReleased")}
              onContextMenu={(event) => {
                if (human) event.preventDefault();
              }}
              onKeyDown={(event) => {
                if (!interactive || event.isComposing) return;
                if (event.key === "Escape" && maximized) return;
                const modifier = event.ctrlKey || event.metaKey;
                if (modifier && event.key.toLowerCase() === "v") return;
                if (modifier && event.key.toLowerCase() === "a") {
                  event.preventDefault();
                  input({ action: "press", key: "Control+a" });
                } else if (keys.has(event.key)) {
                  // Leave Tab available for navigating the app. Next field moves inside the page.
                  if (event.key === "Tab") return;
                  event.preventDefault();
                  input({ action: "press", key: event.key });
                } else if (
                  !modifier &&
                  !event.altKey &&
                  event.key.length === 1
                ) {
                  event.preventDefault();
                  input({ action: "type", text: event.key });
                }
              }}
              onPaste={(event) => {
                if (!interactive) return;
                event.preventDefault();
                input({
                  action: "type",
                  text: event.clipboardData.getData("text/plain"),
                });
              }}
            />
          ) : (
            <div className="browser-empty">
              <Icon name="globe" />
              <p>
                {state?.blocked
                  ? "Return control in the other conversation to view this page."
                  : state?.started
                    ? "Connecting to your page…"
                    : "Keep chatting. The browser opens here when Theos starts browsing."}
              </p>
            </div>
          )}
        </div>
        <div className="browser-panel-footer">
          {state?.human ? (
            <details className="browser-input-tools">
              <summary>Private input and navigation</summary>
              <div>
                <details className="browser-navigation-menu">
                  <summary>Go to a website</summary>
                  <form
                    className="browser-navigation"
                    onSubmit={(event) => {
                      event.preventDefault();
                      input({ action: "open", url });
                    }}
                  >
                    <input
                      type="url"
                      aria-label="Website address"
                      placeholder="Go to a website"
                      value={url}
                      onChange={(event) => setUrl(event.target.value)}
                      disabled={!interactive}
                      required
                    />
                    <button className="soft-button" disabled={!interactive}>
                      Go
                    </button>
                  </form>
                </details>
                <form
                  className="browser-private-entry"
                  onSubmit={(event) => {
                    event.preventDefault();
                    const value = text;
                    setText("");
                    input({ action: "type", text: value });
                  }}
                >
                  <label htmlFor="browser-private-input">Private input</label>
                  <div>
                    <input
                      id="browser-private-input"
                      type="password"
                      autoComplete="off"
                      maxLength={4000}
                      value={text}
                      onChange={(event) => setText(event.target.value)}
                      disabled={!interactive}
                      placeholder="Password, code, or other text"
                    />
                    <button
                      className="soft-button"
                      disabled={!interactive || !text}
                    >
                      Type into page
                    </button>
                  </div>
                </form>
                <div className="browser-control-row">
                  <button
                    className="soft-button"
                    disabled={!interactive}
                    onClick={() => input({ action: "press", key: "Tab" })}
                  >
                    Next field
                  </button>
                  <button
                    className="soft-button"
                    disabled={!interactive}
                    onClick={() => input({ action: "press", key: "Enter" })}
                  >
                    Enter
                  </button>
                  <button
                    className="soft-button"
                    disabled={!interactive}
                    onClick={() => input({ action: "scroll", direction: "up" })}
                  >
                    Scroll up
                  </button>
                  <button
                    className="soft-button"
                    disabled={!interactive}
                    onClick={() =>
                      input({ action: "scroll", direction: "down" })
                    }
                  >
                    Scroll down
                  </button>
                </div>
                <p className="browser-privacy">
                  Private input stays out of chat. Hiding this preview keeps you
                  in control.
                </p>
              </div>
            </details>
          ) : (
            <>
              <p className="browser-privacy">
                Watch the page update, or take over to sign in and interact.
              </p>
              {state?.blocked && state.control_session && !miniApp && (
                <button
                  className="soft-button"
                  onClick={() => {
                    setBrowserTarget(state.control_session);
                    setBrowserPanel(state.control_session);
                  }}
                >
                  Return to the browser you control
                </button>
              )}
            </>
          )}
        </div>
      </div>
      <div className="browser-panel-handoff">
        {state?.human ? (
          <button
            className="primary browser-handoff"
            disabled={busy || inputPending || chat.busy || state?.running}
            title={
              chat.busy || state?.running
                ? "Wait for Theos to finish its current turn"
                : undefined
            }
            onClick={() => perform(() => act("resume"))}
          >
            {channel === "telegram-private" && !miniApp
              ? "Done, return to Telegram"
              : "Resume Theos"}
          </button>
        ) : (
          <button
            className="primary browser-handoff"
            disabled={busy || !state || state.blocked}
            onClick={() => act("take-control")}
          >
            {state?.started ? "Take control" : "Open browser"}
          </button>
        )}
        {error && (
          <p role="alert" className="error">
            {error} Check the page before repeating an action.
          </p>
        )}
        {finished && !miniApp && (
          <p role="status">
            Return to your Telegram chat and tell Theos to continue.
          </p>
        )}
      </div>
    </dialog>
  );
}
