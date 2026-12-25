import { MutationCache, QueryCache, QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useState } from "react";
import { createRoot } from "react-dom/client";
import { ApiError } from "./api";
import { Case } from "./Case";
import { Chat } from "./Chat";
import "./index.css";
import { Inbox } from "./Inbox";
import { Login } from "./Login";
import { Results } from "./Results";
import { useLocation } from "./router";

const OPERATOR = "operator";
let signedOut = () => {};
const onError = (error: Error) => {
  if (error instanceof ApiError && error.status === 401 && !window.location.pathname.startsWith("/c/")) signedOut();
};
const client = new QueryClient({
  queryCache: new QueryCache({ onError }),
  mutationCache: new MutationCache({ onError }),
  defaultOptions: { queries: { retry: false } },
});

function App() {
  const path = useLocation().split("?")[0];
  const [operator, setOperator] = useState(() => localStorage.getItem(OPERATOR) ?? "");
  signedOut = () => { localStorage.removeItem(OPERATOR); setOperator(""); };

  const chat = path.match(/^\/c\/([^/]+)$/);
  if (chat) return <Chat token={chat[1]} />;
  if (!operator) {
    return <Login onDone={(name) => { localStorage.setItem(OPERATOR, name); client.clear(); setOperator(name); }} />;
  }
  const found = path.match(/^\/desk\/cases\/([^/]+)$/);
  if (found) return <Case key={found[1]} id={found[1]} operator={operator} />;
  return path === "/desk/results" ? <Results /> : <Inbox />;
}

createRoot(document.getElementById("root")!).render(
  <QueryClientProvider client={client}><App /></QueryClientProvider>,
);
