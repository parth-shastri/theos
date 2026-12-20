import { useEffect, useRef, useState } from "react";
import { useWorkspace } from "../state/WorkspaceContext";
import { Icon } from "./Primitives";
import { Button } from "./ui/button";
import PasswordSettings from "./PasswordSettings";
import RecoveryPhrase from "./RecoveryPhrase";

export default function SignIn() {
  const {
    agentName,
    me,
    brand,
    json,
    loginError,
    clearLoginError,
    signingIn,
    signIn,
    onboarding,
    finishSignin,
    cancelSignin,
  } = useWorkspace();
  const [mode, setMode] = useState("password");
  const [account, setAccount] = useState("");
  const [token, setToken] = useState("");
  const [password, setPassword] = useState("");
  const [confirmation, setConfirmation] = useState("");
  const [phrase, setPhrase] = useState("");
  const [showPassword, setShowPassword] = useState(false);
  const [telegram, setTelegram] = useState(null);
  const [passwordReady, setPasswordReady] = useState(false);
  const [recovering, setRecovering] = useState(false);
  const [recoveryError, setRecoveryError] = useState("");
  const [recovered, setRecovered] = useState(null);
  const [copied, setCopied] = useState(false);
  const title = useRef(null);
  const resetTitle = useRef(null);
  const setupTitle = useRef(null);
  const focusTitle = useRef(false);
  const ready = Boolean(onboarding?.account || onboarding?.passwordAction);
  const busy = signingIn || recovering;
  const setup = mode === "setup" || mode === "reset";
  const recovery = mode === "recovery";

  useEffect(() => {
    if (me) return;
    const controller = new AbortController();
    fetch("/api/auth/options", { signal: controller.signal })
      .then((response) => (response.ok ? response.json() : null))
      .then((options) => {
        if (!controller.signal.aborted) setTelegram(options);
      })
      .catch(() => {});
    return () => controller.abort();
  }, [me]);
  useEffect(() => {
    if (!ready) setPasswordReady(false);
    else setupTitle.current?.focus();
  }, [ready]);
  useEffect(() => {
    if (recovered) resetTitle.current?.focus();
  }, [recovered]);
  useEffect(() => {
    if (focusTitle.current) title.current?.focus();
    focusTitle.current = false;
  }, [mode, recovered]);
  const changeMode = (next) => {
    focusTitle.current = true;
    setMode(next);
    setToken("");
    setPassword("");
    setConfirmation("");
    setPhrase("");
    setShowPassword(false);
    setRecoveryError("");
    clearLoginError();
  };
  const telegramHelp = (
    <div className="login-telegram-help">
      {telegram?.telegram_url && (
        <a
          className="connection-link"
          href={telegram.telegram_url}
          target="_blank"
          rel="noopener noreferrer"
        >
          Open Theos in Telegram <Icon name="arrowUpRight" />
        </a>
      )}
      <p>
        {mode === "reset" ? (
          <>
            Send <code>/password</code>
          </>
        ) : (
          <>
            Send <code>/web</code>
          </>
        )}{" "}
        in your private bot chat, open the link, and approve the matching code.
        New here? Send <code>/start</code> first.
      </p>
    </div>
  );

  return (
    <div id="login" className="login-wrap" hidden={!!me}>
      {recovered && (
        <section className="login-card" aria-label="Password reset complete">
          <h1 ref={resetTitle} tabIndex={-1}>
            Password reset
          </h1>
          <p>
            Your old phrase no longer works. Save this replacement, then sign in
            with your new password.
          </p>
          <RecoveryPhrase
            account={recovered.account}
            phrase={recovered.recovery_phrase}
            onDone={() => {
              setAccount(recovered.account);
              setRecovered(null);
              changeMode("password");
            }}
          />
        </section>
      )}
      <form
        id="login-form"
        className="login-card"
        hidden={!!onboarding || !!recovered}
        method="post"
        onSubmit={async (event) => {
          event.preventDefault();
          if (busy) return;
          if (recovery) {
            setRecovering(true);
            setRecoveryError("");
            try {
              const result = await json("/api/auth/recovery/reset", {
                method: "POST",
                body: {
                  account: account.trim(),
                  phrase,
                  password,
                  confirmation,
                },
              });
              setRecovered(result);
              setPhrase("");
              setPassword("");
              setConfirmation("");
            } catch (error) {
              if (error.name !== "AbortError") setRecoveryError(error.message);
            } finally {
              setRecovering(false);
            }
          } else {
            const credentials = setup
              ? { token: token.trim() }
              : { account: account.trim(), password };
            setToken("");
            setPassword("");
            await signIn(credentials, setup ? mode : undefined);
          }
        }}
      >
        <img src={brand} width="48" height="48" alt="" />
        <h1 id="agent-name" ref={title} tabIndex={-1}>
          {recovery || mode === "reset"
            ? "Reset your password"
            : setup
              ? "Set up a password"
              : agentName}
        </h1>
        <p>
          {recovery
            ? "Use your saved recovery phrase to choose a new password."
            : setup
              ? "Verify your existing account, then choose a username and password."
              : "Sign in to your personal workspace."}
        </p>
        {setup ? (
          <>
            {telegram?.telegram && telegramHelp}
            <label htmlFor="token">Access token</label>
            <input
              id="token"
              type="password"
              autoComplete="off"
              placeholder="Your existing access token"
              required
              disabled={busy}
              value={token}
              onChange={(event) => setToken(event.target.value)}
            />
            <small>
              Already have a token? Use it once here to set up password login.
            </small>
          </>
        ) : (
          <>
            <label htmlFor="login-account">Username</label>
            <input
              id="login-account"
              name="username"
              autoComplete="username"
              autoCapitalize="none"
              spellCheck={false}
              required
              disabled={busy}
              value={account}
              onChange={(event) => setAccount(event.target.value)}
            />
            {recovery && (
              <>
                <label htmlFor="login-recovery">Recovery phrase</label>
                <textarea
                  id="login-recovery"
                  autoComplete="off"
                  autoCapitalize="none"
                  spellCheck={false}
                  required
                  disabled={busy}
                  maxLength={256}
                  value={phrase}
                  onChange={(event) => setPhrase(event.target.value)}
                />
                <small>
                  Enter your saved words in order, separated by hyphens or
                  spaces.
                </small>
              </>
            )}
            <label htmlFor="login-password">
              {recovery ? "New password" : "Password"}
            </label>
            <input
              id="login-password"
              name="password"
              type={showPassword ? "text" : "password"}
              autoComplete={recovery ? "new-password" : "current-password"}
              minLength={recovery ? 12 : undefined}
              maxLength={128}
              required
              disabled={busy}
              value={password}
              onChange={(event) => setPassword(event.target.value)}
            />
            {recovery && (
              <>
                <small>
                  Use 12–128 characters. Spaces are welcome. No special
                  characters or capitals required.
                </small>
                <label htmlFor="login-confirmation">Confirm password</label>
                <input
                  id="login-confirmation"
                  name="confirmation"
                  type={showPassword ? "text" : "password"}
                  autoComplete="new-password"
                  required
                  disabled={busy}
                  value={confirmation}
                  onChange={(event) => setConfirmation(event.target.value)}
                />
              </>
            )}
            <label className="auth-check">
              <input
                type="checkbox"
                checked={showPassword}
                onChange={(event) => setShowPassword(event.target.checked)}
              />{" "}
              Show password
            </label>
          </>
        )}
        <Button className="primary" type="submit" disabled={busy}>
          {busy
            ? "Please wait…"
            : setup
              ? "Verify access token"
              : recovery
                ? "Reset password"
                : "Sign in"}
          <Icon name="arrowUpRight" className="link-arrow" />
        </Button>
        <p id="login-error" className="error" role="alert">
          {recoveryError || loginError}
        </p>
        {mode === "password" ? (
          <>
            <div className="login-password-actions">
              <button
                type="button"
                disabled={busy}
                onClick={() => changeMode("setup")}
              >
                Set up a password
              </button>
              <button
                type="button"
                disabled={busy}
                onClick={() => changeMode("recovery")}
              >
                Forgot password?
              </button>
            </div>
            {telegram?.telegram && (
              <details className="auth-alternative">
                <summary>Continue through Telegram</summary>
                {telegramHelp}
              </details>
            )}
            <details className="auth-alternative">
              <summary>Existing access token</summary>
              <p>Use your existing token to switch to password login.</p>
              <button
                type="button"
                disabled={busy}
                onClick={() => changeMode("setup")}
              >
                Use an existing access token
              </button>
            </details>
          </>
        ) : (
          <>
            {recovery && (
              <details className="auth-alternative">
                <summary>Don’t have your recovery phrase?</summary>
                {telegram?.telegram && telegramHelp}
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => changeMode("reset")}
                >
                  Use an existing access token
                </button>
              </details>
            )}
            <button
              className="soft-button"
              type="button"
              disabled={busy}
              onClick={() => changeMode("password")}
            >
              Back to sign-in
            </button>
          </>
        )}
      </form>
      <section
        id="web-signin"
        className="login-card"
        aria-labelledby="web-signin-title"
        hidden={!onboarding}
      >
        <img src={brand} width="48" height="48" alt="" />
        <h1 id="web-signin-title" ref={setupTitle} tabIndex={-1}>
          {ready
            ? onboarding.passwordAction === "reset"
              ? "Reset your password"
              : "Set up password login"
            : "Confirm in Telegram"}
        </h1>
        {!ready && (
          <>
            <p>
              Match this code with the message in your private bot chat, then
              select Approve browser.
            </p>
            <output
              id="web-signin-code"
              className="signin-code"
              aria-label="Browser confirmation code"
            >
              {onboarding?.code}
            </output>
          </>
        )}
        <p
          id="web-signin-status"
          role="status"
          aria-live="polite"
          className={onboarding?.error ? "error" : undefined}
        >
          {onboarding?.error || onboarding?.status || "Preparing your sign-in…"}
        </p>
        {ready && (
          <>
            <PasswordSettings
              key={onboarding.account || onboarding.passwordAction}
              action={onboarding.passwordAction || "setup"}
              onReady={setPasswordReady}
            />
            {passwordReady && onboarding.token && (
              <details className="auth-alternative">
                <summary>API access (advanced)</summary>
                <label htmlFor="web-access-token">Personal API token</label>
                <input
                  id="web-access-token"
                  type="password"
                  value={onboarding.token}
                  readOnly
                  autoComplete="off"
                  spellCheck={false}
                />
                <button
                  type="button"
                  onClick={async () => {
                    try {
                      await navigator.clipboard.writeText(onboarding.token);
                      setCopied(true);
                    } catch {
                      setCopied(false);
                    }
                  }}
                >
                  {copied ? "Copied" : "Copy API token"}
                </button>
                <small>
                  For terminal and API clients. Keep private. Browser sign-in
                  uses your password.
                </small>
              </details>
            )}
            <Button
              id="finish-web-signin"
              className="primary"
              type="button"
              disabled={signingIn || !passwordReady}
              onClick={() => {
                changeMode("password");
                void finishSignin();
              }}
            >
              Open workspace <Icon name="arrowUpRight" className="link-arrow" />
            </Button>
          </>
        )}
        {!ready && (
          <button id="cancel-web-signin" type="button" onClick={cancelSignin}>
            Back to sign-in
          </button>
        )}
      </section>
    </div>
  );
}
