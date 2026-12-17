import { Link } from "react-router-dom";
import HealthIndicator from "../components/HealthIndicator";
import { googleConnectUrl } from "../services/api";

export default function Dashboard() {
  return (
    <>
      <h1>Dashboard</h1>
      <p className="muted">Personal Email and Telegram relay.</p>
      <section className="card">
        <h2>Backend</h2>
        <HealthIndicator />
      </section>
      <section className="card">
        <h2>Gmail</h2>
        <p className="muted">Authorize access to your Gmail account.</p>
        <a className="button" href={googleConnectUrl}>Connect Gmail</a>
      </section>
      <section className="card">
        <h2>Conversations</h2>
        <Link to="/conversations">View all conversations</Link>
      </section>
    </>
  );
}
