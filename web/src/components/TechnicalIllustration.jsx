"use client";

import { useEffect, useRef, useState } from "react";
import { useWorkspace } from "../state/WorkspaceContext";

export default function TechnicalIllustration({ fileId }) {
  const { api } = useWorkspace();
  const [content, setContent] = useState(null);
  const [error, setError] = useState("");
  const [attempt, setAttempt] = useState(0);
  const [height, setHeight] = useState(180);
  const frame = useRef(null);
  const channel = useRef(null);
  useEffect(() => {
    const controller = new AbortController();
    setContent(null);
    setError("");
    setHeight(180);
    channel.current = crypto.randomUUID();
    api("/api/illustrations/" + encodeURIComponent(fileId), {
      signal: controller.signal,
    })
      .then((response) => response.json())
      .then((value) => {
        if (!controller.signal.aborted) setContent(value);
      })
      .catch((failure) => {
        if (failure.name !== "AbortError")
          setError("The illustration could not be loaded.");
      });
    return () => controller.abort();
  }, [api, fileId, attempt]);
  useEffect(() => {
    const receive = (event) => {
      if (
        event.source !== frame.current?.contentWindow ||
        event.data?.channel !== channel.current ||
        event.data?.type !== "theos-illustration-size"
      )
        return;
      const next = event.data.height;
      if (Number.isFinite(next) && next >= 80 && next <= 2400)
        setHeight(Math.ceil(next));
    };
    const initialize = () =>
      frame.current?.contentWindow?.postMessage(
        {
          type: "theos-illustration-init",
          channel: channel.current,
          theme:
            document.documentElement.dataset.theme === "dark"
              ? "dark"
              : "light",
        },
        "*",
      );
    window.addEventListener("message", receive);
    const observer = new MutationObserver(initialize);
    observer.observe(document.documentElement, {
      attributes: true,
      attributeFilter: ["data-theme"],
    });
    const node = frame.current;
    node?.addEventListener("load", initialize);
    initialize();
    return () => {
      window.removeEventListener("message", receive);
      observer.disconnect();
      node?.removeEventListener("load", initialize);
    };
  }, [content]);
  if (error)
    return (
      <div className="technical-illustration-error" role="alert">
        {error}{" "}
        <button type="button" onClick={() => setAttempt((value) => value + 1)}>
          Try again
        </button>
      </div>
    );
  if (!content) return <p role="status">Loading illustration…</p>;
  return (
    <figure className="technical-illustration">
      <figcaption>{content.title}</figcaption>
      <iframe
        ref={frame}
        title={content.title}
        sandbox="allow-scripts"
        referrerPolicy="no-referrer"
        src={"/api/illustrations/" + encodeURIComponent(fileId) + "/frame"}
        style={{ height }}
      />
      <details>
        <summary>Text description</summary>
        <p>{content.description}</p>
      </details>
    </figure>
  );
}

export function LinkedIllustration() {
  const [identifier, setIdentifier] = useState(null);
  useEffect(() => {
    const value = new URLSearchParams(location.search).get("illustration");
    if (/^[a-f0-9]{32}$/.test(value || "")) setIdentifier(value);
  }, []);
  if (!identifier) return null;
  return (
    <section className="linked-illustration" aria-label="Illustration">
      <button
        type="button"
        onClick={() => {
          const url = new URL(location.href);
          url.searchParams.delete("illustration");
          history.replaceState(null, "", url);
          setIdentifier(null);
        }}
      >
        Return to conversation
      </button>
      <TechnicalIllustration fileId={identifier} />
    </section>
  );
}
