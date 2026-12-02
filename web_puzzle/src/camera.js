/** Camera access with Arabic error messages (same wording as the photo booth). */
export class CameraError extends Error {
  constructor(code, message) {
    super(message);
    this.name = 'CameraError';
    this.code = code;
  }
}

function explain(err) {
  switch (err?.name) {
    case 'NotAllowedError':
    case 'SecurityError':
      return new CameraError('denied', 'تم رفض إذن الكاميرا. اسمح بالوصول إلى الكاميرا من شريط العنوان ثم أعد المحاولة.');
    case 'NotFoundError':
    case 'OverconstrainedError':
      return new CameraError('not-found', 'لم يتم العثور على كاميرا. تأكد من توصيل الكاميرا.');
    case 'NotReadableError':
    case 'AbortError':
      return new CameraError('busy', 'الكاميرا مستخدمة من تطبيق آخر (Zoom / Teams / OBS…). أغلقه ثم أعد المحاولة.');
    default:
      return new CameraError('unknown', `تعذّر تشغيل الكاميرا: ${err?.message || err}`);
  }
}

export async function startCamera(video) {
  if (!window.isSecureContext || !navigator.mediaDevices?.getUserMedia) {
    throw new CameraError('insecure',
      'الكاميرا تعمل فقط عبر HTTPS أو http://localhost. افتح الصفحة من GitHub Pages أو شغّل python serve.py');
  }
  let stream;
  try {
    // 1280x720 is plenty for a 480px puzzle and keeps MediaPipe fast.
    stream = await navigator.mediaDevices.getUserMedia({
      video: { width: { ideal: 1280 }, height: { ideal: 720 }, frameRate: { ideal: 30 } },
      audio: false,
    });
  } catch (err) {
    throw explain(err);
  }
  video.srcObject = stream;
  video.muted = true;
  video.playsInline = true;
  await new Promise((resolve) => {
    if (video.readyState >= 2 && video.videoWidth) resolve();
    else video.addEventListener('loadeddata', () => resolve(), { once: true });
  });
  await video.play().catch(() => {});
  return stream;
}

export function stopCamera(stream) {
  stream?.getTracks().forEach((t) => t.stop());
}
