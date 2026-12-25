import { useSyncExternalStore, type ReactNode } from "react";

const listen = (changed: () => void) => {
  window.addEventListener("popstate", changed);
  return () => window.removeEventListener("popstate", changed);
};

/** The current path and query, re-rendering when either changes. */
export const useLocation = () => useSyncExternalStore(listen, () => window.location.pathname + window.location.search);

export function go(to: string, replace = false) {
  window.history[replace ? "replaceState" : "pushState"](null, "", to);
  window.dispatchEvent(new PopStateEvent("popstate"));
}

export function Link({ to, className, children, current }: { to: string; className?: string; children: ReactNode; current?: boolean }) {
  return (
    <a href={to} className={className} aria-current={current ? "page" : undefined} onClick={(event) => {
      if (event.metaKey || event.ctrlKey || event.shiftKey) return;
      event.preventDefault();
      go(to);
    }}>
      {children}
    </a>
  );
}
