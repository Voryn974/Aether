// Calendar dates are local civil days, never midnight UTC instants.
const pad = (value) => String(value).padStart(2, "0");
export function iso(d) {
  return String(d.getFullYear()).padStart(4, "0") + "-" + pad(d.getMonth() + 1) + "-" + pad(d.getDate());
}
export const today = () => iso(new Date());
export const dateOf = (day) => new Date(day + "T12:00:00");
export function validDay(day) {
  return (
    typeof day === "string" &&
    /^\d{4}-\d{2}-\d{2}$/.test(day) &&
    day >= "0100-01-01" &&
    day <= "9998-12-31" &&
    iso(dateOf(day)) === day
  );
}
export function shift(day, n) {
  const d = dateOf(day);
  d.setDate(d.getDate() + n);
  return iso(d);
}
export const monday = (day) => shift(day, -((dateOf(day).getDay() + 6) % 7));
export function nextMonth(day, n) {
  const d = dateOf(day);
  const num = d.getDate();
  d.setDate(1);
  d.setMonth(d.getMonth() + n);
  const end = new Date(d);
  end.setMonth(end.getMonth() + 1, 0);
  d.setDate(Math.min(num, end.getDate()));
  return iso(d);
}
export function pretty(day, options = { weekday: "short", month: "short", day: "numeric" }) {
  return dateOf(day).toLocaleDateString("en-US", options);
}
export function clock(time) {
  if (!time) return "All day";
  const [h, m] = time.split(":").map(Number);
  return (h % 12 || 12) + ":" + pad(m) + (h < 12 ? " AM" : " PM");
}
// Minutes before an event, matching LEADS in reminders.py.
export const reminderLeads = [0, 5, 10, 15, 30, 60, 120, 1440];
// Subtract on the wall clock, as the desktop does, so a daylight saving change
// between the reminder and the event cannot shift it by an hour.
export function dueAt({ day, time }, lead) {
  const at = new Date(day + "T" + time + ":00Z");
  at.setUTCMinutes(at.getUTCMinutes() - lead);
  return at.toISOString().slice(0, 16);
}
export function wallClock(now = new Date()) {
  return new Date(now - now.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
}
export const slots = ["breakfast", "lunch", "dinner", "snack"];
export const capitalize = (str) => str[0].toUpperCase() + str.slice(1);
export const round = (n) => Math.round(n * 10) / 10;
export const toMl = (n, unit) => Math.round(n * (unit === "oz" ? 29.5735295625 : 1));
export function amount(ml, unit) {
  if (unit === "ml") return ml;
  const oz = ml / 29.5735295625;
  return ml < 3 ? Math.round(oz * 100) / 100 : round(oz);
}
// Each drink is stored as whole milliliters. Sum the amounts readers see in
// their chosen unit so four 16 fl oz entries reach the 64 fl oz daily goal.
export function waterSummary(drinks, { unit, water }) {
  const sum = drinks.reduce((n, drink) => n + amount(drink.ml, unit), 0);
  const logged = Math.round(sum * 100) / 100;
  const goal = amount(water, unit);
  return { logged, goal, ratio: logged / goal };
}
