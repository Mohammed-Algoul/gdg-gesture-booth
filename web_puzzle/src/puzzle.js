/**
 * Pure puzzle logic (no DOM) — a port of face_puzzle/puzzle.py.
 *
 *   tile id  : which piece of the original picture (0 = top-left piece)
 *   position : a slot on the board, row by row (0 = top-left slot)
 *   order    : order[position] = tile id in that slot; solved when order[i] === i
 */

export function isSolved(order) {
  return order.every((tile, pos) => tile === pos);
}

/** Simple seedable PRNG (mulberry32) so tests and demos are reproducible. */
export function makeRng(seed = Date.now()) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

/**
 * Random permutation of 0..nTiles-1 that is guaranteed NOT solved.
 * Every permutation is solvable here because the player swaps any two tiles
 * (unlike a sliding 15-puzzle, there is no parity rule).
 */
export function shuffleOrder(nTiles, rng = Math.random) {
  if (nTiles < 2) throw new RangeError('need at least 2 tiles to shuffle');
  const order = Array.from({ length: nTiles }, (_, i) => i);
  while (isSolved(order)) {
    for (let i = order.length - 1; i > 0; i--) {          // Fisher–Yates
      const j = Math.floor(rng() * (i + 1));
      [order[i], order[j]] = [order[j], order[i]];
    }
  }
  return order;
}

/** New order with positions a and b exchanged (input untouched). */
export function swap(order, a, b) {
  const out = order.slice();
  [out[a], out[b]] = [out[b], out[a]];
  return out;
}

/** Board position under (x, y), or null if outside. Board = square at (bx, by) of size `size`. */
export function tileIndexFromPoint(x, y, bx, by, size, n) {
  const lx = x - bx;
  const ly = y - by;
  if (!(lx >= 0 && lx < size && ly >= 0 && ly < size)) return null;
  const cell = size / n;
  const col = Math.min(Math.floor(lx / cell), n - 1);
  const row = Math.min(Math.floor(ly / cell), n - 1);
  return row * n + col;
}

export class Puzzle {
  constructor(n = 3, rng = Math.random) {
    this.n = n;
    this.order = shuffleOrder(n * n, rng);
    this.moves = 0;
  }

  /** Swap two board positions. Returns true if a real move happened. */
  swapPositions(a, b) {
    if (a === b) return false;
    this.order = swap(this.order, a, b);
    this.moves += 1;
    return true;
  }

  correctCount() {
    return this.order.reduce((acc, tile, pos) => acc + (tile === pos ? 1 : 0), 0);
  }

  isSolved() {
    return isSolved(this.order);
  }
}
