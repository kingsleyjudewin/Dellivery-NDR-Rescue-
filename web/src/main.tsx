import { MutationCache, QueryCache, QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { useState } from "react";
import { createRoot } from "react-dom/client";
import { ApiError } from "./api";
import { Case } from "./Case";
import { Chat } from "./Chat";
import { Command } from "./Command";
import "./index.css";
import { Login } from "./Login";
import { Results } from "./Results";
import { useLocation } from "./router";
import { Shipments } from "./Shipments";
import { Operator } from "./ui";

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
  const [path, search] = useLocation().split("?");
  const [operator, setOperator] = useState(() => localStorage.getItem(OPERATOR) ?? "");
  signedOut = () => { localStorage.removeItem(OPERATOR); setOperator(""); };

  const chat = path.match(/^\/c\/([^/]+)$/);
  if (chat) return <Chat token={chat[1]} />;
  if (!operator) {
    return <Login onDone={(name) => { localStorage.setItem(OPERATOR, name); client.clear(); setOperator(name); }} />;
  }
  const found = path.match(/^\/desk\/cases\/([^/]+)$/);
  // "/desk" is the command center; with a query ("?view=…") it is the shipment list, so old links still work.
  const page = found ? <Case key={found[1]} id={found[1]} />
    : path === "/desk/results" ? <Results /> : search ? <Shipments /> : <Command />;
  return <Operator.Provider value={operator}>{page}</Operator.Provider>;
}

createRoot(document.getElementById("root")!).render(
  <QueryClientProvider client={client}><App /></QueryClientProvider>,
);
