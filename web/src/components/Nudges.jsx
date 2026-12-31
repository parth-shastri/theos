import { useState, useEffect, useRef } from "react";
import { useWorkspace } from "../state/WorkspaceContext";

export function useNudges(active, owner, newestNudge) {
  const { json, chat } = useWorkspace();
  const [data, setData] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const pending = useRef(null);
  useEffect(() => {
    setData(null);
    return () => pending.current?.abort();
  }, [active, owner]);
  useEffect(() => {
    setError("");
    if (!active || !owner) return;
    const controller = new AbortController();
    json("/api/nudges", { signal: controller.signal })
      .then((result) => {
        if (!controller.signal.aborted) setData(result);
      })
      .catch((e) => {
        if (e.name !== "AbortError")
          setError("Nudge settings are unavailable.");
      });
    return () => controller.abort();
  }, [active, owner, json, newestNudge]);
  async function update(config, feedback) {
    const controller = new AbortController();
    pending.current = controller;
    setBusy(true);
    setError("");
    try {
      const result = await json(
        feedback ? "/api/nudges/feedback" : "/api/nudges",
        {
          signal: controller.signal,
          method: feedback ? "POST" : "PUT",
          body: feedback || {
            config,
            revision: data.revision,
            session: chat.id,
          },
        },
      );
      if (controller.signal.aborted) return false;
      setData(result);
      return true;
    } catch {
      if (controller.signal.aborted) return false;
      setError(
        "Could not save. Reopen Notifications to check your current settings.",
      );
      return false;
    } finally {
      setBusy(false);
    }
  }
  return { data, busy, error, update };
}

export function NudgeSettings({ nudges }) {
  const { data, error, busy, update } = nudges;
  const [invalid, setInvalid] = useState("");
  const [saved, setSaved] = useState(false);
  if (!data) return error ? <p role="alert">{error}</p> : null;
  const config = data.config;
  async function submit(event) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    if (form.has("enabled") && !form.has("source"))
      return setInvalid("Choose at least one source before enabling nudges.");
    if (Number(form.get("start")) >= Number(form.get("end")))
      return setInvalid("Choose an end hour later than the start.");
    setSaved(
      await update({
        enabled: form.has("enabled"),
        sources: form.getAll("source"),
        priority: form.get("priority").trim(),
        start_hour: Number(form.get("start")),
        end_hour: Number(form.get("end")),
        limit: Number(form.get("limit")),
      }),
    );
  }
  return (
    <>
      <details className="nudge-settings">
        <summary>
          Proactive nudges{" "}
          <span>
            {config.enabled
              ? data.channel === "browser"
                ? "Browser"
                : "Telegram + browser"
              : "Off"}
          </span>
        </summary>
        <p>
          Every 30 minutes during your chosen hours, Theos can share selected
          information with its model to suggest a timely next step. Reviews are
          read-only and can use model credits. Saving here delivers suggestions
          in Notifications only.
        </p>
        <form
          key={data.revision}
          onSubmit={submit}
          onChange={() => {
            setSaved(false);
            setInvalid("");
          }}
        >
          <fieldset disabled={busy}>
            <legend>What to review</legend>
            <div className="nudge-sources">
              {data.sources.map((item) => (
                <label key={item.id}>
                  <input
                    name="source"
                    type="checkbox"
                    value={item.id}
                    defaultChecked={config.sources.includes(item.id)}
                  />
                  <span>
                    {item.name}
                    {!item.available && <small>Disconnected</small>}
                  </span>
                </label>
              ))}
            </div>
            <p>
              Only connected accounts can be read. Chat covers up to four recent
              messages you wrote in the selected conversation. Gmail includes
              subjects and short previews. Select your primary calendar to pause
              during meetings or if availability is unknown.
            </p>
            <label>
              Current priority (optional)
              <input
                name="priority"
                maxLength={200}
                defaultValue={config.priority}
                placeholder="Finish the proposal this week"
              />
            </label>
            <div className="nudge-hours">
              <label>
                From
                <input
                  required
                  type="number"
                  min="0"
                  max="23"
                  name="start"
                  defaultValue={config.start_hour}
                />
              </label>
              <label>
                Until
                <input
                  required
                  type="number"
                  min="1"
                  max="24"
                  name="end"
                  defaultValue={config.end_hour}
                />
              </label>
              <label>
                Daily limit
                <input
                  required
                  type="number"
                  min="1"
                  max="3"
                  name="limit"
                  defaultValue={config.limit}
                />
              </label>
            </div>
            <p>
              Use whole hours on a 24-hour clock in {data.timezone}. Suggestions
              are at least two hours apart.
            </p>
            <label>
              <input
                type="checkbox"
                name="enabled"
                defaultChecked={config.enabled}
              />
              Enable nudges
            </label>
            <button className="soft-button" type="submit">
              {busy ? "Saving…" : "Save nudge settings"}
            </button>
            {invalid && <p role="alert">{invalid}</p>}
            {saved && !error && <span role="status">Saved</span>}
          </fieldset>
        </form>
      </details>
      {error && <p role="alert">{error}</p>}
    </>
  );
}

export function NudgeFeedback({ nudges, id }) {
  const { data, busy, update } = nudges;
  const identifier = id.slice("nudge:".length);
  const item = data?.feedback[identifier];
  if (!item) return null;
  if (item.choice)
    return (
      <span className="notification-date">
        {
          {
            useful: "Marked useful",
            later: "Two-hour pause requested",
            mute: "Source muted",
          }[item.choice]
        }
      </span>
    );
  return (
    <div className="nudge-feedback">
      {[
        ["useful", "Useful"],
        ["later", "Pause 2 hours"],
        ["mute", "Mute " + item.source],
      ].map(([choice, label]) => (
        <button
          type="button"
          key={choice}
          disabled={busy}
          className="soft-button"
          onClick={() => update(null, { identifier, choice })}
        >
          {label}
        </button>
      ))}
    </div>
  );
}
