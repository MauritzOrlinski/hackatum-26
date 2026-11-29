import { useState } from "react";

import { useAccount } from "~/lib/account";
import { signIn } from "~/lib/api";

const input =
  "h-10 w-full rounded-lg border border-line bg-surface px-3 text-sm shadow-card";

/** Sign in, or create an account: a name and a password, nothing else. */
export function SignInForm() {
  const { setAccount } = useAccount();
  const [mode, setMode] = useState<"login" | "register">("login");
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
    <form onSubmit={submit} className="max-w-xs space-y-3">
      <input
        value={name}
        onChange={(e) => setName(e.target.value)}
        placeholder="Name"
        aria-label="Name"
        autoComplete="username"
        className={input}
      />
      <input
        type="password"
        value={password}
        onChange={(e) => setPassword(e.target.value)}
        placeholder="Password"
        aria-label="Password"
        autoComplete={mode === "login" ? "current-password" : "new-password"}
        className={input}
      />
      <button
        type="submit"
        disabled={sending || !name || !password}
        className="h-10 w-full rounded-lg bg-ink text-sm font-medium text-surface transition-opacity disabled:opacity-40"
      >
        {mode === "login" ? "Sign in" : "Create account"}
      </button>
      {error && (
        <p className="text-sm text-muted" role="alert">
          {error}
        </p>
      )}
      <button
        type="button"
        onClick={() => {
          setMode(mode === "login" ? "register" : "login");
          setError("");
        }}
        className="text-sm font-medium text-accent hover:underline"
      >
        {mode === "login" ? "Create an account" : "I have an account"}
      </button>
    </form>
  );
}
