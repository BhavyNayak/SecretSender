import { useEffect, useState } from "react";
import { api } from "../services/api";

type State = "checking" | "up" | "down";

export default function HealthIndicator() {
  const [state, setState] = useState<State>("checking");

  useEffect(() => {
    let alive = true;
    api
      .health()
      .then((h) => alive && setState(h.status === "ok" ? "up" : "down"))
      .catch(() => alive && setState("down"));
    return () => {
      alive = false;
    };
  }, []);

  const label = { checking: "Checking...", up: "Backend online", down: "Backend unreachable" }[state];
  return (
    <span className="health">
      <span className={`dot ${state}`} /> {label}
    </span>
  );
}
