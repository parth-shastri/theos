import { useEffect, useId, useState } from "react";
import { useWorkspace } from "../state/WorkspaceContext";
import RecoveryPhrase from "./RecoveryPhrase";

export default function PasswordSettings({ action, onReady }) {
  const { json } = useWorkspace();
  const id = useId();
  const [settings, setSettings] = useState(null);
  const [account, setAccount] = useState("");
  const [busy, setBusy] = useState(false);
  const [feedback, setFeedback] = useState(null);
  const [phrase, setPhrase] = useState(null);
  const [showPassword, setShowPassword] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    json("/api/auth/password", { signal: controller.signal })
      .then((result) => {
        setSettings(result);
        setAccount(
          result.account.includes(":") && !result.enabled ? "" : result.account,
        );
        onReady?.(result.enabled);
      })
      .catch((error) => {
        if (error.name !== "AbortError")
          setFeedback({ error: true, text: error.message });
      });
    return () => controller.abort();
  }, [json, onReady]);

  const update = async (path, method, body, form) => {
    if (busy) return;
    setBusy(true);
    onReady?.(false);
    setFeedback(null);
    try {
      const result = await json(path, { method, body });
      // Keep the one-time phrase only in this mounted view, never browser storage.
      const { recovery_phrase, ...status } = result;
      setSettings(status);
      setAccount(status.account);
      setPhrase(recovery_phrase || null);
      onReady?.(status.enabled && !recovery_phrase);
      form?.reset();
      setFeedback({
        text: path.endsWith("recovery")
          ? recovery_phrase
            ? "Recovery phrase replaced."
            : "Recovery phrase removed."
          : status.enabled
            ? "Password saved."
            : "Password removed.",
      });
    } catch (error) {
      onReady?.(Boolean(settings?.enabled));
      if (error.name !== "AbortError")
        setFeedback({ error: true, text: error.message });
    } finally {
      setBusy(false);
    }
  };

  if (phrase)
    return (
      <RecoveryPhrase
        account={settings.account}
        phrase={phrase}
        onDone={() => {
          setPhrase(null);
          onReady?.(settings.enabled);
        }}
      />
    );

  return (
    <div className="password-settings">
      <form
        method="post"
        onSubmit={(event) => {
          event.preventDefault();
          if (busy || !settings) return;
          const form = event.currentTarget;
          const data = new FormData(form);
          void update(
            "/api/auth/password",
            "POST",
            {
              account,
              password: data.get("password"),
              confirmation: data.get("confirmation"),
              generate_recovery: data.get("recovery") === "on",
            },
            form,
          );
        }}
      >
        <p>Use your username and password to sign in on another device.</p>
        <label htmlFor={id + "-account"}>Username</label>
        <input
          id={id + "-account"}
          name="username"
          autoComplete="username"
          autoCapitalize="none"
          spellCheck={false}
          required
          disabled={busy || !settings}
          value={account}
          onChange={(event) => setAccount(event.target.value)}
        />
        <small>
          Choose 3–64 letters, numbers, or underscores, or keep your existing
          account ID.
        </small>
        <label htmlFor={id + "-password"}>New password</label>
        <input
          id={id + "-password"}
          name="password"
          type={showPassword ? "text" : "password"}
          autoComplete="new-password"
          aria-describedby={id + "-rules"}
          minLength={12}
          maxLength={128}
          required
          disabled={busy || !settings}
        />
        <small id={id + "-rules"}>
          Use 12–128 characters. Spaces are welcome. No special characters or
          capitals required.
        </small>
        <label htmlFor={id + "-confirmation"}>Confirm password</label>
        <input
          id={id + "-confirmation"}
          name="confirmation"
          type={showPassword ? "text" : "password"}
          autoComplete="new-password"
          required
          disabled={busy || !settings}
        />
        <label className="auth-check">
          <input
            type="checkbox"
            checked={showPassword}
            onChange={(event) => setShowPassword(event.target.checked)}
          />{" "}
          Show password
        </label>
        <label className="auth-check">
          <input type="checkbox" name="recovery" disabled={busy || !settings} />
          {settings?.recovery_enabled
            ? "Replace my recovery phrase"
            : "Add a recovery phrase (optional)"}
        </label>
        {settings?.recovery_enabled && (
          <small>
            Changing your password removes your previous recovery phrase. Select
            above to get a replacement.
          </small>
        )}
        <div className="password-actions">
          <button
            className="primary"
            type="submit"
            disabled={busy || !settings}
          >
            {action === "reset"
              ? "Reset password"
              : settings?.enabled
                ? "Change password"
                : "Set password"}
          </button>
          {settings?.enabled && !action && (
            <button
              type="button"
              disabled={busy}
              onClick={(event) =>
                void update(
                  "/api/auth/password",
                  "DELETE",
                  undefined,
                  event.currentTarget.form,
                )
              }
            >
              Remove password
            </button>
          )}
        </div>
      </form>
      {feedback && (
        <p
          role={feedback.error ? "alert" : "status"}
          className={feedback.error ? "error" : undefined}
        >
          {feedback.text}
        </p>
      )}
      {settings?.enabled && !action && (
        <form
          className="recovery-settings"
          method="post"
          onSubmit={(event) => {
            event.preventDefault();
            const form = event.currentTarget;
            void update(
              "/api/auth/recovery",
              "POST",
              {
                password: new FormData(form).get("current-password"),
              },
              form,
            );
          }}
        >
          <h3>Account recovery</h3>
          <p>
            {settings.recovery_enabled
              ? "A recovery phrase is saved. You can replace or remove it."
              : "Optional: save a recovery phrase in case you forget your password."}
          </p>
          <label htmlFor={id + "-current"}>Current password</label>
          <input
            id={id + "-current"}
            name="current-password"
            type="password"
            autoComplete="current-password"
            required
            disabled={busy}
          />
          <div className="password-actions">
            <button type="submit" disabled={busy}>
              {settings.recovery_enabled
                ? "Replace recovery phrase"
                : "Add recovery phrase"}
            </button>
            {settings.recovery_enabled && (
              <button
                type="button"
                disabled={busy}
                onClick={(event) => {
                  const form = event.currentTarget.form;
                  if (form.reportValidity())
                    void update(
                      "/api/auth/recovery",
                      "DELETE",
                      {
                        password: new FormData(form).get("current-password"),
                      },
                      form,
                    );
                }}
              >
                Remove recovery phrase
              </button>
            )}
          </div>
        </form>
      )}
    </div>
  );
}
