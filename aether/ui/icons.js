// All symbols are drawn in a common 24-unit coordinate system.
const strokes = {
  trend: "M3 4v16h18M6 14l5-6 4 4 6-7m-5 0h5v5",
  mail: "M2 6q0-2 2-2h16q2 0 2 2v12q0 2-2 2H4q-2 0-2-2ZM3 6l9 7 9-7",
  crystal: "m9 3 7 1 5 8-5 9-9-1-4-6ZM9 3l-1 9 8 9m0-17-3 8-5 0m5 0 8 0",
  graph:
    "M9 12a3 3 0 1 0 6 0 3 3 0 1 0-6 0M2 6a2 2 0 1 0 4 0 2 2 0 1 0-4 0M17 4a2 2 0 1 0 4 0 2 2 0 1 0-4 0M4 20a2 2 0 1 0 4 0 2 2 0 1 0-4 0M18 18a2 2 0 1 0 4 0 2 2 0 1 0-4 0M6 7.5l3.6 2.7M14 9.7l3.7-4.2M10.2 14.5 7.3 18.3M14.4 13.8l4 3",
  link: "M9.5 7.5 7.8 5.8a3.9 3.9 0 0 0-5.5 5.5l5 5a3.9 3.9 0 0 0 5.5 0M14.5 16.5l1.7 1.7a3.9 3.9 0 0 0 5.5-5.5l-5-5a3.9 3.9 0 0 0-5.5 0M8.5 10l7 4",
  expand: "M3 9V3h6m6 0h6v6m0 6v6h-6m-6 0H3v-6",
  scan: "M3 9V5q0-2 2-2h4m6 0h4q2 0 2 2v4m0 6v4q0 2-2 2h-4m-6 0H5q-2 0-2-2v-4M5 12h14M8 8h8m-8 8h8",
  committee:
    "M8 8a3.8 3.8 0 1 1 7.6 0 3.8 3.8 0 1 1-7.6 0ZM5.5 20v-1.4q0-4.8 6.4-4.8t6.5 4.8V20M5.4 5.4A3 3 0 0 0 5.6 11M18 5.4a3 3 0 0 1 0 5.6M4 14q-2.5 1-2.5 4M20 14q2.5 1 2.5 4",
  agents:
    "M9 5a3 3 0 1 0 6 0 3 3 0 1 0-6 0ZM2 18a3 3 0 1 0 6 0 3 3 0 1 0-6 0Zm14 0a3 3 0 1 0 6 0 3 3 0 1 0-6 0ZM5.7 14.9 10.6 8m2.8 0 4.8 7M8 18h8",
  chart: "M3 20h18M5 16v-3m5 3V8m5 8V4m5 12V9",
  barbell: "M2 10v4m20-4v4M4 6h3v12H4zM17 6h3v12h-3zM7 12h10",
  sun: "M7 12a5 5 0 1 0 10 0 5 5 0 1 0-10 0ZM12 1.5V4m0 16v2.5M1.5 12H4m16 0h2.5M4.6 4.6l1.8 1.8m11.2 11.2 1.8 1.8M4.6 19.4l1.8-1.8M17.6 6.4l1.8-1.8",
  calendar:
    "M6 5h12q3 0 3 3v10q0 3-3 3H6q-3 0-3-3V8q0-3 3-3ZM8 3v4m8-4v4M3 10h18M8 14h.2m3.8 0h.2m3.8 0h.2M8 17.5h.2m3.8 0h.2",
  utensils: "M3.5 3v6q0 3 3.5 3t3.5-3V3M7 3v18M19 21V3q-5 2-5 10h5",
  bowl: "M2 11h20q-1 7-8 8v1H9v-1q-6-1-7-8ZM6 11q-2-4 3-4 3 0 4 4M12 8q1-6 8-5 1 6-4 8M12 11l4-4",
  habit: "M21 12a9 9 0 1 1-8-9M8 11.6l3.1 3.1 9-10",
  focus:
    "M12 2.6v3M12 18.4v3M2.6 12h3M18.4 12h3M4 12a8 8 0 1 1 16 0 8 8 0 1 1-16 0Zm5 0a3 3 0 1 1 6 0 3 3 0 1 1-6 0Z",
  drop: "M12 2C10 5.6 5 10 5 14a7 7 0 0 0 14 0c0-4-5-8.4-7-12ZM8.3 14.4q.4 2.7 3 3",
  palette:
    "M13 2.7A9.4 9.4 0 1 0 12 21c2.3-.1 2.8-1.6 1.9-3.3-1.1-2.2.3-3.8 2.6-3.4 3.4.5 5.3-1.3 4.7-4.6-.8-4.1-4.1-6.8-8.2-7ZM7.3 13h.2m.9-4.3h.2m3.7-2h.2m3.5 2h.2",
  left: "M15 6l-6 6 6 6",
  edit: "M4 15 16.8 2.7l4.5 4.5L9 20l-6 1 1-6Zm10-10 5 5",
  pause: "M8 5v14M16 5v14",
  minus: "M5 12h14",
  undo: "M4 5v6h6M4 11q2-6 8.5-6a7.5 7.5 0 1 1-6 12",
  flame: "M13 2q1 6-4 9Q7 10 7 8C1 14 5 22 12 22s11-8 5-14q0 3-2 4 2-7-2-10Z",
  basket: "M2 9h20l-3 11H5L2 9Zm5 0 4-6m6 6-4-6M8 13l1 4m3-4v4m4-4-1 4",
  heart: "M12 20.7 4 13C-2 7 6 0 12 6.6 18 0 26 7 20 13l-8 7.7Z",
  book: "M12 6q-5-3-10-1v14q5-2 10 1 5-3 10-1V5q-5-2-10 1Zm0 0v14",
  plus: "M12 5v14M5 12h14",
  close: "m6 6 12 12M6 18 18 6",
  menu: "M4 6h16M4 12h16M4 18h16",
  side: "M5 4h14q2 0 2 2v12q0 2-2 2H5q-2 0-2-2V6q0-2 2-2ZM9 4v16",
  chat: "M21 11.3a8.6 8.6 0 0 1-9 8.6 10 10 0 0 1-4.3-1L3 20.5l1.3-4.7A8 8 0 0 1 3 11.3a9 8.6 0 0 1 18 0Z",
  bubble: "M3 9q0-5 5-5h8q5 0 5 5v4q0 5-5 5H9l-5 3v-5q-1-1-1-3ZM8 9h8M8 13h5",
  sparkle: "M10 3Q11.2 11 18 12q-7 1-8 9-1.1-8-8-9 7-1 8-9ZM19 2v6m-3-3h6m-3 11v4m-2-2h4",
  shapes: "M12 2.5 7.8 10h8.4L12 2.5ZM3 13h7.5v7.5H3ZM21.5 16.8a4 4 0 1 1-8 0 4 4 0 0 1 8 0Z",
  image:
    "M6 3.5h12q3 0 3 3v11q0 3-3 3H6q-3 0-3-3v-11q0-3 3-3ZM4 18l5.8-5.7 3.4 3.3 3.2-3 4.6 4.6M15 8.3a1.4 1.4 0 1 1-2.8 0 1.4 1.4 0 1 1 2.8 0Z",
  cube: "M12 2.2 21 7v10l-9 4.8L3 17V7L12 2.2ZM3 7l9 5 9-5M12 12v9.8M7.5 4.6l9 5",
  lock: "M6 10h12q2 0 2 2v7q0 2-2 2H6q-2 0-2-2v-7q0-2 2-2ZM7 10V8a5 5 0 1 1 10 0v2M12 14v3",
  shield: "M12 2.5Q16 5 20 5.8V11q0 7-8 10.5Q4 18 4 11V5.8Q8 5 12 2.5Zm-3.7 9.3 2.5 2.5 5-5",
  wave: "M3 10v4m4.5-9v14M12 2v20m4.5-15v10M21 9v6",
  send: "M12 20V4M5 11l7-7 7 7",
  down: "m6 9 6 6 6-6",
  right: "m9 6 6 6-6 6",
  back: "M20 12H4m7-7-7 7 7 7",
  download: "M12 3v12m-5-5 5 5 5-5M4 16v3q0 2 2 2h12q2 0 2-2v-3",
  refresh: "M20.5 9A8.8 8.8 0 1 0 20 16M20.5 4v5h-5",
  cloud: "M7 18.5a5 5 0 0 1-1-9.9 6.5 6.5 0 0 1 12.5 1.5A4.2 4.2 0 0 1 18 18.5Z",
  chip: "M7 5h10q2 0 2 2v10q0 2-2 2H7q-2 0-2-2V7q0-2 2-2ZM9 9h6v6H9ZM9 2v3m6-3v3M9 19v3m6-3v3M2 9h3m-3 6h3m14-6h3m-3 6h3",
  compare:
    "M5 4h3q2 0 2 2v12q0 2-2 2H5q-2 0-2-2V6q0-2 2-2ZM16 4h3q2 0 2 2v12q0 2-2 2h-3q-2 0-2-2V6q0-2 2-2Z",
  check: "m4.5 12 5 5 10-10",
  copy: "M9 9h12v12H9zM15 6V3H3v12h3",
  trash: "M3 6h18M6 6l1 15h10l1-15M9 6V3h6v3m-5 4v7m4-7v7",
  file: "M5 3h9l5 5v13H5ZM13 3v6h6M9 13h6m-6 4h4",
  video: "M5 5h10q2 0 2 2v10q0 2-2 2H5q-2 0-2-2V7q0-2 2-2ZM17 10l5-3v10l-5-3",
  audio: "M2 11v2m4-5v8m4-12v16m4-13v10m4-8v6m4-4v2",
  code: "m7 7-5 5 5 5M17 7l5 5-5 5M14 4l-4 16",
  help: "M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0ZM9 9a3 3 0 1 1 5 2.2q-2 1-2 2.8m0 3v.1",
  gear: "M4 9 3 7l3.5-3.5L9 4l1-2h4l1 2 2.5-.5L21 7l-1 2 2 1v4l-2 1 1 2-3.5 3.5L15 20l-1 2h-4l-1-2-2.5.5L3 17l1-2-2-1v-4l2-1ZM16 12a4 4 0 1 1-8 0 4 4 0 1 1 8 0Z",
  sliders:
    "M3 7h4m5 0h9M3 17h9m5 0h4M12 7a2.5 2.5 0 1 1-5 0 2.5 2.5 0 1 1 5 0ZM17 17a2.5 2.5 0 1 1-5 0 2.5 2.5 0 1 1 5 0Z",
  stack: "m2 7 10-5 10 5-10 5-10-5Zm0 5 10 5 10-5M2 17l10 5 10-5",
  key: "M15.5 15a6.5 6.5 0 1 0-6.4-5.3L3 16v5h5v-3h3v-2l1.8-1.6M17 7.1v.2",
  folder: "M3 5h7l2 2h9v12H3ZM3 10h18",
  arrow: "M4 12h16m-7-7 7 7-7 7",
  clip: "m9 13 6-6a2 2 0 0 1 3 3L9 19a4 4 0 0 1-6-6L13 3a6 6 0 0 1 8 8L11 21",
  stop: "M5 5h14v14H5Z",
  search: "M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0Zm-2 5 6 6",
  monitor: "M3 4h18v13H3ZM12 17v4m-4 0h8",
  clock: "M21.5 12a9.5 9.5 0 1 1-19 0 9.5 9.5 0 1 1 19 0ZM12 6v6l4 2",
  play: "M6 4v16l13-8L6 4Z",
  bolt: "M14 2 4 14h7l-1 8 10-12h-7l1-8Z",
};
export function icon(name, size = 18) {
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  for (const [k, v] of Object.entries({
    viewBox: "0 0 24 24",
    width: size,
    height: size,
    fill: "none",
    stroke: "currentColor",
    "stroke-width": 1.7,
    "stroke-linejoin": "round",
    "stroke-linecap": "round",
    "aria-hidden": "true",
  }))
    svg.setAttribute(k, v);
  const line = document.createElementNS(ns, "path");
  line.setAttribute("d", strokes[name]);
  svg.append(line);
  return svg;
}
