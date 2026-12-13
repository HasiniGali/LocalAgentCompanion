import { FormEvent, useEffect, useState } from "react";
import { api } from "./api";
import App from "./App";

/** Shows the login screen until the server accepts the password. */
export default function Root() {
  const [loggedIn, setLoggedIn] = useState(false);
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    const leave = () => setLoggedIn(false);
    window.addEventListener("logged-out", leave);
    api("/health").then(() => setLoggedIn(true)).catch(() => {});
    return () => window.removeEventListener("logged-out", leave);
  }, []);

  async function login(event: FormEvent) {
    event.preventDefault();
    setError("");
    try {
      await api("/login", { password });
      setPassword("");
      setLoggedIn(true);
    } catch (problem) {
      setError((problem as Error).message);
    }
  }

  if (loggedIn) {
    return (
      <div className="min-h-screen bg-slate-950">
        <App />
        <button
          onClick={() => api("/logout", undefined, "POST").finally(() => setLoggedIn(false))}
          className="block w-full py-4 text-sm text-slate-500"
        >
          Log out
        </button>
      </div>
    );
  }

  return (
    <main className="flex min-h-screen items-center justify-center bg-slate-950 p-4 text-slate-100">
      <form onSubmit={login} className="w-full max-w-xs space-y-3">
        <h1 className="text-xl font-bold">Local Agent Companion</h1>
        <input
          type="password"
          value={password}
          onChange={(e) => setPassword(e.target.value)}
          placeholder="Password"
          autoComplete="current-password"
          className="w-full rounded-lg border border-slate-700 bg-slate-900 px-3 py-2"
        />
        <button disabled={!password} className="w-full rounded-lg bg-sky-600 px-4 py-2 font-medium disabled:opacity-40">
          Log in
        </button>
        {error && <p className="text-sm text-red-400">{error}</p>}
      </form>
    </main>
  );
}
