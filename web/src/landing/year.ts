/** The year of the sample lease, a square for each day. The four dates that matter are listed below it. */
const KEYS = ["2027-02-01", "2027-02-08", "2027-12-02", "2028-01-31"];
export const NOTICE = KEYS[2]!;

export function year(into: HTMLElement) {
  const days: HTMLElement[] = [];
  for (let m = 1; m <= 12; m++) {
    const month = new Date(Date.UTC(2027, m, 1));
    const label = document.createElement("span");
    label.textContent = month.toLocaleDateString("en-GB", { month: "short", timeZone: "UTC" });
    into.append(label);
    for (const day = new Date(month); day.getUTCMonth() === month.getUTCMonth(); day.setUTCDate(day.getUTCDate() + 1)) {
      const box = document.createElement("i");
      const name = day.toISOString().slice(0, 10);
      if (day.getUTCDay() % 6 === 0) box.className = "weekend";
      if (KEYS.includes(name)) {
        box.className = name === NOTICE ? "key notice" : "key";
        box.textContent = `${day.getUTCDate()}`;
      }
      if (name < NOTICE) days.push(box);
      into.append(box);
    }
  }
  return days; // the days you have to decide
}
