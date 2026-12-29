import type { Status } from "./api";

/* The server sends its own local dates and times without a zone. They are shown as written, so a
   laptop in another time zone still reads the clock at the door. */

export const parseDay = (day: string) => {
  const [y, m, d] = day.split("-").map(Number);
  return new Date(y, m - 1, d);
};

export const isoDay = (date: Date) =>
  `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`;

export const addDays = (day: string, count: number) => {
  const date = parseDay(day);
  date.setDate(date.getDate() + count);
  return isoDay(date);
};

export const clock = (moment: string | null) => moment?.slice(11, 16) ?? "";

const long = new Intl.DateTimeFormat("en-GB", { weekday: "long", day: "numeric", month: "long" });
const short = new Intl.DateTimeFormat("en-GB", { day: "numeric", month: "short" });
const month = new Intl.DateTimeFormat("en-GB", { month: "long", year: "numeric" });

export const longDay = (day: string) => long.format(parseDay(day)).replace(",", "");
export const shortDay = (day: string) => short.format(parseDay(day));
export const monthName = (value: string) => month.format(parseDay(`${value}-01`));
export const weekdayInitial = (day: string) => "SMTWTFS"[parseDay(day).getDay()];

export const percent = (rate: number | null) =>
  rate === null ? "–" : `${Math.round(rate * 100)}%`;

export const minutesToClock = (minutes: number) =>
  `${String(Math.floor(minutes / 60)).padStart(2, "0")}:${String(minutes % 60).padStart(2, "0")}`;

export const statusWord: Record<Status, string> = {
  present: "Present",
  late: "Late",
  absent: "Absent",
  excused: "Excused",
  waiting: "Not here yet",
  off: "Day off",
  "": "Not expected",
};

export const count = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;
