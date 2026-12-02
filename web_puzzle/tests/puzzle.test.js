import { test } from 'node:test';
import assert from 'node:assert/strict';
import { Puzzle, isSolved, makeRng, shuffleOrder, swap, tileIndexFromPoint } from '../src/puzzle.js';

test('shuffle never returns solved, always a permutation', () => {
  const rng = makeRng(0);
  for (const n of [2, 3, 4, 5, 6]) {
    for (let i = 0; i < (n === 2 ? 2000 : 300); i++) {
      const o = shuffleOrder(n * n, rng);
      assert.ok(!isSolved(o));
      assert.deepEqual([...o].sort((a, b) => a - b), Array.from({ length: n * n }, (_, k) => k));
    }
  }
});

test('two tiles always shuffle to the swap; one tile is rejected', () => {
  for (let s = 0; s < 50; s++) assert.deepEqual(shuffleOrder(2, makeRng(s)), [1, 0]);
  assert.throws(() => shuffleOrder(1), RangeError);
});

test('isSolved and swap', () => {
  assert.ok(isSolved([0, 1, 2, 3]));
  assert.ok(!isSolved([1, 0, 2, 3]));
  const o = [0, 1, 2, 3];
  assert.deepEqual(swap(o, 0, 3), [3, 1, 2, 0]);
  assert.deepEqual(o, [0, 1, 2, 3]);                 // input untouched
});

test('tileIndexFromPoint', () => {
  const cases = [[100, 50, 0], [399, 50, 2], [250, 200, 4], [100, 349, 6], [399.9, 349.9, 8],
    [99.9, 60, null], [400, 60, null], [200, 49, null], [200, 350, null]];
  for (const [x, y, exp] of cases) assert.equal(tileIndexFromPoint(x, y, 100, 50, 300, 3), exp, `${x},${y}`);
  assert.equal(tileIndexFromPoint(99.99, 0, 0, 0, 300, 3), 0);
  assert.equal(tileIndexFromPoint(100, 0, 0, 0, 300, 3), 1);
});

test('Puzzle: same-tile swap is not a move; greedy solve works in <= n*n-1 moves', () => {
  const p = new Puzzle(3, makeRng(1));
  assert.equal(p.swapPositions(2, 2), false);
  assert.equal(p.moves, 0);
  while (!p.isSolved()) {
    const pos = p.order.findIndex((t, i) => t !== i);
    assert.ok(p.swapPositions(pos, p.order.indexOf(pos)));
  }
  assert.equal(p.correctCount(), 9);
  assert.ok(p.moves >= 1 && p.moves <= 8);
});
