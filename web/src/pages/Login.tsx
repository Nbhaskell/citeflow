import { useEffect, useId, useState, type FormEvent } from "react";

import { api, ApiError, describe, UNREACHABLE, type User } from "../api/client";

/** Username and password. One message for any wrong pair; the API's own rate-limit message. */
export default function Login({
  ended,
  onLogin,
}: {
  ended: boolean;
  onLogin: (user: User) => void;
}) {
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [reachable, setReachable] = useState<boolean | null>(null);
  const errorId = useId();

  useEffect(() => {
    document.title = "Log in – CiteFlow";
    const controller = new AbortController();
    api.status(controller.signal).then(
      () => setReachable(true),
      (e: unknown) => {
        if (!controller.signal.aborted)
          setReachable(!(e instanceof ApiError && e.code === UNREACHABLE));
      },
    );
    return () => controller.abort();
  }, []);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (busy) return;
    setBusy(true);
    setError(null);
    try {
      onLogin(await api.login(username.trim(), password));
    } catch (e) {
      setError(e instanceof ApiError ? describe(e) : "Something went wrong.");
      setBusy(false);
    }
  }

  return (
    <>
      <main id="main" className="login">
        <section className="card login-card">
          <h1>
            <span className="brand-mark" aria-hidden="true" /> CiteFlow
          </h1>
          <p className="quiet">
            Review the invoices an agent has checked. Nothing is paid or sent.
          </p>
          {ended && !error && (
            <p className="banner banner-warn" role="status">
              Your session ended. Log in again.
            </p>
          )}
          <form onSubmit={(e) => void submit(e)} noValidate>
            <label className="field field-wide">
              <span>Username</span>
              <input
                autoComplete="username"
                value={username}
                maxLength={64}
                required
                aria-invalid={error ? true : undefined}
                aria-describedby={error ? errorId : undefined}
                onChange={(e) => setUsername(e.target.value)}
              />
            </label>
            <label className="field field-wide">
              <span>Password</span>
              <input
                type="password"
                autoComplete="current-password"
                value={password}
                maxLength={256}
                required
                aria-invalid={error ? true : undefined}
                aria-describedby={error ? errorId : undefined}
                onChange={(e) => setPassword(e.target.value)}
              />
            </label>
            {error && (
              <p id={errorId} className="field-error" role="alert">
                {error}
              </p>
            )}
            <button
              type="submit"
              className="button button-primary"
              disabled={!username.trim() || !password}
              aria-busy={busy || undefined}
            >
              {busy ? "Logging in" : "Log in"}
            </button>
          </form>
          <p className="quiet small">
            {reachable === null && "Checking the API…"}
            {reachable === true && "The API is running."}
            {reachable === false &&
              "Cannot reach CiteFlow. Start it with: python -m citeflow"}
          </p>
        </section>
      </main>
      <footer className="demo-footer">
        Demo data. All vendors, purchase orders, emails and invoices are
        invented.
      </footer>
    </>
  );
}
