import { test } from 'node:test';
import assert from 'node:assert/strict';
import { EMA, EventType, PinchState, PinchTracker, handSize, pinchPoint, pinchRatio } from '../src/gestures.js';
import { syntheticHand } from './synthetic.js';

const OPEN = 0.85;
const CLOSED = 0.08;
const close = (a, b, eps = 1e-6) => assert.ok(Math.abs(a - b) < eps, `${a} != ${b}`);
const tracker = (o = {}) => new PinchTracker({ grabThreshold: 0.28, releaseThreshold: 0.42, grabFrames: 2,
  releaseFrames: 2, lostGraceFrames: 3, smoothingAlpha: 1, ...o });
const feed = (t, ratios, x = 300, y = 200) => ratios.map((r) => t.update(r === null ? null : syntheticHand(x, y, 120, r)).type);

test('synthetic hand geometry', () => {
  const lm = syntheticHand(300, 200, 120, 0.3);
  assert.equal(lm.length, 21);
  close(pinchPoint(lm).x, 300); close(pinchPoint(lm).y, 200);
  close(handSize(lm), 120);
  close(pinchRatio(lm), 0.3);
});

test('ratio is scale invariant', () => {
  close(pinchRatio(syntheticHand(0, 0, 200, 0.5)), pinchRatio(syntheticHand(0, 0, 50, 0.5)));
});

test('grab -> drag -> release with debounce', () => {
  const t = tracker();
  assert.deepEqual(feed(t, [OPEN, OPEN, CLOSED, CLOSED, CLOSED, CLOSED, OPEN, OPEN, OPEN]), [
    'NONE', 'NONE', 'NONE', 'GRAB', 'DRAG', 'DRAG', 'DRAG', 'RELEASE', 'NONE']);
  assert.equal(t.state, PinchState.IDLE);
});

test('RELEASED lasts exactly one update', () => {
  const t = tracker({ grabFrames: 1, releaseFrames: 1 });
  feed(t, [CLOSED]); assert.equal(t.state, PinchState.GRABBING);
  feed(t, [OPEN]); assert.equal(t.state, PinchState.RELEASED);
  feed(t, [OPEN]); assert.equal(t.state, PinchState.IDLE);
});

test('jitter around the grab threshold never grabs', () => {
  const t = tracker();
  const ev = feed(t, Array.from({ length: 40 }, (_, i) => (i % 2 ? 0.29 : 0.27)));
  assert.ok(!ev.includes(EventType.GRAB));
});

test('noise between the thresholds keeps holding (hysteresis)', () => {
  const t = tracker();
  feed(t, [CLOSED, CLOSED]);
  const ev = feed(t, Array(5).fill([0.30, 0.41, 0.33, 0.40, 0.29, 0.415, 0.35]).flat());
  assert.deepEqual([...new Set(ev)], ['DRAG']);
});

test('single spikes above release do not drop; two in a row do', () => {
  const t = tracker();
  feed(t, [CLOSED, CLOSED]);
  assert.ok(!feed(t, [0.5, 0.3, 0.6, 0.35, 0.5, 0.2]).includes('RELEASE'));
  assert.deepEqual(feed(t, [0.5, 0.5]), ['DRAG', 'RELEASE']);
});

test('drag reports the moving cursor', () => {
  const t = tracker();
  feed(t, [CLOSED, CLOSED], 100, 100);
  const e = t.update(syntheticHand(250, 180, 120, CLOSED));
  assert.equal(e.type, 'DRAG');
  close(e.cursor.x, 250); close(e.cursor.y, 180);
});

test('hand lost: grace period then release at the last position', () => {
  const t = tracker();
  feed(t, [CLOSED, CLOSED], 120, 80);
  assert.deepEqual(feed(t, [null, null, null]), ['DRAG', 'DRAG', 'DRAG']);
  const e = t.update(null);
  assert.equal(e.type, 'RELEASE');
  close(e.cursor.x, 120); close(e.cursor.y, 80);
  const t2 = tracker();
  feed(t2, [CLOSED, CLOSED, null, null]);
  assert.deepEqual(feed(t2, [CLOSED]), ['DRAG']);
});

test('EMA smoothing reduces jitter', () => {
  const e = new EMA(0.5);
  assert.deepEqual(e.update({ x: 0, y: 0 }), { x: 0, y: 0 });
  assert.deepEqual(e.update({ x: 100, y: 0 }), { x: 50, y: 0 });
  const t = tracker({ smoothingAlpha: 0.3 });
  const xs = Array.from({ length: 40 }, (_, i) => t.update(syntheticHand(300 + (i % 2 ? 6 : -6), 200, 120, OPEN)).cursor.x);
  const late = xs.slice(20);
  assert.ok(Math.max(...late) - Math.min(...late) < 6);   // raw swing is 12 px
});

test('invalid parameters', () => {
  assert.throws(() => new PinchTracker({ grabThreshold: 0.5, releaseThreshold: 0.4 }), RangeError);
  assert.throws(() => new EMA(0), RangeError);
});
