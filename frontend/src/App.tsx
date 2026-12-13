import { FormEvent, useCallback, useEffect, useRef, useState } from "react";
import { AgentEvent, api, describe, FINAL, Operation } from "./api";

interface SystemStats {
  cpu_percent: number;
  ram_used_gb: number;
  ram_total_gb: number;
  ram_percent: number;
  disk_free_gb: number;
}

interface HistoryItem {
  task_id: string;
  prompt: string;
  status: string;
  tool: string | null;
  operation_id: string | null;
  summary: string | null;
  updated_at: number;
}

export default function App() {
  const [message, setMessage] = useState("");
  const [events, setEvents] = useState<AgentEvent[]>([]);
  const [taskId, setTaskId] = useState<string | null>(null);
  const [pending, setPending] = useState<Operation[]>([]);
  const [historyItems, setHistoryItems] = useState<HistoryItem[]>([]);
  const [system, setSystem] = useState<SystemStats | null>(null);
  const [online, setOnline] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const stream = useRef<EventSource | null>(null);

  const last = events[events.length - 1];
  const running = taskId !== null && !(last && FINAL.includes(last.type));

  const refresh = useCallback(async () => {
    try {
      const health = await api<{ ollama: string; model_installed: boolean }>("/health");
      setOnline(health.ollama === "ok" && health.model_installed);
      const [opsRes, histRes, sysRes] = await Promise.allSettled([
        api<{ pending: Operation[] }>("/operations"),
        api<{ tasks: HistoryItem[] }>("/history?limit=15"),
        api<SystemStats>("/system"),
      ]);
      if (opsRes.status === "fulfilled") setPending(opsRes.value.pending);
      if (histRes.status === "fulfilled") setHistoryItems(histRes.value.tasks);
      if (sysRes.status === "fulfilled") setSystem(sysRes.value);
    } catch {
      setOnline(false);
    }
  }, []);

  useEffect(() => {
    refresh();
    const timer = setInterval(refresh, 3000);
    return () => {
      clearInterval(timer);
      stream.current?.close();
    };
  }, [refresh]);

  function watch(id: string) {
    stream.current?.close();
    const source = new EventSource(`/api/tasks/${id}/events`);
    stream.current = source;
    source.onopen = () => setEvents([]);
    source.onmessage = (raw) => {
      const event: AgentEvent = JSON.parse(raw.data);
      setEvents((previous) => [...previous, event]);
      if (FINAL.includes(event.type)) source.close();
      if (event.type === "needs_approval" || FINAL.includes(event.type)) refresh();
    };
    source.onerror = () => {
      if (source.readyState === EventSource.CLOSED) {
        setTaskId(null);
        setError("Lost the live connection to this task.");
      }
    };
  }

  async function run(action: () => Promise<unknown>) {
    setBusy(true);
    setError("");
    try {
      await action();
    } catch (problem) {
      setError((problem as Error).message);
    }
    await refresh();
    setBusy(false);
  }

  function send(event: FormEvent) {
    event.preventDefault();
    run(async () => {
      const { task_id } = await api<{ task_id: string }>("/tasks", { message: message.trim() });
      setEvents([]);
      setTaskId(task_id);
      setMessage("");
      watch(task_id);
    });
  }

  const post = (path: string) => run(() => api(path, undefined, "POST"));
  const button = "rounded-lg px-4 py-2 font-medium disabled:opacity-40";

  return (
    <main className="min-h-screen bg-slate-950 p-4 text-slate-100">
      <div className="mx-auto max-w-xl space-y-4">
        <header className="flex items-center justify-between">
          <h1 className="text-xl font-bold">Local Agent Companion</h1>
          <span className={online ? "text-sm text-emerald-400" : "text-sm text-red-400"}>
            {online ? "● Ready" : "● Offline"}
          </span>
        </header>

        {system && (
          <section className="grid grid-cols-3 gap-2 rounded-xl bg-slate-900 p-3 text-xs">
            <div>
              <p className="text-slate-400">CPU</p>
              <p className="font-semibold">{system.cpu_percent}%</p>
            </div>
            <div>
              <p className="text-slate-400">RAM</p>
              <p className="font-semibold">
                {system.ram_used_gb} / {system.ram_total_gb} GB ({system.ram_percent}%)
              </p>
            </div>
            <div>
              <p className="text-slate-400">Free Disk</p>
              <p className="font-semibold">{system.disk_free_gb} GB</p>
            </div>
          </section>
        )}

        <form onSubmit={send} className="flex gap-2">
          <input
            value={message}
            onChange={(e) => setMessage(e.target.value)}
            maxLength={4000}
            placeholder="What should the agent do?"
            className="min-w-0 flex-1 rounded-lg border border-slate-700 bg-slate-900 px-3 py-2"
          />
          <button disabled={busy || running || !message.trim()} className={`${button} bg-sky-600`}>
            Send
          </button>
        </form>

        {error && <p className="rounded-lg bg-red-950 p-3 text-red-300">{error}</p>}

        {pending.map((operation) => (
          <section key={operation.id} className="space-y-3 rounded-xl border border-amber-500 bg-slate-900 p-4">
            <h2 className="font-semibold text-amber-300">
              Approve moving {operation.plan.files.length} file(s) into “{operation.plan.destination}”?
            </h2>
            <ul className="max-h-48 overflow-auto text-sm break-all">
              {operation.plan.files.map((file) => (
                <li key={file.name}>
                  {file.name} <span className="text-slate-500">({file.size} bytes)</span>
                </li>
              ))}
            </ul>
            {operation.plan.skipped.length > 0 && (
              <p className="text-sm text-slate-400">
                Skipped, already in the folder: {operation.plan.skipped.join(", ")}
              </p>
            )}
            <div className="flex gap-2">
              <button disabled={busy} onClick={() => post(`/operations/${operation.id}/approve`)} className={`${button} bg-emerald-600`}>
                Approve
              </button>
              <button disabled={busy} onClick={() => post(`/operations/${operation.id}/reject`)} className={`${button} bg-slate-700`}>
                Reject
              </button>
            </div>
          </section>
        ))}

        <section className="space-y-2 rounded-xl bg-slate-900 p-4">
          <div className="flex items-center justify-between">
            <h2 className="font-semibold">Activity</h2>
            {running && (
              <button onClick={() => post(`/tasks/${taskId}/cancel`)} className="text-sm text-red-400">
                Cancel task
              </button>
            )}
          </div>
          {events.length === 0 && <p className="text-sm text-slate-500">No activity yet.</p>}
          <ol className="space-y-1 text-sm break-words">
            {events.map((event, index) => (
              <li key={index} className="border-l-2 border-slate-700 pl-3">
                {describe(event)}
              </li>
            ))}
          </ol>
        </section>

        <section className="space-y-2 rounded-xl bg-slate-900 p-4">
          <h2 className="font-semibold">Task History</h2>
          {historyItems.length === 0 && <p className="text-sm text-slate-500">No recorded tasks yet.</p>}
          <ul className="max-h-60 space-y-2 overflow-auto text-sm">
            {historyItems.map((item) => (
              <li key={item.task_id} className="rounded-lg border border-slate-800 bg-slate-950 p-2.5">
                <div className="flex items-center justify-between gap-2">
                  <span className="font-medium break-words">{item.prompt || item.task_id}</span>
                  <span className="shrink-0 rounded bg-slate-800 px-2 py-0.5 text-xs text-sky-300">
                    {item.status}
                  </span>
                </div>
                <p className="mt-1 text-xs text-slate-400">
                  {item.tool ? `Tool: ${item.tool} · ` : ""}
                  {item.summary ?? ""}
                </p>
              </li>
            ))}
          </ul>
        </section>
      </div>
    </main>
  );
}
