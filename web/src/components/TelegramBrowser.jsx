"use client";

import Script from "next/script";
import { useCallback, useEffect, useRef, useState } from "react";
import { BrowserViewer } from "./ConversationBrowser";
import { Icon } from "./Primitives";

const ROOT = "/api/telegram-mini";

export default function TelegramBrowser({ nonce }) {
  const [sdkReady, setSdkReady] = useState(false);
  const [launch, setLaunch] = useState(null);
  const [active, setActive] = useState(true);
  const [error, setError] = useState("");
  const [hidden, setHidden] = useState(false);
  const [continuation, setContinuation] = useState(null);
  const [retry, setRetry] = useState(0);
  const token = useRef(null);
  const telegram = useRef(null);
  const lifetime = useRef(null);
  const target = useRef(undefined);

  const api = useCallback(async (path, options = {}) => {
    const headers = { ...options.headers, "X-Theos-Request": "1" };
    if (token.current) headers.Authorization = "Bearer " + token.current;
    if (options.body !== undefined)
      headers["Content-Type"] = "application/json";
    const response = await fetch(path, {
      ...options,
      body:
        options.body === undefined ? undefined : JSON.stringify(options.body),
      headers,
      credentials: "omit",
      cache: "no-store",
      signal: options.signal
        ? AbortSignal.any([options.signal, lifetime.current.signal])
        : lifetime.current.signal,
    });
    if (!response.ok) {
      const value = await response.json().catch(() => ({}));
      if ([401, 403].includes(response.status)) {
        token.current = null;
        setLaunch(null);
        setError(
          typeof value.detail === "string"
            ? value.detail
            : "Reopen this browser from Telegram.",
        );
      }
      throw new Error(
        typeof value.detail === "string"
          ? value.detail
          : "The browser could not connect. Reopen it from Telegram.",
      );
    }
    return response;
  }, []);
  const json = useCallback(
    async (...args) => (await api(...args)).json(),
    [api],
  );

  useEffect(() => {
    if (!sdkReady) return;
    const tg = window.Telegram?.WebApp;
    telegram.current = tg;
    const controller = new AbortController();
    lifetime.current = controller;
    const ready = () => {
      document.documentElement.dataset.theme =
        tg.colorScheme === "dark" ? "dark" : "light";
      document.documentElement.style.setProperty(
        "--mini-height",
        `${tg.viewportStableHeight || innerHeight}px`,
      );
      for (const side of ["top", "right", "bottom", "left"]) {
        document.documentElement.style.setProperty(
          `--mini-safe-${side}`,
          `${tg.contentSafeAreaInset?.[side] || 0}px`,
        );
      }
    };
    const activated = () => setActive(true);
    const deactivated = () => setActive(false);
    const close = () => tg.close();
    const events = {
      themeChanged: ready,
      viewportChanged: ready,
      contentSafeAreaChanged: ready,
      activated,
      deactivated,
    };
    setError("");
    setLaunch(null);
    if (!tg?.initData) {
      setError(
        "Open this browser using the button in your private Theos Telegram chat.",
      );
      return () => controller.abort();
    }
    ready();
    setActive(tg.isActive !== false);
    tg.ready();
    tg.BackButton?.show();
    tg.BackButton?.onClick(close);
    for (const [event, callback] of Object.entries(events))
      tg.onEvent(event, callback);
    if (target.current === undefined) {
      const params = new URLSearchParams(location.search);
      target.current =
        params.get("session") ||
        tg.initDataUnsafe?.start_param?.replace(/^browser_/, "") ||
        null;
      // Capture the SDK launch first, then remove Telegram's signed URL fragment.
      history.replaceState(null, "", location.pathname);
    }
    json(ROOT + "/auth", {
      method: "POST",
      body: { init_data: tg.initData, session_id: target.current },
    })
      .then((value) => {
        if (controller.signal.aborted) return;
        token.current = value.token;
        setLaunch({ sessionId: value.session_id, expires: value.expires });
      })
      .catch((failure) => {
        if (!controller.signal.aborted) setError(failure.message);
      });
    return () => {
      controller.abort();
      token.current = null;
      tg.BackButton?.offClick(close);
      tg.BackButton?.hide();
      for (const [event, callback] of Object.entries(events))
        tg.offEvent(event, callback);
    };
  }, [sdkReady, json, retry]);

  useEffect(() => {
    if (!launch) return;
    const delay = Math.max(0, launch.expires * 1000 - Date.now());
    const timer = setTimeout(() => {
      token.current = null;
      setLaunch(null);
      setError("This browser session expired. Reopen it from Telegram.");
    }, delay);
    return () => clearTimeout(timer);
  }, [launch]);

  const perform = async (action) => {
    try {
      await action();
    } catch (failure) {
      setError(failure.message);
    }
  };
  return (
    <main className="telegram-mini-app" aria-label="Theos browser in Telegram">
      <Script
        src="https://telegram.org/js/telegram-web-app.js"
        nonce={nonce}
        strategy="afterInteractive"
        onReady={() => setSdkReady(true)}
        onError={() =>
          setError(
            "Telegram could not load. Close this panel and reopen it from your chat.",
          )
        }
      />
      <header className="mini-heading">
        <span className="mini-brand">
          <Icon name="globe" /> Theos
        </span>
        <span>From your Telegram chat</span>
      </header>
      {error ? (
        <section className="mini-notice" role="alert">
          <h1>Open your browser task</h1>
          <p>{error}</p>
          <button
            className="soft-button"
            onClick={() =>
              sdkReady ? setRetry((value) => value + 1) : location.reload()
            }
          >
            Try again
          </button>
        </section>
      ) : !launch ? (
        <section className="mini-notice" role="status">
          <Icon name="loading" />
          <p>Connecting to your private browser…</p>
        </section>
      ) : (
        <>
          <BrowserViewer
            sessionId={launch.sessionId}
            basePath={ROOT}
            miniApp
            active={active}
            onExpand={() => telegram.current?.expand()}
            onStatus={(value) => setContinuation(value.continuation || null)}
            onResumed={(value) => setContinuation(value.continuation)}
            connection={{
              api,
              json,
              chat: { busy: false },
              browserPanel: hidden ? null : launch.sessionId,
              setBrowserPanel: (value) => setHidden(value === null),
              perform,
            }}
          />
          {hidden && (
            <button className="soft-button" onClick={() => setHidden(false)}>
              Show browser
            </button>
          )}
          {continuation && (
            <section className="mini-completion" role="status">
              <Icon name="check" />
              <p>
                {["queued", "running"].includes(continuation)
                  ? "Your task is continuing in Telegram. You can close this panel."
                  : continuation === "completed"
                    ? "Check your Telegram chat for the result."
                    : "Check your Telegram chat before continuing. The task may have changed or been interrupted."}
              </p>
              <button
                className="soft-button"
                onClick={() => telegram.current?.close()}
              >
                Back to chat
              </button>
            </section>
          )}
          <p className="mini-privacy">
            <Icon name="lock" /> Sign in on the page when needed. Your browser
            input stays out of chat.
          </p>
        </>
      )}
    </main>
  );
}
