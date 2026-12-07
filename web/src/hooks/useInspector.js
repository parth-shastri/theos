import { useEffect, useState } from "react";

export function useInspector({ owner, sessionId, enabled, json }) {
  const key = owner && sessionId ? `${owner}:${sessionId}` : null;
  const [state, setState] = useState(null);
  useEffect(() => {
    if (!enabled || !key) return;
    const controller = new AbortController();
    let timer;
    let pending = false;
    const refresh = async () => {
      clearTimeout(timer);
      if (controller.signal.aborted || pending) return;
      if (document.hidden) return;
      pending = true;
      try {
        const data = await json(
          `/api/sessions/${encodeURIComponent(sessionId)}/inspector`,
          {
            signal: AbortSignal.any([
              controller.signal,
              AbortSignal.timeout(10000),
            ]),
          },
        );
        if (!controller.signal.aborted)
          setState({ key, data, error: "", fetchedAt: Date.now() });
      } catch (error) {
        if (!controller.signal.aborted) {
          setState((previous) => ({
            ...(previous?.key === key ? previous : {}),
            key,
            error:
              error.name === "TimeoutError"
                ? "Context refresh timed out."
                : "Context could not be refreshed.",
          }));
        }
      } finally {
        pending = false;
        if (!controller.signal.aborted) timer = setTimeout(refresh, 2000);
      }
    };
    refresh();
    document.addEventListener("visibilitychange", refresh);
    return () => {
      controller.abort();
      clearTimeout(timer);
      document.removeEventListener("visibilitychange", refresh);
    };
  }, [enabled, key, sessionId, json]);
  // A session or account switch must hide the previous owner's snapshot immediately,
  // before the next effect or network response runs.
  return state?.key === key ? state : null;
}
