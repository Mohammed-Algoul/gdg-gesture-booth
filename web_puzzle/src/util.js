/** Tiny dependency-free helpers (importable from Node tests). */

export function sizeOf(source) {
  return {
    width: source.videoWidth || source.naturalWidth || source.width,
    height: source.videoHeight || source.naturalHeight || source.height,
  };
}

/** Square region where we look for faces: centred for landscape, top-aligned for portrait. */
export function squareCrop(W, H) {
  const side = Math.min(W, H);
  return { x: Math.round((W - side) / 2), y: 0, side };
}

/** The 21-point hand skeleton (MediaPipe topology). */
export const HAND_CONNECTIONS = [
  [0, 1], [1, 2], [2, 3], [3, 4],
  [0, 5], [5, 6], [6, 7], [7, 8],
  [5, 9], [9, 10], [10, 11], [11, 12],
  [9, 13], [13, 14], [14, 15], [15, 16],
  [13, 17], [17, 18], [18, 19], [19, 20],
  [0, 17],
];
