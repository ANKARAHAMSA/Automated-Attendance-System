import type { Status } from "../api";
import { statusWord } from "../format";

/**
 * The register mark. Half filled: they have arrived. Filled: the day is complete. Late, absent and
 * excused each have their own shape as well as their own colour.
 */
export function Mark({
  status,
  left = false,
  size = 18,
  title,
}: {
  status: Status;
  left?: boolean;
  size?: number;
  title?: string;
}) {
  const here = status === "present" || status === "late";
  return (
    <svg
      className={`mark mark-${status || "none"}`}
      width={size}
      height={size}
      viewBox="0 0 18 18"
      role="img"
      aria-label={title ?? (here && left ? `${statusWord[status]}, left` : statusWord[status])}
    >
      {here && (
        <>
          <rect className="frame" x="1.5" y="1.5" width="15" height="15" rx="3" />
          <path
            className="fill"
            d={
              left
                ? "M4.5 1h9A3.5 3.5 0 0 1 17 4.500v9a3.5 3.5 0 0 1-3.5 3.500h-9A3.5 3.5 0 0 1 1 13.500v-9A3.5 3.5 0 0 1 4.5 1z"
                : "M1 4.500v9A3.5 3.5 0 0 0 4.5 17h9a3.5 3.5 0 0 0 2.5-1L2 2a3.5 3.5 0 0 0-1 2.500z"
            }
          />
          {status === "late" && (
            <circle className={left ? "dot on-fill" : "dot"} cx="12.2" cy="5.8" r="2" />
          )}
        </>
      )}
      {status === "absent" && <circle className="ring" cx="9" cy="9" r="6.2" />}
      {status === "excused" && <path className="bar" d="M3 9h12" />}
      {status === "waiting" && (
        <rect className="empty" x="1.5" y="1.5" width="15" height="15" rx="3" />
      )}
      {status === "off" && <circle className="off" cx="9" cy="9" r="1.3" />}
    </svg>
  );
}

export function MarkKey({ statuses }: { statuses: [Status, string, boolean?][] }) {
  return (
    <ul className="key" aria-label="What the marks mean">
      {statuses.map(([status, label, left]) => (
        <li key={label}>
          <Mark status={status} left={left} size={14} /> {label}
        </li>
      ))}
    </ul>
  );
}
