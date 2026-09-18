/**
 * tabLockdown.js — client-side interview lockdown: fullscreen enforcement,
 * tab-switch / focus-loss / resize detection, keyboard blocking, and the
 * Grace Window toast + pill UI. Ported from the vanilla tab-lockdown.js,
 * mixed onto the engine the same way silenceWatch.js / integrityMonitor.js
 * are — one instance per InterviewEngine, driving UI via engine.setSnapshot
 * instead of direct DOM injection.
 *
 * Escalation policy (unchanged from the original):
 *   - Debounce 2s   — brief / accidental switches are ignored
 *   - Cooldown 1.5s — one OS action (e.g. Alt+Tab) fires both blur AND
 *                     visibilitychange; cooldown prevents double-counting
 *   - Violation 1 & 2 → bottom non-blocking toast with live 2-min
 *                       Grace Window countdown and progress bar
 *   - Resume        → clicking "Resume Fullscreen" on the toast
 *                     re-engages fullscreen within the click gesture
 *   - Grace Window expires → interview auto-ended (NOT a 3rd violation)
 *   - Violation 3 reached directly → interview auto-ended immediately
 *   - Exit Interview → candidate-initiated exit from the warning banner
 *
 * What is detected: fullscreenchange, visibilitychange, window blur, window
 * resize (unexpected snap while "fullscreen").
 * What is blocked: copy/paste/cut/select-all, DevTools shortcuts, view
 * source, print, new window/tab, F11, right-click context menu.
 *
 * Usage (mixed onto the engine, called from InterviewEngine.js):
 *   engine._lockdownEnterFullscreen();            // sync, within the click gesture
 *   engine._lockdownRequestNotifyPermission();
 *   await engine._lockdownActivate(sessionId, onAutoEnd);  // after session init
 *   engine._lockdownDeactivate();                 // in finishInterview() / teardown
 */
export function attachTabLockdown(engine) {
  // ── Constants (unchanged from the original) ───────────────────────
  const DEBOUNCE_MS = 2000;            // filters accidental, brief switches
  const COOLDOWN_MS = 1500;            // prevents one action double-counting
  const GRACE_WINDOW_MS = 2 * 60 * 1000; // 2-min Grace Window
  const STARTUP_GRACE_MS = 1500;       // ignore transient blur/resize right after entering fullscreen
  const MAX_VIOLATIONS = 3;

  // ── State ──────────────────────────────────────────────────────────
  let active = false;             // true while interview is running
  let interviewEnded = false;     // guards against stray timers after session ends
  let violationCount = 0;
  let lastViolationAt = 0;
  let debounceTimer = null;
  let blurTimer = null;
  let graceInterval = null;
  let graceDeadline = 0;
  let notifiedThisGrace = false;
  let startupGraceUntil = 0;
  let activeNotification = null;
  let titleFlashInterval = null;
  let expectedWidth = 0;
  let expectedHeight = 0;
  let onAutoEnd = null;           // callback(reasonCode, logMsg)
  let listenersAdded = false;
  const ORIGINAL_TITLE = typeof document !== 'undefined' ? document.title : '';

  // ── Helpers ────────────────────────────────────────────────────────
  function fmt(ms) {
    const s = Math.max(0, Math.ceil(ms / 1000));
    const m = Math.floor(s / 60);
    const r = s % 60;
    return `${m}:${r.toString().padStart(2, '0')}`;
  }

  function inStartupGrace() {
    return Date.now() < startupGraceUntil;
  }

  function log(msg, type = 'info') {
    const prefix = `[Lockdown ${new Date().toLocaleTimeString()}]`;
    if (type === 'violation' || type === 'error') console.warn(prefix, msg);
    else console.log(prefix, msg);
  }

  // ── Title flash ──────────────────────────────────────────────────
  function startTitleFlash() {
    if (titleFlashInterval) return;
    let on = false;
    titleFlashInterval = setInterval(() => {
      document.title = on ? ORIGINAL_TITLE : '⚠ Return to interview!';
      on = !on;
    }, 1000);
  }

  function stopTitleFlash() {
    if (titleFlashInterval) { clearInterval(titleFlashInterval); titleFlashInterval = null; }
    document.title = ORIGINAL_TITLE;
  }

  // ── OS desktop notifications ──────────────────────────────────────
  function _lockdownRequestNotifyPermission() {
    if ('Notification' in window && Notification.permission === 'default') {
      return Notification.requestPermission().then((result) => {
        log(`Desktop notification permission: ${result}.`);
        return result;
      }).catch(() => {});
    }
    return Promise.resolve(window.Notification ? Notification.permission : 'unsupported');
  }

  function notifyIfAway(remainingMs) {
    if (!('Notification' in window) || Notification.permission !== 'granted') return;
    if (!document.hidden && document.hasFocus()) return;
    try {
      const n = new Notification('⚠ Interview paused', {
        body: `You switched away from the interview tab. Return within ${fmt(remainingMs)} or it will end automatically.`,
        tag: 'interview-violation',
        renotify: true,
        requireInteraction: true,
      });
      n.onclick = () => { window.focus(); n.close(); };
      activeNotification = n;
    } catch (e) { log('Desktop notification failed: ' + e.message); }
  }

  function notifyEnded(logMsg) {
    if (activeNotification) { activeNotification.close(); activeNotification = null; }
    if (!('Notification' in window) || Notification.permission !== 'granted') return;
    try {
      const n = new Notification('⛔ Interview ended', {
        body: logMsg, tag: 'interview-ended', renotify: true, requireInteraction: true,
      });
      n.onclick = () => { window.focus(); n.close(); };
    } catch (_) { /* ignore */ }
  }

  // ── Fullscreen helpers ─────────────────────────────────────────────
  function _lockdownEnterFullscreen() {
    const el = document.documentElement;
    const req = el.requestFullscreen || el.webkitRequestFullscreen || el.msRequestFullscreen;
    if (req) {
      return req.call(el).then(() => {
        startupGraceUntil = Date.now() + STARTUP_GRACE_MS;
        expectedWidth = window.innerWidth;
        expectedHeight = window.innerHeight;
        log('Entered fullscreen mode successfully.');
      }).catch(err => {
        log('Fullscreen request was blocked or denied by browser: ' + (err.message || err), 'violation');
        throw err;
      });
    }
    return Promise.resolve();
  }

  function _lockdownExitFullscreen() {
    const exit = document.exitFullscreen || document.webkitExitFullscreen || document.msExitFullscreen;
    if (document.fullscreenElement && exit) return exit.call(document).catch(() => {});
    return Promise.resolve();
  }

  // ── Violation counter / debounce ───────────────────────────────────
  function recordViolation(reason) {
    if (!active || interviewEnded) return;

    const now = Date.now();
    if (now - lastViolationAt < COOLDOWN_MS) {
      log(`(same action, within cooldown — not double-counted): ${reason}`);
      return;
    }
    lastViolationAt = now;
    violationCount++;
    log(`Violation ${violationCount}/${MAX_VIOLATIONS}: ${reason}`, 'violation');

    reportViolation('tab_switch');

    if (violationCount >= MAX_VIOLATIONS) {
      endInterview('violation_cap', `Interview auto-ended — reached ${MAX_VIOLATIONS} violations.`);
      return;
    }
    startGraceWindowToast();
  }

  function startDebounceWindow(reason) {
    if (debounceTimer) return;
    debounceTimer = setTimeout(() => { debounceTimer = null; recordViolation(reason); }, DEBOUNCE_MS);
  }

  function cancelDebounceWindow() {
    if (debounceTimer) { clearTimeout(debounceTimer); debounceTimer = null; log('Returned before Debounce Window expired — no violation counted.'); }
  }

  // ── Report violation to backend (same endpoint your backend already has) ──
  function reportViolation(violationType = 'tab_switch') {
    if (!engine.sessionId) return;
    engine.api.reportViolation({ session_id: engine.sessionId, violation_type: violationType })
      .then(({ status, data }) => {
        if (status === 403 || data?.tab_switch_cap_exceeded) {
          log('Backend confirmed cap exceeded — ending session.', 'violation');
          endInterview('violation_cap', `Interview auto-ended — reached ${MAX_VIOLATIONS} violations.`);
        }
      })
      .catch(e => log('reportViolation request failed: ' + e.message, 'error'));
  }

  // ── Grace Window toast UI — now driven entirely by engine.setSnapshot ──
  function startGraceWindowToast() {
    graceDeadline = Date.now() + GRACE_WINDOW_MS;
    notifiedThisGrace = false;

    engine.setSnapshot({
      lockdownToastVisible: true,
      lockdownToastTitle: `⚠ Violation ${violationCount} of ${MAX_VIOLATIONS}`,
      lockdownToastBody: 'You switched away or exited fullscreen. Click "Resume Fullscreen" to continue, or the interview will end automatically when the timer runs out.',
    });

    startTitleFlash();
    tickGraceWindow();
    if (graceInterval) clearInterval(graceInterval);
    graceInterval = setInterval(tickGraceWindow, 1000);
  }

  function tickGraceWindow() {
    const remaining = graceDeadline - Date.now();
    engine.setSnapshot({
      lockdownToastTimerText: fmt(remaining),
      lockdownToastBarPct: Math.max(0, (remaining / GRACE_WINDOW_MS) * 100),
    });

    // Fire an OS notification roughly every 30s while away
    if (!notifiedThisGrace || remaining % 30000 < 1000) {
      notifyIfAway(remaining);
      notifiedThisGrace = true;
    }

    if (remaining <= 0) {
      clearInterval(graceInterval); graceInterval = null;
      hideToast();
      endInterview('grace_window_expired', 'Interview auto-ended — candidate did not return within the Grace Window.');
    }
  }

  function hideToast() {
    engine.setSnapshot({ lockdownToastVisible: false });
    if (graceInterval) { clearInterval(graceInterval); graceInterval = null; }
    stopTitleFlash();
    if (activeNotification) { activeNotification.close(); activeNotification = null; }
  }

  // ── Resume from Grace ───────────────────────────────────────────────
  function checkResumeFromGrace() {
    if (graceInterval && document.fullscreenElement) {
      hideToast();
      startupGraceUntil = Date.now() + STARTUP_GRACE_MS;
      requestAnimationFrame(() => {
        expectedWidth = window.innerWidth;
        expectedHeight = window.innerHeight;
      });
      log('Candidate resumed within the Grace Window — same session, violation_count unchanged.');
    }
  }

  // ── Auto-end termination ────────────────────────────────────────────
  function endInterview(reasonCode, logMsg) {
    if (interviewEnded) return;
    interviewEnded = true;
    active = false;

    _lockdownExitFullscreen();
    hideToast();
    if (debounceTimer) { clearTimeout(debounceTimer); debounceTimer = null; }
    if (blurTimer) { clearTimeout(blurTimer); blurTimer = null; }

    log(logMsg, 'violation');
    notifyEnded(logMsg);
    document.title = '⛔ Interview ended';

    let overlayMsg = logMsg;
    if (reasonCode === 'candidate_exit') {
      overlayMsg = 'You chose to exit the interview.';
    } else if (reasonCode === 'violation_cap') {
      overlayMsg = `Interview ended automatically. Reason: reached maximum violation limit (${MAX_VIOLATIONS} of ${MAX_VIOLATIONS}). Your session has been submitted to HR for evaluation.`;
    } else if (reasonCode === 'grace_window_expired') {
      overlayMsg = 'Interview ended automatically. Reason: did not return to fullscreen within the 2-minute Grace Window. Your session has been submitted to HR for evaluation.';
    }
    engine.setSnapshot({
      lockdownOverlayVisible: true,
      lockdownOverlayTitle: '⛔ Interview ended',
      lockdownOverlayMsg: overlayMsg,
    });

    if (reasonCode === 'grace_window_expired' || reasonCode === 'candidate_exit') {
      reportViolation(reasonCode);
    }
    if (typeof onAutoEnd === 'function') onAutoEnd(reasonCode, logMsg);
  }

  // ── Event handlers ───────────────────────────────────────────────
  function onFullscreenChange() {
    // Unlike blur/resize, a real fullscreenchange event never fires spuriously —
    // it only fires when fullscreen state actually changes — so it is exempt
    // from the startup-grace filter (which exists solely for transient
    // blur/resize noise during the fullscreen transition animation, per
    // STARTUP_GRACE_MS above). Gating this on startup grace let a candidate
    // exit fullscreen again immediately after clicking "Resume Fullscreen"
    // without it counting as a violation.
    const isFs = !!document.fullscreenElement;
    if (!isFs && active) {
      recordViolation('Fullscreen exited (Esc, F11, or manual exit).');
    } else if (isFs) {
      checkResumeFromGrace();
    }
  }

  function onVisibilityChange() {
    if (!active) return;
    if (document.hidden) {
      if (inStartupGrace()) { log('Visibility change ignored — within startup grace.'); return; }
      log('Tab hidden — starting Debounce Window (2s).');
      startDebounceWindow('Tab switched away or window minimized (past Debounce Window).');
    } else {
      cancelDebounceWindow();
      checkResumeFromGrace();
    }
  }

  function onBlur() {
    if (!active) return;
    if (inStartupGrace()) { log('Focus loss ignored — within startup grace right after entering fullscreen.'); return; }
    log('Window lost focus — starting Debounce Window (2s).');
    blurTimer = setTimeout(() => {
      blurTimer = null;
      if (document.hasFocus()) return;
      recordViolation('Sustained focus loss (Alt+Tab / Win+D / app switch) — past Debounce Window.');
    }, DEBOUNCE_MS);
  }

  function onFocus() {
    if (blurTimer) { clearTimeout(blurTimer); blurTimer = null; log('Regained focus before Debounce Window expired.'); }
    checkResumeFromGrace();
  }

  function onResize() {
    const w = window.innerWidth, h = window.innerHeight;
    if (!active || !document.fullscreenElement) return;
    if (inStartupGrace()) { expectedWidth = w; expectedHeight = h; return; }
    const delta = Math.abs(w - expectedWidth) + Math.abs(h - expectedHeight);
    if (delta > 40) {
      recordViolation(`Window size changed unexpectedly while in fullscreen (possible snap/split view): ${expectedWidth}x${expectedHeight} → ${w}x${h}.`);
      expectedWidth = w; expectedHeight = h;
    }
  }

  function onKeydown(e) {
    if (!active) return;
    const k = e.key.toLowerCase();
    const ctrl = e.ctrlKey || e.metaKey;

    if (e.key === 'Escape') return; // browser exits fullscreen regardless of preventDefault()

    if (ctrl && ['c', 'v', 'x', 'a'].includes(k)) { e.preventDefault(); return; }
    if (e.key === 'F12' || (ctrl && e.shiftKey && ['i', 'j', 'c'].includes(k))) { e.preventDefault(); return; }
    if (ctrl && k === 'u') { e.preventDefault(); return; }
    if (ctrl && k === 'p') { e.preventDefault(); return; }
    if (ctrl && k === 'n') { e.preventDefault(); return; }
    if (ctrl && (k === 't' || k === 'tab')) { e.preventDefault(); return; } // best-effort; most browsers ignore this
    if (e.key === 'F11') { e.preventDefault(); return; }
    // PrintScreen: logged only in the original — nothing to block client-side
  }

  function onContextMenu(e) {
    if (!active) return;
    e.preventDefault();
  }

  function addListeners() {
    if (listenersAdded) return;
    document.addEventListener('fullscreenchange', onFullscreenChange);
    document.addEventListener('visibilitychange', onVisibilityChange);
    window.addEventListener('blur', onBlur);
    window.addEventListener('focus', onFocus);
    window.addEventListener('resize', onResize);
    document.addEventListener('keydown', onKeydown);
    document.addEventListener('contextmenu', onContextMenu);
    listenersAdded = true;
  }

  function removeListeners() {
    if (!listenersAdded) return;
    document.removeEventListener('fullscreenchange', onFullscreenChange);
    document.removeEventListener('visibilitychange', onVisibilityChange);
    window.removeEventListener('blur', onBlur);
    window.removeEventListener('focus', onFocus);
    window.removeEventListener('resize', onResize);
    document.removeEventListener('keydown', onKeydown);
    document.removeEventListener('contextmenu', onContextMenu);
    listenersAdded = false;
  }

  // ── Public API (mixed onto the engine) ──────────────────────────────

  /** Call after session init. onAutoEndCb(reasonCode, logMsg) fires on auto-end. */
  async function _lockdownActivate(sessionId, onAutoEndCb) {
    onAutoEnd = onAutoEndCb || null;
    interviewEnded = false;
    violationCount = 0;
    lastViolationAt = 0;

    addListeners();

    if (!document.fullscreenElement) {
      try { await _lockdownEnterFullscreen(); }
      catch (_) { log('activate: fullscreen not active, monitoring will enforce fullscreen upon candidate interaction.'); }
    }

    active = true;
    expectedWidth = window.innerWidth;
    expectedHeight = window.innerHeight;
    startupGraceUntil = Date.now() + STARTUP_GRACE_MS;
    log('Lockdown monitoring activated for session ' + sessionId);

    if (!document.fullscreenElement) startGraceWindowToast();
  }

  /** Call in finishInterview() / teardown. */
  function _lockdownDeactivate() {
    active = false;
    hideToast();
    removeListeners();
    stopTitleFlash();
    _lockdownExitFullscreen();
    if (debounceTimer) { clearTimeout(debounceTimer); debounceTimer = null; }
    if (blurTimer) { clearTimeout(blurTimer); blurTimer = null; }
    document.title = ORIGINAL_TITLE;
    log('Lockdown deactivated.');
  }

  function _lockdownIsArmed() { return active; }
  function _lockdownGetViolationCount() { return violationCount; }

  // ── UI button handlers (called from the React components) ──────────
  function _lockdownResume() {
    _lockdownEnterFullscreen().catch(() => log('Resume fullscreen failed — try clicking Resume again.', 'violation'));
  }

  function _lockdownExitViaToast() {
    if (graceInterval) { clearInterval(graceInterval); graceInterval = null; }
    endInterview('candidate_exit', 'Candidate chose to exit the interview from the warning banner.');
  }

  return {
    _lockdownEnterFullscreen, _lockdownExitFullscreen, _lockdownRequestNotifyPermission,
    _lockdownActivate, _lockdownDeactivate, _lockdownIsArmed, _lockdownGetViolationCount,
    _lockdownResume, _lockdownExitViaToast,
  };
}