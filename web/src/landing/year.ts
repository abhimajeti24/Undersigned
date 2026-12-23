/** One year of the sample lease, a dot for each day. The four real dates are listed below it. */
const KEYS = ["2027-02-01", "2027-02-08", "2027-12-02", "2028-01-31"];

export function year(into: HTMLElement) {
  for (let m = 1; m <= 12; m++) {
    const month = new Date(Date.UTC(2027, m, 1));
    const label = document.createElement("span");
    label.textContent = month.toLocaleDateString("en-GB", { month: "short", timeZone: "UTC" });
    label.style.gridColumn = "1"; // a new row for every month
    into.append(label);
    for (const day = new Date(month); day.getUTCMonth() === month.getUTCMonth(); day.setUTCDate(day.getUTCDate() + 1)) {
      const dot = document.createElement("i");
      const name = day.toISOString().slice(0, 10);
      if (KEYS.includes(name)) dot.className = name === "2027-12-02" ? "key notice" : "key";
      dot.style.gridColumn = `${day.getUTCDate() + 1}`;
      into.append(dot);
    }
  }
}
