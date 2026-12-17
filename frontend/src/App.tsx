import { NavLink, Route, Routes } from "react-router-dom";
import Dashboard from "./pages/Dashboard";
import Setup from "./pages/Setup";
import Conversations from "./pages/Conversations";
import ConversationDetail from "./pages/ConversationDetail";

export default function App() {
  return (
    <>
      <header className="topbar">
        <span className="brand">SecretSender</span>
        <nav>
          <NavLink to="/" end>Dashboard</NavLink>
          <NavLink to="/setup">Setup</NavLink>
          <NavLink to="/conversations">Conversations</NavLink>
        </nav>
      </header>
      <main className="container">
        <Routes>
          <Route path="/" element={<Dashboard />} />
          <Route path="/setup" element={<Setup />} />
          <Route path="/conversations" element={<Conversations />} />
          <Route path="/conversations/:id" element={<ConversationDetail />} />
          <Route path="*" element={<p>Page not found.</p>} />
        </Routes>
      </main>
    </>
  );
}
