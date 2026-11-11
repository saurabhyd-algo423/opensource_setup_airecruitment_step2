/**
 * Fullscreen entry and non-terminal reporting for tab switches and fullscreen
 * exits. The interview continues regardless of these events.
 */
export function attachTabLockdown(engine) {
  let active = false;
  let listenersAdded = false;
  let awayReported = false;
  let desktopReminder = null;
  const ORIGINAL_TITLE = typeof document !== 'undefined' ? document.title : '';
  const RETURN_MESSAGE =
    'You have exited fullscreen. Please return to fullscreen to continue.';

  function log(message, type = 'info') {
    const prefix = `[Lockdown ${new Date().toLocaleTimeString()}]`;
    if (type === 'error') console.warn(prefix, message);
    else console.log(prefix, message);
  }

  function _lockdownEnterFullscreen() {
    const el = document.documentElement;
    const request = el.requestFullscreen || el.webkitRequestFullscreen || el.msRequestFullscreen;
    if (!request || document.fullscreenElement) return Promise.resolve();
    return request.call(el).then(() => {
      log('Entered fullscreen mode.');
    }).catch((error) => {
      log(`Fullscreen request was blocked or denied: ${error.message || error}`, 'error');
      throw error;
    });
  }

  function _lockdownExitFullscreen() {
    const exit = document.exitFullscreen || document.webkitExitFullscreen || document.msExitFullscreen;
    if (document.fullscreenElement && exit) return exit.call(document).catch(() => {});
    return Promise.resolve();
  }

  function showReturnMessage() {
    engine.setSnapshot({
      lockdownToastVisible: true,
      lockdownToastTitle: 'Fullscreen reminder',
      lockdownToastBody: RETURN_MESSAGE,
    });
  }

  function hideReturnMessage() {
    engine.setSnapshot({ lockdownToastVisible: false });
  }

  function showDesktopReminder() {
    if (typeof Notification === 'undefined') {
      log('Desktop notifications are not supported by this browser.', 'error');
      return;
    }
    if (Notification.permission !== 'granted') {
      log(`Desktop notification permission is "${Notification.permission}"; enable it in browser site settings.`, 'error');
      return;
    }
    try {
      if (desktopReminder) desktopReminder.close();
      const notification = new Notification('AI interview reminder', {
        body: RETURN_MESSAGE,
        tag: 'interview-fullscreen-reminder',
        renotify: true,
        requireInteraction: true,
      });
      desktopReminder = notification;
      notification.onclick = () => {
        window.focus();
        _lockdownResume();
        notification.close();
        if (desktopReminder === notification) desktopReminder = null;
      };
      notification.onclose = () => {
        if (desktopReminder === notification) desktopReminder = null;
      };
    } catch (error) {
      log(`Could not display desktop reminder: ${error.message}`, 'error');
    }
  }

  function reportAway() {
    if (!active || awayReported) return;
    awayReported = true;
    reportEvent('tab_switch');
    showReturnMessage();
    showDesktopReminder();
  }

  function reportEvent(eventType, keepalive = false) {
    if (!engine.sessionId) return;
    engine.api.reportIntegrityEvent({
      session_id: engine.sessionId,
      event_type: eventType,
    }, keepalive).then(({ status, data }) => {
      if (status < 200 || status >= 300) {
        throw new Error(data.error || `HTTP ${status}`);
      }
    }).catch((error) => {
      log(`Could not report ${eventType}: ${error.message}`, 'error');
    });
  }

  function onFullscreenChange() {
    if (!active) return;
    if (document.fullscreenElement) {
      hideReturnMessage();
      return;
    }
    reportEvent('fullscreen_exit');
    showReturnMessage();
  }

  function onVisibilityChange() {
    if (document.visibilityState === 'hidden') {
      reportAway();
    } else {
      awayReported = false;
    }
  }

  function onWindowBlur() {
    reportAway();
  }

  function onWindowFocus() {
    awayReported = false;
    if (desktopReminder) {
      desktopReminder.close();
      desktopReminder = null;
    }
  }

  function onKeydown(event) {
    if (!active) return;
    const key = event.key.toLowerCase();
    const ctrl = event.ctrlKey || event.metaKey;

    if (event.key === 'Escape') return;
    if (ctrl && ['c', 'v', 'x', 'a'].includes(key)) { event.preventDefault(); return; }
    if (event.key === 'F12' || (ctrl && event.shiftKey && ['i', 'j', 'c'].includes(key))) { event.preventDefault(); return; }
    if (ctrl && key === 'u') { event.preventDefault(); return; }
    if (ctrl && key === 'p') { event.preventDefault(); return; }
  }

  function onContextMenu(event) {
    if (active) event.preventDefault();
  }

  function addListeners() {
    if (listenersAdded) return;
    document.addEventListener('fullscreenchange', onFullscreenChange);
    document.addEventListener('visibilitychange', onVisibilityChange);
    document.addEventListener('keydown', onKeydown);
    document.addEventListener('contextmenu', onContextMenu);
    window.addEventListener('blur', onWindowBlur);
    window.addEventListener('focus', onWindowFocus);
    listenersAdded = true;
  }

  function removeListeners() {
    if (!listenersAdded) return;
    document.removeEventListener('fullscreenchange', onFullscreenChange);
    document.removeEventListener('visibilitychange', onVisibilityChange);
    document.removeEventListener('keydown', onKeydown);
    document.removeEventListener('contextmenu', onContextMenu);
    window.removeEventListener('blur', onWindowBlur);
    window.removeEventListener('focus', onWindowFocus);
    listenersAdded = false;
  }

  function _lockdownRequestNotifyPermission() {
    if (typeof Notification === 'undefined') return Promise.resolve('unsupported');
    if (Notification.permission !== 'default') return Promise.resolve(Notification.permission);
    return Notification.requestPermission().catch((error) => {
      log(`Desktop notification permission request failed: ${error.message}`, 'error');
      return 'denied';
    });
  }

  async function _lockdownActivate(sessionId) {
    addListeners();
    if (!document.fullscreenElement) {
      try {
        await _lockdownEnterFullscreen();
      } catch {
        log('Fullscreen is unavailable; interview will continue without ending.');
      }
    }

    active = true;
    document.title = ORIGINAL_TITLE;
    log(`Monitoring activated for session ${sessionId}`);
    if (!document.fullscreenElement) showReturnMessage();
  }

  function _lockdownDeactivate() {
    active = false;
    hideReturnMessage();
    removeListeners();
    _lockdownExitFullscreen();
    document.title = ORIGINAL_TITLE;
    log('Monitoring deactivated.');
  }

  function _lockdownResume() {
    if (document.fullscreenElement) {
      hideReturnMessage();
      return;
    }
    _lockdownEnterFullscreen().catch(() => {
      log('Fullscreen request failed; please try again.', 'error');
    });
  }

  return {
    _lockdownEnterFullscreen,
    _lockdownExitFullscreen,
    _lockdownRequestNotifyPermission,
    _lockdownActivate,
    _lockdownDeactivate,
    _lockdownResume,
    _lockdownDismissWarning: hideReturnMessage,
  };
}
