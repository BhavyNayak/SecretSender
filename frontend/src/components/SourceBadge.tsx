import type { MessageSource } from "../types";

export default function SourceBadge({ source }: { source: MessageSource }) {
  return <span className={`badge ${source}`}>{source}</span>;
}
