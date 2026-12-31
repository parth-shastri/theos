"use client";

import { useEffect, useRef, useState } from "react";
import { readEvents } from "../state/chat";

export function useBrowserStream({
  api,
  json,
  path,
  enabled,
  revision,
  retry,
  accept,
  setError,
  setAddress,
}) {
  const screen = useRef(null);
  const stream = useRef(null);
  const metadata = useRef(null);
  const connection = useRef(0);
  const [hasFrame, setHasFrame] = useState(false);
  const [visible, setVisible] = useState(true);
  const callbacks = useRef({ accept, setError, setAddress });
  callbacks.current = { accept, setError, setAddress };

  useEffect(() => {
    const update = () => setVisible(!document.hidden);
    update();
    document.addEventListener("visibilitychange", update);
    return () => document.removeEventListener("visibilitychange", update);
  }, []);

  useEffect(() => {
    const generation = ++connection.current;
    setHasFrame(false);
    stream.current = null;
    metadata.current = null;
    if (!enabled || !visible) return;
    const controller = new AbortController();
    let timer;
    async function connect() {
      let delay = 0;
      try {
        const response = await api(path + "/stream", {
          signal: controller.signal,
        });
        await readEvents(
          response,
          (event) => {
            if (controller.signal.aborted) return;
            if (event.type === "ready") stream.current = event.stream;
            if (event.type === "url") callbacks.current.setAddress(event.url);
            if (event.type === "control") callbacks.current.accept(event);
            if (event.type === "error") throw new Error(event.message);
            if (event.type !== "frame" || !screen.current) return;
            const element = screen.current;
            const mime = event.data.startsWith("iVBOR")
              ? "image/png"
              : "image/jpeg";
            element.onload = () => {
              if (controller.signal.aborted) return;
              metadata.current = event.metadata;
              setHasFrame(true);
              callbacks.current.setError("");
              // Ack only after the frame is decoded and painted in the viewer.
              requestAnimationFrame(() =>
                requestAnimationFrame(() => {
                  if (!controller.signal.aborted && stream.current)
                    json(path + "/input", {
                      method: "POST",
                      signal: controller.signal,
                      body: {
                        stream: stream.current,
                        revision,
                        events: [{ type: "ack", seq: event.seq }],
                      },
                    }).catch((failure) => {
                      if (!controller.signal.aborted) {
                        callbacks.current.setError(failure.message);
                        controller.abort();
                      }
                    });
                }),
              );
            };
            element.onerror = () => {
              if (!controller.signal.aborted) {
                callbacks.current.setError(
                  "The browser frame could not be displayed. Reconnect to continue.",
                );
                controller.abort();
              }
            };
            element.src = `data:${mime};base64,${event.data}`;
          },
          { requireDone: false },
        );
      } catch (failure) {
        delay = 3000;
        if (!controller.signal.aborted)
          callbacks.current.setError(failure.message);
      } finally {
        if (generation !== connection.current) return;
        stream.current = null;
        setHasFrame(false);
        if (!controller.signal.aborted) {
          timer = setTimeout(connect, delay);
        }
      }
    }
    connect();
    return () => {
      connection.current++;
      controller.abort();
      clearTimeout(timer);
      stream.current = null;
      if (screen.current) {
        screen.current.onload = null;
        screen.current.onerror = null;
        screen.current.removeAttribute("src");
      }
    };
  }, [api, json, path, enabled, visible, revision, retry]);

  return { screen, stream, metadata, hasFrame };
}
