import { test } from 'node:test';
import assert from 'node:assert/strict';
import { coverRect, findWindow, freeSpot, headerMetrics } from '../src/frame.js';
import { DragController, cropSquare, fileStamp } from '../src/game.js';
import { Puzzle, makeRng } from '../src/puzzle.js';
import { EventType } from '../src/gestures.js';

function alphaMap(w, h, fill, holes) {
  const a = new Uint8Array(w * h).fill(fill);
  for (const [x0, y0, x1, y1, v] of holes) for (let y = y0; y < y1; y++) for (let x = x0; x < x1; x++) a[y * w + x] = v;
  return a;
}

test('findWindow: region containing the centre, ignoring specks and outer corners', () => {
  const a = alphaMap(300, 450, 255, [[25, 50, 275, 300, 0], [0, 0, 5, 5, 0], [280, 400, 290, 410, 0]]);
  assert.deepEqual(findWindow(a, 300, 450), { x: 25, y: 50, w: 250, h: 250 });
});

test('findWindow: off-centre window -> largest region; opaque -> null', () => {
  const a = alphaMap(200, 200, 255, [[10, 10, 60, 60, 0], [120, 120, 190, 190, 0]]);
  assert.deepEqual(findWindow(a, 200, 200), { x: 120, y: 120, w: 70, h: 70 });
  assert.equal(findWindow(alphaMap(50, 50, 255, []), 50, 50), null);
});

test('freeSpot avoids opaque artwork and prefers the bottom', () => {
  // window 0..200 x 0..200, opaque footer band in rows 150..200
  const a = alphaMap(200, 200, 0, [[0, 150, 200, 200, 255]]);
  const p = freeSpot(a, 200, { x: 0, y: 0, w: 200, h: 200 }, 80, 20);
  assert.ok(p.y + 10 <= 150 && p.y > 100, `y=${p.y}`);
  assert.equal(p.x, 100);
});

test('coverRect keeps aspect ratio and centre-crops', () => {
  assert.deepEqual(coverRect(480, 480, 300, 150), { sx: 0, sy: 120, sw: 480, sh: 240 });
  assert.deepEqual(coverRect(400, 200, 100, 100), { sx: 100, sy: 0, sw: 200, sh: 200 });
});

test('headerMetrics matches the Python frame_style values', () => {
  assert.deepEqual(headerMetrics(1080, 1080), { border: 24, radius: 54, pillH: 124, pillTop: 38, pillBottom: 162 });
});

test('cropSquare: 40% margin, clamped inside the frame', () => {
  assert.equal(cropSquare(640, 480, { x: 270, y: 190, w: 100, h: 100 }, 0.4).side, 180);
  assert.deepEqual(cropSquare(640, 480, { x: 0, y: 0, w: 100, h: 100 }, 0.4), { x: 0, y: 0, side: 180 });
  assert.equal(cropSquare(640, 480, { x: 100, y: 0, w: 400, h: 400 }, 0.4).side, 480);
});

test('fileStamp format', () => {
  assert.equal(fileStamp(new Date(2026, 0, 2, 3, 4, 5)), 'GDG_FacePuzzle_20260102_030405.png');
});

test('DragController cancel cases and a real swap', () => {
  const p = new Puzzle(3, makeRng(0));
  const board = { x: 0, y: 0, w: 90, h: 90 };
  const d = new DragController();
  const order = [...p.order];
  d.update(p, board, EventType.GRAB, { x: 5, y: 5 });
  assert.equal(d.update(p, board, EventType.RELEASE, { x: 200, y: 200 }), false);   // outside
  d.update(p, board, EventType.GRAB, { x: 5, y: 5 });
  assert.equal(d.update(p, board, EventType.RELEASE, { x: 6, y: 6 }), false);       // same tile
  assert.deepEqual(p.order, order);
  d.update(p, board, EventType.GRAB, { x: 5, y: 5 });
  assert.equal(d.update(p, board, EventType.RELEASE, { x: 85, y: 85 }), true);
  assert.equal(p.order[0], order[8]);
  assert.equal(p.moves, 1);
});

test('squareCrop: centred for landscape, top-aligned for portrait', async () => {
  const { squareCrop } = await import('../src/util.js');
  assert.deepEqual(squareCrop(1280, 720), { x: 280, y: 0, side: 720 });
  assert.deepEqual(squareCrop(640, 800), { x: 0, y: 0, side: 640 });
});

test('Arabic plural for moves', async () => {
  const { arMoves } = await import('../src/config.js');
  assert.equal(arMoves(1), 'حركة واحدة');
  assert.equal(arMoves(2), 'حركتان');
  assert.equal(arMoves(8), '8 حركات');
  assert.equal(arMoves(12), '12 حركة');
  assert.equal(arMoves(103), '103 حركات');
});
