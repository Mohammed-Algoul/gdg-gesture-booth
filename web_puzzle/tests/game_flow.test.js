/**
 * State-machine tests for the start flow, running the REAL Game class in Node
 * with a no-op canvas, a fake face detector, simulated hand landmarks and a
 * simulated clock.
 */
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { syntheticHand } from './synthetic.js';

// ---- minimal fake DOM / canvas (drawing calls are no-ops) -------------------
function fakeCtx() {
  return new Proxy({}, {
    get(target, key) {
      if (key in target) return target[key];
      if (key === 'measureText') return (s) => ({ width: String(s).length * 10, actualBoundingBoxAscent: 10, actualBoundingBoxDescent: 3 });
      if (key === 'getImageData') return (x, y, w, h) => ({ data: new Uint8ClampedArray(w * h * 4), width: w, height: h });
      if (key === 'createConicGradient' || key === 'createLinearGradient') return () => ({ addColorStop() {} });
      return () => {};
    },
    set(target, key, value) { target[key] = value; return true; },
  });
}
function fakeCanvas(w = 1, h = 1) {
  const ctx = fakeCtx();
  return { width: w, height: h, getContext: () => ctx, toBlob: (cb) => cb({ size: 123 }) };
}
globalThis.document = { createElement: () => fakeCanvas() };

const { Game, State } = await import('../src/game.js');
const { CONFIG, T } = await import('../src/config.js');
const { makeRng } = await import('../src/puzzle.js');

const DT = 1000 / 30;
const VIDEO = { videoWidth: 1280, videoHeight: 720 };
const FACE = { x: 0.42, y: 0.2, w: 0.16, h: 0.3, score: 0.95 };

function setup({ face = true, initialGrid = null, withHand = true } = {}) {
  const saved = [];
  const grids = [];
  const faceDet = { box: FACE, detect() { return this.box ? [this.box] : []; } };
  const g = new Game({
    canvas: fakeCanvas(1280, 720), cfg: CONFIG,
    face: face ? faceDet : null,
    hand: withHand ? { detect: () => null } : null,
    overlay: { compose: () => fakeCanvas(1080, 1080) },
    header: { pillBottom: 110, border: 16 },
    rng: makeRng(5), nowDate: () => new Date(2026, 11, 24, 18, 5, 9),
    save: (blob, name) => saved.push(name),
    initialGrid, onGridChange: (n) => grids.push(n),
  });
  let t = 100000;
  const run = (seconds) => { for (let i = 0; i < Math.max(1, Math.round(seconds * 1000 / DT)); i++) { t += DT; g.step(VIDEO, t); } };
  const centre = (r) => ({ x: r.x + r.w / 2, y: r.y + r.h / 2 });
  const click = (p) => { g.onPointer('down', p.x, p.y); run(DT / 1000); g.onPointer('up', p.x, p.y); run(DT / 1000); };
  const hand = (p, ratio, seconds) => { g.handOverridePx = p ? syntheticHand(p.x, p.y, 110, ratio) : null; run(seconds); };
  return { g, faceDet, saved, grids, run, centre, click, hand };
}

function solveWithMouse(s) {
  const { g, run, click } = s;
  g.mouseMode = true;
  while (g.state === State.PLAY) {
    const o = g.puzzle.order;
    const dst = o.findIndex((tile, i) => tile !== i);
    const src = o.indexOf(dst);
    const c = (pos) => { const cell = g.board.w / g.puzzle.n; return { x: g.board.x + (pos % g.puzzle.n + 0.5) * cell, y: g.board.y + (Math.floor(pos / g.puzzle.n) + 0.5) * cell }; };
    g.onPointer('down', c(src).x, c(src).y); run(0.04);
    g.onPointer('up', c(dst).x, c(dst).y); run(0.04);
  }
  g.mouseMode = false;
  run(CONFIG.winAnimationSeconds + 0.1);
  assert.equal(g.state, State.CONSENT);
}

test('never starts automatically, even with a steady face in view', () => {
  const s = setup();
  s.run(10);
  assert.equal(s.g.state, State.ATTRACT);
});

test('Space starts the countdown; capture after 3 s gives a puzzle of the selected size', () => {
  const s = setup();
  s.run(0.5);
  s.g.handleKey(' ');
  assert.equal(s.g.state, State.COUNTDOWN);
  s.run(CONFIG.countdownSeconds - 0.3);
  assert.equal(s.g.state, State.COUNTDOWN);
  s.run(0.5);
  assert.equal(s.g.state, State.PLAY);
  assert.equal(s.g.puzzle.n, 3);
});

test('mouse click on "ابدأ" starts, also in hand mode', () => {
  const s = setup();
  assert.equal(s.g.mouseMode, false);
  s.run(0.2);
  s.click(s.centre(s.g.startButtons().start));
  assert.equal(s.g.state, State.COUNTDOWN);
});

test('pinch-hold on "ابدأ": needs ~1 s, and the hand must be seen open first', () => {
  const s = setup();
  const start = s.centre(s.g.startButtons().start);
  s.hand(start, 0.08, 2);                       // hand appears already pinched: not armed
  assert.equal(s.g.state, State.ATTRACT);
  s.hand(start, 0.85, 0.3);                     // open hand over the button: armed, nothing happens
  assert.equal(s.g.state, State.ATTRACT);
  s.hand(start, 0.08, CONFIG.buttonHoldSeconds * 0.6);
  assert.equal(s.g.state, State.ATTRACT);       // not long enough yet
  assert.ok(s.g.holdProgress('start', s.g.now) > 0.3);
  s.hand(start, 0.08, CONFIG.buttonHoldSeconds * 0.6);
  assert.equal(s.g.state, State.COUNTDOWN);
});

test('pinch moving off the button cancels the hold', () => {
  const s = setup();
  const start = s.centre(s.g.startButtons().start);
  s.hand(start, 0.85, 0.3);
  s.hand(start, 0.08, 0.7);
  s.hand({ x: 50, y: 300 }, 0.08, 0.1);         // slipped off
  s.hand(start, 0.08, 0.7);                     // back on: the timer restarted
  assert.equal(s.g.state, State.ATTRACT);
});

test('grid picker: keys 2-5, click, pinch-hold; choice is reported for remembering', () => {
  const s = setup();
  s.run(0.1);
  s.g.handleKey('4');
  assert.equal(s.g.gridSize, 4);
  s.g.handleKey('6');                           // not offered
  assert.equal(s.g.gridSize, 4);
  s.click(s.centre(s.g.startButtons().g2));
  assert.equal(s.g.gridSize, 2);
  const g5 = s.centre(s.g.startButtons().g5);
  s.hand(g5, 0.85, 0.3);
  s.hand(g5, 0.08, CONFIG.buttonHoldSeconds + 0.2);
  assert.equal(s.g.gridSize, 5);
  assert.equal(s.g.state, State.ATTRACT);       // choosing a size never starts the round
  assert.deepEqual(s.grids, [4, 2, 5]);
  s.g.handleKey(' ');
  s.run(CONFIG.countdownSeconds + 0.2);
  assert.equal(s.g.puzzle.n, 5);
});

test('RTL picker order: 2x2 is the right-most button', () => {
  const b = setup().g.startButtons();
  assert.ok(b.g2.x > b.g3.x && b.g3.x > b.g4.x && b.g4.x > b.g5.x);
});

test('remembered grid size is used; invalid values fall back to the default', () => {
  assert.equal(setup({ initialGrid: 4 }).g.gridSize, 4);
  assert.equal(setup({ initialGrid: 9 }).g.gridSize, 3);
  assert.equal(setup({ initialGrid: NaN }).g.gridSize, 3);
});

test('no face at capture time -> message, back to the start screen, nothing captured', () => {
  const s = setup();
  s.faceDet.box = null;
  s.g.handleKey(' ');
  s.run(CONFIG.countdownSeconds + 0.3);
  assert.equal(s.g.state, State.ATTRACT);
  assert.equal(s.g.puzzle, null);
  assert.equal(s.g.toast.text, T.noFace);
  s.run(5);
  assert.equal(s.g.state, State.ATTRACT);       // and it waits there
});

test('face seen early in the countdown but gone at the end -> no capture', () => {
  const s = setup();
  s.g.handleKey(' ');
  s.run(1.0);
  s.faceDet.box = null;                         // player walked away
  s.run(CONFIG.countdownSeconds);
  assert.equal(s.g.state, State.ATTRACT);
  assert.equal(s.g.toast.text, T.noFace);
});

test('face appearing late in the countdown is fine', () => {
  const s = setup();
  s.faceDet.box = null;
  s.g.handleKey(' ');
  s.run(CONFIG.countdownSeconds - 0.4);
  s.faceDet.box = FACE;
  s.run(0.6);
  assert.equal(s.g.state, State.PLAY);
});

test('round ends with YES -> one download, then the start screen waits', () => {
  const s = setup();
  s.g.handleKey(' ');
  s.run(CONFIG.countdownSeconds + 0.2);
  solveWithMouse(s);
  s.g.handleKey('y');
  assert.deepEqual(s.saved, ['GDG_FacePuzzle_20261224_180509.png']);
  assert.equal(s.g.state, State.ATTRACT);
  s.run(10);                                    // face still in view: no new round
  assert.equal(s.g.state, State.ATTRACT);
});

test('round ends with NO -> nothing saved, back to the start screen', () => {
  const s = setup();
  s.g.handleKey(' ');
  s.run(CONFIG.countdownSeconds + 0.2);
  solveWithMouse(s);
  s.g.handleKey('n');
  assert.deepEqual(s.saved, []);
  assert.equal(s.g.state, State.ATTRACT);
});

test('pinch-hold YES on consent, then a still-held pinch does not press "ابدأ"', () => {
  const s = setup();
  s.g.handleKey(' ');
  s.run(CONFIG.countdownSeconds + 0.2);
  solveWithMouse(s);
  const yes = s.centre(s.g.consentButtons().yes);
  s.hand(yes, 0.85, 0.3);
  s.hand(yes, 0.08, CONFIG.buttonHoldSeconds + 0.2);
  assert.equal(s.saved.length, 1);
  assert.equal(s.g.state, State.ATTRACT);
  s.hand(s.centre(s.g.startButtons().start), 0.08, 3);   // same pinch, still closed
  assert.equal(s.g.state, State.ATTRACT);
});

test('no face model: start still works and captures the centre of the image', () => {
  const s = setup({ face: false });
  s.g.handleKey(' ');
  s.run(CONFIG.countdownSeconds + 0.2);
  assert.equal(s.g.state, State.PLAY);
});

test('timeout on consent saves nothing and returns to the start screen', () => {
  const s = setup();
  s.g.handleKey(' ');
  s.run(CONFIG.countdownSeconds + 0.2);
  solveWithMouse(s);
  s.run(CONFIG.consentTimeoutSeconds + 0.5);
  assert.equal(s.g.state, State.ATTRACT);
  assert.deepEqual(s.saved, []);
});
