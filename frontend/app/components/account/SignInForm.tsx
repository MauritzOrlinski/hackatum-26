import { useState } from "react";
import { Link } from "react-router";

import { useAccount } from "~/lib/account";
import { signIn } from "~/lib/api";
import { PRIVACY_PATH } from "~/lib/paths";
import { APP_NAME } from "~/lib/theme";

type Mode = "login" | "register";

const WORDS: Record<Mode, { tab: string; title: string; submit: string }> = {
  login: { tab: "Sign in", title: "Welcome back", submit: "Sign in" },
  register: {
    tab: "Create account",
    title: `Join ${APP_NAME}`,
    submit: "Create account",
  },
};
const MODES: Mode[] = ["login", "register"];

/** Sign in, or create an account: a name and a password, nothing else. */
export function SignInForm() {
  const { setAccount } = useAccount();
  const [mode, setMode] = useState<Mode>("login");
  const [name, setName] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [sending, setSending] = useState(false);

  const submit = async (event: React.FormEvent) => {
    event.preventDefault();
    setSending(true);
    setError("");
    try {
      setAccount(await signIn(mode, name, password));
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setSending(false);
    }
  };

  return (
    <div className="mx-auto mt-4 w-full max-w-sm sm:mt-12">
      <div className="rounded-3xl border border-line bg-surface p-6 shadow-float sm:p-8">
        <div
          aria-hidden="true"
          className="flex h-11 w-11 items-center justify-center rounded-2xl bg-ink text-base font-semibold text-surface"
        >
          {APP_NAME.slice(0, 1)}
        </div>
        <h1 className="mt-5 text-2xl font-semibold tracking-tight">
          {WORDS[mode].title}
        </h1>

        <div
          role="tablist"
          className="mt-6 grid grid-cols-2 rounded-xl bg-canvas p-1 text-sm font-medium"
        >
          {MODES.map((m) => (
            <button
              key={m}
              type="button"
              role="tab"
              aria-selected={mode === m}
              onClick={() => {
                setMode(m);
                setError("");
              }}
              className={`rounded-lg py-2 transition-colors ${
                mode === m
                  ? "bg-surface text-ink shadow-card"
                  : "text-muted hover:text-ink"
              }`}
            >
              {WORDS[m].tab}
            </button>
          ))}
        </div>

        <form onSubmit={submit} className="mt-6 space-y-4">
          <Field
            label="Name"
            hint={mode === "register" ? "3 to 30 letters or digits" : undefined}
          >
            <input
              value={name}
              onChange={(e) => setName(e.target.value)}
              autoComplete="username"
              autoCapitalize="none"
              spellCheck={false}
              className={input}
            />
          </Field>
          <Field
            label="Password"
            hint={mode === "register" ? "at least 8 characters" : undefined}
          >
            <input
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              autoComplete={
                mode === "login" ? "current-password" : "new-password"
              }
              className={input}
            />
          </Field>
          {error && (
            <p
              role="alert"
              className="rounded-xl bg-warn-soft px-3 py-2 text-sm text-warn"
            >
              {error}
            </p>
          )}
          <button
            type="submit"
            disabled={sending || !name || !password}
            className="h-11 w-full rounded-xl bg-ink text-sm font-semibold text-surface transition-opacity hover:opacity-90 disabled:opacity-40"
          >
            {WORDS[mode].submit}
          </button>
        </form>
      </div>
      <p className="mt-4 text-center text-xs text-subtle">
        No e-mail needed.{" "}
        <Link to={PRIVACY_PATH} className="font-medium hover:underline">
          What we store
        </Link>
      </p>
    </div>
  );
}

const input =
  "h-11 w-full rounded-xl border border-line bg-surface px-3.5 text-sm outline-none transition-shadow placeholder:text-subtle focus:border-accent focus:ring-4 focus:ring-accent-soft";

/** A labelled input with an optional hint on the right of the label. */
function Field({
  label,
  hint,
  children,
}: {
  label: string;
  hint?: string;
  children: React.ReactNode;
}) {
  return (
    <label className="block">
      <span className="mb-1.5 flex items-baseline justify-between text-xs font-medium">
        {label}
        {hint && <span className="font-normal text-subtle">{hint}</span>}
      </span>
      {children}
    </label>
  );
}
