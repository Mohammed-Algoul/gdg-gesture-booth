/**
 * 21 plausible hand landmarks (port of face_puzzle/synthetic.py): the pinch point
 * (midway between thumb tip and index tip) is exactly (cx, cy) and the pinch
 * ratio is exactly `ratio`. Used by the unit tests and the browser test driver.
 */
const BASE = { 0: [0.40, 1.60], 1: [0.05, 1.35], 2: [-0.20, 1.05], 5: [0.05, 0.62],
  9: [0.40, 0.60], 13: [0.62, 0.66], 17: [0.80, 0.78] };
const UP = { 9: [0.42, -0.25], 13: [0.66, -0.12], 17: [0.88, 0.10] };

export function syntheticHand(cx, cy, size = 120, ratio = 0.8) {
  const pts = { ...BASE };
  const chain = (first, base, tip, bend = 0.06) => {
    [1 / 3, 2 / 3, 1].forEach((t, k) => {
      pts[first + k] = t < 1
        ? [base[0] + (tip[0] - base[0]) * t - bend * Math.sin(Math.PI * t), base[1] + (tip[1] - base[1]) * t]
        : tip;
    });
  };
  chain(2, pts[1], [0, ratio / 2], -0.10);          // thumb (2..4)
  pts[2] = BASE[2];
  chain(6, pts[5], [0, -ratio / 2]);                // index (6..8)
  for (const [id, tip] of Object.entries(UP)) chain(Number(id) + 1, pts[id], tip, 0);
  return Array.from({ length: 21 }, (_, i) => ({ x: cx + pts[i][0] * size, y: cy + pts[i][1] * size }));
}
