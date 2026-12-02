/**
 * All tunable settings (same names/values as the Python version's config.py).
 * Paths are relative to web_puzzle/index.html, so the page works from
 * localhost and from the GitHub Pages sub-path alike.
 */
export const PATHS = Object.freeze({
  wasm: '../vendor/mediapipe/tasks-vision/wasm',          // shared with the photo booth
  handModel: '../models/hand_landmarker.task',             // shared with the photo booth
  faceModel: 'models/blaze_face_short_range.tflite',
  logo: 'assets/gdg_logo.png',
  /** Optional official frame for the saved photo (any transparent PNG, any aspect). */
  framePng: 'assets/gdg_frame.png',
  fontBold: 'assets/fonts/Inter-Bold.otf',
  fontRegular: 'assets/fonts/Inter-Regular.otf',
});

export const CONFIG = Object.freeze({
  // Puzzle
  gridSize: 3,                 // default N x N; the start screen offers GRID_CHOICES
  gridChoices: [2, 3, 4, 5],   // picker buttons + keys 2-5 (the last choice is remembered)
  puzzleSize: 480,             // captured face crop is resized to this (px, square)
  faceMargin: 0.40,            // extra space around the face box on every side

  // Camera / canvas
  mirror: true,
  displayHeight: 720,          // canvas height; width follows the camera aspect

  // Start + capture (nothing starts automatically: the player presses "ابدأ")
  faceMinConfidence: 0.6,
  faceMinSize: 0.18,           // fraction of frame height
  countdownSeconds: 3,
  captureFaceMaxAge: 0.5,      // at capture time a face must have been seen within this many seconds
  buttonHoldSeconds: 1.0,      // pinch-hold on any on-screen button (start, grid size, YES/NO)

  // Hand / pinch (ratio = thumb-index distance / hand size)
  pinchGrabThreshold: 0.28,    // below -> grab
  pinchReleaseThreshold: 0.42, // above -> release (the gap is the hysteresis)
  pinchGrabFrames: 2,
  pinchReleaseFrames: 2,
  handLostGraceFrames: 6,
  smoothingAlpha: 0.45,
  handMinConfidence: 0.5,

  // Win / consent
  winAnimationSeconds: 2.2,
  consentTimeoutSeconds: 30,
  toastSeconds: 2.5,

  // Output
  outputSize: 1080,            // longest side of the saved photo
  showFps: true,
});

export const GOOGLE = Object.freeze({
  blue: '#4285F4', red: '#EA4335', yellow: '#FBBC04', green: '#34A853',
});

export const FRAME_TEXT = Object.freeze({
  title: 'Google Developer Group',
  subtitle: 'On Campus · Al-Aqsa University',
});

/** Arabic counted noun: 1 حركة، 2 حركتان، 3-10 حركات، 11+ حركة. */
export function arMoves(n) {
  if (n === 1) return 'حركة واحدة';
  if (n === 2) return 'حركتان';
  if (n % 100 >= 3 && n % 100 <= 10) return `${n} حركات`;
  return `${n} حركة`;
}

/** Arabic UI strings (the canvas renders them right-to-left). */
export const T = Object.freeze({
  start: 'ابدأ',
  gridTitle: 'حجم اللغز',
  startHintHand: 'اقرص مع التثبيت على «ابدأ» أو اضغط Space',
  startHintMouse: 'انقر «ابدأ» أو اضغط Space',
  gridKeys: 'المفاتيح 2–5 لتغيير الحجم',
  getReady: 'استعد! انظر إلى الكاميرا',
  noFace: 'لم يتم اكتشاف وجه، حاول مرة أخرى',
  noFaceModel: 'نموذج الوجه غير متاح — سيتم التقاط وسط الصورة',
  target: 'الصورة الهدف',
  moves: 'الحركات',
  time: 'الوقت',
  inPlace: 'في مكانها',
  tipsHand: ['اقرص لتمسك القطعة', 'حرّك يدك لسحبها', 'افتح أصابعك لإفلاتها'],
  tipsMouse: ['اسحب القطعة بالماوس', 'وأفلتها فوق قطعة أخرى', 'لتبديلهما'],
  tipsKeys: ['R  إعادة', 'M  وضع الماوس'],
  completed: 'اكتملت!',
  winStats: (t, m) => `${t}  ·  ${arMoves(m)}`,
  photoStats: (t, m) => `الوقت ${t}  ·  ${arMoves(m)}`,
  savePhoto: 'حفظ الصورة؟',
  hintHand: 'اقرص مع التثبيت على نعم / لا',
  hintMouse: 'انقر نعم / لا',
  hintKeys: '(أو اضغط Y / N)',
  yes: 'نعم',
  no: 'لا',
  nothingSaved: 'لن يُحفظ شيء إلا إذا اخترت نعم',
  skipping: (s) => `تخطٍّ خلال ${s} ث`,
  saved: (name) => `تم الحفظ: ${name}`,
  notSaved: 'لم تُحفظ — تم حذف الصورة',
  noAnswer: 'لا إجابة — تم حذف الصورة',
  restarted: 'إعادة البدء',
  mouseOn: 'وضع الماوس مفعّل',
  handOn: 'وضع اليد مفعّل',
  noHandModel: 'نموذج اليد غير متاح — وضع الماوس فقط',
  gridSet: (n) => `حجم اللغز: ${n}×${n}`,
  modeHand: 'يد',
  modeMouse: 'ماوس',
});
