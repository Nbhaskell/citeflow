import { useSyncExternalStore } from "react";

// A tiny hash router. Addresses hold only screen names, ids and status codes, never text from an
// email or invoice, so nothing about a document ends up in a URL, a history entry or a log.

export type Route =
  | { name: "tasks"; status?: string }
  | { name: "task"; id: number }
  | { name: "exports" }
  | { name: "metrics" }
  | { name: "notfound" };

export function parseHash(hash: string): Route {
  const path = hash.replace(/^#\/?/, "").replace(/\/+$/, "");
  if (path === "") return { name: "tasks" };
  const filtered = /^tasks\/status\/([a-z_]{1,32})$/.exec(path);
  if (filtered) return { name: "tasks", status: filtered[1] };
  const task = /^tasks\/(\d{1,9})$/.exec(path);
  if (task) return { name: "task", id: Number(task[1]) };
  if (path === "exports" || path === "metrics") return { name: path };
  return { name: "notfound" };
}

export function hrefFor(route: Route): string {
  switch (route.name) {
    case "tasks":
      return route.status ? `#/tasks/status/${route.status}` : "#/";
    case "task":
      return `#/tasks/${route.id}`;
    case "notfound":
      return "#/";
    default:
      return `#/${route.name}`;
  }
}

function subscribe(callback: () => void): () => void {
  window.addEventListener("hashchange", callback);
  return () => window.removeEventListener("hashchange", callback);
}

export function useRoute(): Route {
  const hash = useSyncExternalStore(subscribe, () => window.location.hash);
  return parseHash(hash);
}

export function navigate(route: Route): void {
  window.location.hash = hrefFor(route).slice(1);
}
