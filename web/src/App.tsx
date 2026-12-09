import { useEffect, useState } from "react";

import { api, SESSION_ENDED, type User } from "./api/client";
import { useRoute } from "./lib/router";
import Login from "./pages/Login";
import Tasks from "./pages/Tasks";
import Shell from "./shell/Shell";
import EmptyState from "./ui/EmptyState";
import Skeleton from "./ui/Skeleton";
import { ToastProvider } from "./ui/Toast";

/** Login first; then the shell and one screen per route. */
export default function App() {
  const [user, setUser] = useState<User | null | undefined>(undefined); // undefined: checking
  const [ended, setEnded] = useState(false);

  useEffect(() => {
    const controller = new AbortController();
    api.me(controller.signal).then(setUser, () => {
      if (!controller.signal.aborted) setUser(null);
    });
    const onEnded = () => {
      setUser((before) => {
        if (before) setEnded(true);
        return null;
      });
    };
    window.addEventListener(SESSION_ENDED, onEnded);
    return () => {
      controller.abort();
      window.removeEventListener(SESSION_ENDED, onEnded);
    };
  }, []);

  if (user === undefined) return <Skeleton rows={2} label="Starting" />;
  if (user === null) {
    return (
      <Login
        ended={ended}
        onLogin={(u) => {
          setEnded(false);
          setUser(u);
        }}
      />
    );
  }
  return (
    <ToastProvider>
      <Shell user={user} onLogout={() => setUser(null)}>
        <Screen />
      </Shell>
    </ToastProvider>
  );
}

function Screen() {
  const route = useRoute();
  switch (route.name) {
    case "tasks":
      return <Tasks status={route.status} />;
    case "task":
    case "exports":
    case "metrics":
      // shortcut: screens not built yet (Phase 7 steps 5-6), replace with the real pages
      return <EmptyState title="Not built yet">This screen comes in the next step.</EmptyState>;
    default:
      return (
        <EmptyState title="Page not found">
          That address does not exist. <a href="#/">Go to the task queue</a>.
        </EmptyState>
      );
  }
}
