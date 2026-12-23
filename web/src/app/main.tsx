import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "../fonts";
import "./app.css";
import { Library } from "./Library";
import { Workspace } from "./Workspace";
import { Link, useAddress } from "./ui";

function App() {
  const { pathname } = useAddress();
  if (pathname === "/sample") return <Workspace id={null} />;
  const contract = pathname.match(/^\/app\/c\/([0-9a-f-]{36})$/)?.[1];
  if (contract) return <Workspace key={contract} id={contract} />;
  if (/^\/app\/?$/.test(pathname)) return <Library />;
  return (
    <main className="plain">
      <h1>There is nothing here</h1>
      <Link className="btn btn-main" to="/app">
        Go to my contracts
      </Link>
    </main>
  );
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <App />
  </StrictMode>,
);
