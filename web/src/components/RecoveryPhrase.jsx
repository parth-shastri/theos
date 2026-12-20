import { useId, useState } from "react";
import { Button } from "./ui/button";

export default function RecoveryPhrase({ account, phrase, onDone }) {
  const id = useId();
  const [copied, setCopied] = useState(false);
  const [copyError, setCopyError] = useState(false);
  return (
    <section className="recovery-backup" aria-labelledby={id + "-title"}>
      <h2 id={id + "-title"}>Save your recovery phrase</h2>
      <p>
        Store this privately in your password manager or download a copy. Anyone
        with this phrase can reset your password. It is shown only now.
      </p>
      <p>
        Username: <strong>{account}</strong>
      </p>
      <label htmlFor={id}>Recovery phrase</label>
      <textarea
        id={id}
        value={phrase}
        readOnly
        autoComplete="off"
        spellCheck={false}
      />
      <div className="password-actions">
        <button
          type="button"
          onClick={async () => {
            try {
              await navigator.clipboard.writeText(phrase);
              setCopied(true);
              setCopyError(false);
            } catch {
              setCopyError(true);
            }
          }}
        >
          {copied ? "Copied" : "Copy phrase"}
        </button>
        <button
          type="button"
          onClick={() => {
            const url = URL.createObjectURL(
              new Blob(
                [
                  "Theos recovery backup\nUsername: " +
                    account +
                    "\nRecovery phrase: " +
                    phrase +
                    "\nKeep this file private.\n",
                ],
                { type: "text/plain" },
              ),
            );
            const link = document.createElement("a");
            link.href = url;
            link.download = "theos-recovery.txt";
            link.click();
            setTimeout(() => URL.revokeObjectURL(url), 1000);
          }}
        >
          Download backup
        </button>
      </div>
      {copyError && (
        <p role="alert">
          Select the phrase above and copy it, or download a backup.
        </p>
      )}
      <Button className="primary" type="button" onClick={onDone}>
        I saved my recovery phrase
      </Button>
    </section>
  );
}
