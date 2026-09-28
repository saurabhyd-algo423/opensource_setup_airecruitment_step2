/**
 * deviceChecker.js
 * ================
 * Device availability and exclusive lock detection for camera and microphone.
 * Ported directly from commit 2e0e553.
 */

/**
 * Checks and acquires a media stream for the requested device type ('camera' or 'microphone').
 * Categorizes errors to distinguish:
 * - Exclusive lock / device in use by another app (NotReadableError, TrackStartError, AbortError)
 * - Permission denied (NotAllowedError, PermissionDeniedError, SecurityError)
 * - Device not found (NotFoundError, DevicesNotFoundError)
 * - Hardware constraints (OverconstrainedError, ConstraintNotSatisfiedError)
 *
 * @param {'camera'|'microphone'|'video'|'audio'} deviceType
 * @param {MediaStreamConstraints|null} [customConstraints=null]
 * @returns {Promise<{
 *   ok: boolean,
 *   stream: MediaStream|null,
 *   errorType: 'IN_USE'|'PERMISSION_DENIED'|'NOT_FOUND'|'OVERCONSTRAINED'|'UNSUPPORTED'|'UNKNOWN'|null,
 *   message: string,
 *   rawError: Error|null,
 *   deviceType: string
 * }>}
 */
export async function checkMediaDeviceAvailability(deviceType, customConstraints = null) {
  const isVideo = deviceType === 'camera' || deviceType === 'video';
  const label = isVideo ? 'camera' : 'microphone';
  const capitalizedLabel = isVideo ? 'Camera' : 'Microphone';

  if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
    return {
      ok: false,
      stream: null,
      errorType: 'UNSUPPORTED',
      message: 'Media device access is not supported by your browser or requires a secure connection (HTTPS or localhost).',
      rawError: new Error('navigator.mediaDevices.getUserMedia not supported'),
      deviceType: label,
    };
  }

  const defaultConstraints = isVideo
    ? { video: { width: { ideal: 1280 }, height: { ideal: 720 }, facingMode: 'user' }, audio: false }
    : { audio: true, video: false };

  const constraints = customConstraints || defaultConstraints;

  try {
    const stream = await navigator.mediaDevices.getUserMedia(constraints);
    return {
      ok: true,
      stream: stream,
      errorType: null,
      message: '',
      rawError: null,
      deviceType: label,
    };
  } catch (err) {
    console.warn(`[checkMediaDeviceAvailability] Failed to acquire ${label}:`, err);

    const errName = err && (err.name || err.constructor?.name || '');
    const errMsg = (err && err.message ? err.message : '').toLowerCase();

    // 1. Device in use by another application (exclusive-lock collision)
    const isInUse =
      errName === 'NotReadableError' ||
      errName === 'TrackStartError' ||
      errName === 'AbortError' ||
      errMsg.includes('could not start') ||
      errMsg.includes('in use') ||
      errMsg.includes('concurrent') ||
      errMsg.includes('busy') ||
      errMsg.includes('track start') ||
      errMsg.includes('allocated');

    // 2. Permission denied by user or browser policy
    const isPermissionDenied =
      errName === 'NotAllowedError' ||
      errName === 'PermissionDeniedError' ||
      errName === 'SecurityError' ||
      errMsg.includes('permission denied') ||
      errMsg.includes('denied by system');

    // 3. Hardware device not found or disconnected
    const isNotFound =
      errName === 'NotFoundError' ||
      errName === 'DevicesNotFoundError' ||
      errMsg.includes('not found') ||
      errMsg.includes('no device') ||
      errMsg.includes('requested device not found');

    // 4. Constraints could not be satisfied
    const isOverconstrained =
      errName === 'OverconstrainedError' ||
      errName === 'ConstraintNotSatisfiedError';

    let errorType = 'UNKNOWN';
    let message = '';

    if (isInUse) {
      errorType = 'IN_USE';
      message = `Your ${label} appears to be in use by another application (e.g., a video call). Please close all other apps using your ${label}, then try again.`;
    } else if (isPermissionDenied) {
      errorType = 'PERMISSION_DENIED';
      message = `${capitalizedLabel} permission was blocked. Please grant ${label} permissions in your browser settings, then try again.`;
    } else if (isNotFound) {
      errorType = 'NOT_FOUND';
      message = `No ${label} was detected. Please connect a ${label} and try again.`;
    } else if (isOverconstrained) {
      errorType = 'OVERCONSTRAINED';
      message = `The requested ${label} settings are not supported by your hardware. Please check your ${label} settings and try again.`;
    } else {
      errorType = 'UNKNOWN';
      message = `Unable to access your ${label}: ${err.message || 'Unknown error'}. Please check your device settings and try again.`;
    }

    return {
      ok: false,
      stream: null,
      errorType,
      message,
      rawError: err,
      deviceType: label,
    };
  }
}
