import { useEffect, useState } from "react";
import { useWorkspace } from "../state/WorkspaceContext";
import { Glass, Icon } from "./Primitives";

export default function SavedBrowserAccess() {
  const { json } = useWorkspace();
  const [status, setStatus] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [confirmation, setConfirmation] = useState(null);
  useEffect(() => {
    const controller = new AbortController();
    json("/api/connections/browser/status", { signal: controller.signal })
      .then((value) => {
        if (!controller.signal.aborted) setStatus(value);
      })
      .catch((failure) => {
        if (failure.name !== "AbortError") setError(failure.message);
      });
    return () => controller.abort();
  }, [json]);

  async function forget(host) {
    setBusy(true);
    setError("");
    try {
      await json(
        host === "*"
          ? "/api/connections/browser/disconnect"
          : "/api/connections/browser/sites/" + encodeURIComponent(host),
        {
          method: host === "*" ? "POST" : "DELETE",
        },
      );
      setStatus(await json("/api/connections/browser/status"));
      setConfirmation(null);
    } catch (failure) {
      setError(failure.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Glass
      as="article"
      className="connection-card liquid-panel saved-browser-access"
    >
      <div className="connection-heading">
        <h3>Saved browser access</h3>
        <Icon name="lock" />
      </div>
      <p>
        Sign in as needed while chatting. Saved cookies and website data let
        Theos reuse your sessions. These entries do not confirm that you are
        still signed in.
      </p>
      {status?.saved ? (
        <>
          <ul className="saved-browser-sites">
            {status.sites.map((site) => (
              <li key={site.host}>
                <span>{site.host}</span>
                <button
                  className="soft-button"
                  disabled={busy}
                  onClick={() => setConfirmation(site.host)}
                  aria-label={`Forget ${site.host}`}
                >
                  Forget
                </button>
              </li>
            ))}
          </ul>
          <button
            className="soft-button"
            disabled={busy}
            onClick={() => setConfirmation("*")}
          >
            Forget all browser data
          </button>
        </>
      ) : (
        <p>{status ? "No saved browser data." : "Loading saved access…"}</p>
      )}
      {confirmation && (
        <div
          className="browser-forget-confirmation"
          role="group"
          aria-label="Confirm forgetting browser data"
        >
          <p>
            {confirmation === "*"
              ? "Forget all saved website data and close your browser?"
              : `Forget cookies and storage for ${confirmation}, including its subdomains? Open pages for this website will close.`}{" "}
            You may need to sign in again.
          </p>
          <button
            className="soft-button"
            disabled={busy}
            onClick={() => setConfirmation(null)}
          >
            Cancel
          </button>
          <button
            className="primary"
            disabled={busy}
            onClick={() => forget(confirmation)}
          >
            {busy ? "Forgetting…" : "Forget saved data"}
          </button>
        </div>
      )}
      {error && (
        <p role="alert" className="error">
          {error}
        </p>
      )}
    </Glass>
  );
}
