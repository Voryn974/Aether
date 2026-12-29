// The orb is a projected sphere of fine closed ribbons. Render a detailed
// texture once per size, then drift the layers using inexpensive transforms.
export function drawOrb(canvas) {
  let state = 127;
  const rand = () => (state = (Math.imul(state, 1664525) + 1013904223) >>> 0) / 4294967296;
  const tau = Math.PI * 2;
  const size = 930,
    c = size / 2,
    r = 297;
  canvas.width = canvas.height = size;
  const g = canvas.getContext("2d");
  g.translate(c, c);
  g.globalCompositeOperation = "lighter";

  function haze(x, y, rad, colors) {
    const gradient = g.createRadialGradient(x, y, 0, x, y, rad);
    colors.forEach((color, i) => gradient.addColorStop(i / (colors.length - 1), color));
    g.fillStyle = gradient;
    g.fillRect(x - rad, y - rad, rad * 2, rad * 2);
  }
  haze(0, 0, 450, ["#16225a56", "#274b9637", "#5155ff11", "#5649ff00"]);
  haze(-65, -10, 325, ["#2061bf12", "#118eff24", "#286ab300"]);
  haze(-140, -155, 218, ["#00c9fe45", "#007aff00"]);
  haze(147, 99, 236, ["#a557ff50", "#813cff00"]);
  haze(0, 0, r * 1.07, ["#396cff00", "#396cff09", "#4d87ff11", "#4d7fff18", "#4fafff24", "#4d7fff00"]);

  const ink = g.createLinearGradient(-r, -r * 0.55, r, r * 0.6);
  ["#23a8ff", "#5cf8ff", "#5c94ff", "#8664ff", "#dc91ff"].forEach((s, i) => ink.addColorStop(i / 4, s));
  g.strokeStyle = ink;
  g.fillStyle = ink;
  function p(t, s, k) {
    // Nested waves deflect a tilted latitude, then project orthographically.
    const w = Math.sin(3 * t + s * 2 + k) * 0.085 + Math.sin(2 * t - s + k) * 0.14;
    const lat = s + w * Math.cos(s) * 1.3,
      lon = t + 0.48 * s;
    const x = Math.cos(lat) * Math.cos(lon),
      y = Math.sin(lat),
      z = Math.cos(lat) * Math.sin(lon);
    const q = 1 + 0.036 * Math.sin(3 * t + k + s * 4) + 0.027 * Math.sin(5 * t - s * 3 + k);
    return [r * q * (x * 0.91 + y * 0.414), r * q * (y * 0.91 - x * 0.414) * 0.97 + z * r * 0.13, z];
  }
  for (let i = 0; i < 185; i++) {
    const s = (i / 185 - 0.5) * 2.92;
    g.beginPath();
    for (let j = 0; j <= 320; j++) {
      const [x, y, z] = p((tau * j) / 320, s, 0);
      g.lineTo(x, y);
      if (rand() < 0.13) {
        g.globalAlpha = ((0.2 + 0.6 * rand()) * (z + 1.2)) / 2.2;
        const b = 0.8 + rand() * 2.8;
        g.fillRect(x, y, b, b);
      }
    }
    g.lineWidth = 0.85;
    g.globalAlpha = 0.048 + (0.16 * (Math.cos(s * 9) + 1)) / 2;
    g.stroke();
  }

  // Great circles with a braided waist. Uneven spacing concentrates light.
  for (let set = 0; set < 4; set++) {
    for (let i = 0; i < 74; i++) {
      const s = i / 74,
        u = s * s,
        a = set * 1.52;
      g.beginPath();
      for (let j = 0; j <= 260; j++) {
        const t = (j / 260) * tau;
        const rad = r * (0.947 + 0.067 * Math.cos(2 * t + a + u * 3) + 0.042 * Math.sin(3 * t + a));
        let x = rad * Math.cos(t),
          y = rad * Math.sin(t) * (0.34 + 0.59 * u);
        y += r * (0.115 * Math.sin(t * 3 + u * 2 + a) + 0.095 * Math.cos(t + a + u * 4)) * (1 - u);
        const rot = [-0.58, 0.37, -1.05, 0.92][set] + u * 0.21;
        const X = x * Math.cos(rot) - y * Math.sin(rot),
          Y = x * Math.sin(rot) + y * Math.cos(rot);
        g.lineTo(X, Y);
        if (rand() < 0.07) {
          const b = 0.7 + rand() * 2.6;
          g.globalAlpha = rand() * 0.75;
          g.fillRect(X + rand() * 6, Y + rand() * 6, b, b);
        }
      }
      g.lineWidth = i % 13 === 0 ? 1.7 : 0.85;
      g.globalAlpha = i % 13 === 0 ? 0.43 : 0.13;
      g.stroke();
    }
  }
  for (let i = 0; i < 10000; i++) {
    const t = rand() * tau,
      d =
        r *
        (0.95 +
          0.038 * Math.sin(t * 3) +
          0.044 * Math.cos(t * 5) +
          0.11 * (rand() - 0.5) +
          0.37 * rand() ** 7);
    const x = d * Math.cos(t),
      y = d * Math.sin(t);
    g.globalAlpha = rand() * 0.85 * Math.min(1, (1.4 - d / r) * 3.5);
    const b = 0.7 + rand() ** 2 * 3;
    g.fillRect(x, y, b, b);
  }
  g.globalAlpha = 1;
  haze(-217, -171, 62, ["#8eeaff94", "#32bfff32", "#307dff00"]);
  haze(201, 177, 80, ["#dd99ff73", "#8351ff33", "#704fff00"]);
}
