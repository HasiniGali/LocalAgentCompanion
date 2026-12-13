export type Plan = {
  destination: string;
  files: { name: string; size: number }[];
  skipped: string[];
};

export type Operation = { id: string; created: string; plan: Plan };

export type AgentEvent = { type: string; data: any };

export const FINAL = ["done", "rejected", "failed", "cancelled"];

export async function api<T>(path: string, body?: unknown, method = body ? "POST" : "GET"): Promise<T> {
  const response = await fetch(`/api${path}`, {
    method,
    headers: body ? { "Content-Type": "application/json" } : undefined,
    body: body ? JSON.stringify(body) : undefined,
  });
  if (!response.ok) {
    // Session expired or server restarted: go back to the login screen.
    if (response.status === 401 && path !== "/login") window.dispatchEvent(new Event("logged-out"));
    const error = await response.json().catch(() => null);
    throw new Error(typeof error?.detail === "string" ? error.detail : `Request failed (${response.status})`);
  }
  return response.json();
}

/** Turn a raw event into one readable line. */
export function describe({ type, data }: AgentEvent): string {
  switch (type) {
    case "received":
      return `You asked: ${data}`;
    case "thinking":
      return "The local model is thinking…";
    case "tool_selected":
      return `Tool chosen: ${data.tool}`;
    case "needs_approval":
      return "Waiting for your approval";
    case "approved":
      return "Approved. Working…";
    case "file":
      return data.moved ? `Moved ${data.name}` : `Did not move ${data.name}: ${data.reason}`;
    case "cancelled":
      return "Cancelled";
    case "failed":
      return `Failed: ${data}`;
    case "rejected":
      return data?.detail ? `Refused: ${data.detail}` : "You rejected the plan. Nothing was moved.";
    case "done": {
      if (Array.isArray(data)) {
        const moved = data.filter((item) => item.moved).length;
        return `Finished: ${moved} of ${data.length} files moved`;
      }
      if (data.tool === "search_files") {
        const found = data.detail.map((item: any) => item.name);
        return found.length ? `Found: ${found.join(", ")}` : "No file or folder name matches.";
      }
      if (Array.isArray(data.detail)) {
        const names = data.detail.map((item: any) => (item.type === "folder" ? `${item.name}/` : item.name));
        return names.length ? `Contents: ${names.join(", ")}` : "That folder is empty.";
      }
      return data.detail;
    }
    default:
      return type;
  }
}
