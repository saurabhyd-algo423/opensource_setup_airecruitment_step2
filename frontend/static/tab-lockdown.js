/* ════════════════════════════════════════════════════════════════════
   tab-lockdown.js
   ════════════════════════════════════════════════════════════════════
   Client-side interview lockdown: fullscreen enforcement, tab-switch /
   focus-loss / resize detection, keyboard blocking, and the Grace Window
   toast + pill UI.

   Replicates 100% of the features from interview-lockdown-demo-v3-fixed.html,
   styled to align seamlessly with the custom interviewer dark UI theme.

   Escalation policy:
   ─────────────────
   • Debounce 2s   — brief / accidental switches are ignored
   • Cooldown 1.5s — one OS action (e.g. Alt+Tab) fires both blur AND
                     visibilitychange; cooldown prevents double-counting
   • Violation 1 & 2 → bottom non-blocking toast with live 2-min
                        Grace Window countdown and progress bar
   • Dismiss       → hides toast, displays small persistent pill with
                        live timer and "Resume Fullscreen" button
   • Resume        → clicking "Resume Fullscreen" (toast or pill) re-engages
                        fullscreen directly within the user click gesture
   • Grace Window expires → interview auto-ended (NOT a 3rd violation)
   • Violation 3 reached directly → interview auto-ended immediately
   • Exit Interview → candidate-initiated exit from warning banner

   What is detected:
   ────────────────
   • fullscreenchange  → Esc / F11 / manual fullscreen exit
   • visibilitychange  → tab switch, window minimize, screen lock
   • window blur       → Alt+Tab, Win+D, Win+Tab, app-switch
   • window resize     → Win+Left/Right snap while "fullscreen"

   What is blocked (keydown preventDefault):
   ─────────────────────────────────────────
   • Ctrl/Cmd + C / V / X / A
   • F12, Ctrl+Shift+I/J/C (DevTools)
   • Ctrl/Cmd + U (view-source), P (print), N (new window)
   • F11 (native fullscreen toggle — we manage fullscreen ourselves)
   • Ctrl+T / Ctrl+Tab (best-effort; most browsers ignore preventDefault)
   • Right-click context menu

   Usage:
     tabLockdown.enterFullscreen();        // call synchronously on "Start Interview" click
     tabLockdown.activate(sessionId, cb);  // call after session init
     tabLockdown.deactivate();             // call in finishInterview() / teardown
   ════════════════════════════════════════════════════════════════════ */

const tabLockdown = (() => {

  // ── Constants (matches the demo exactly) ──────────────────────────
  const DEBOUNCE_MS      = 2000;           // filters accidental, brief switches
  const COOLDOWN_MS      = 1500;           // prevents one action double-counting
  const GRACE_WINDOW_MS  = 2 * 60 * 1000; // 2-min Grace Window
  const STARTUP_GRACE_MS = 1500;           // ignore transient blur/resize after entering fullscreen
  const MAX_VIOLATIONS   = 3;

  // ── State ────────────────────────────────────────────────────────
  let _sessionId          = null;
  let _active             = false;          // true while interview is running
  let _interviewEnded     = false;          // guards against stray timers after session ends
  let _violationCount     = 0;
  let _lastViolationAt    = 0;
  let _debounceTimer      = null;
  let _blurTimer          = null;
  let _graceInterval      = null;
  let _graceDeadline      = 0;
  let _notifiedThisGrace  = false;
  let _startupGraceUntil  = 0;
  let _activeNotification = null;
  let _titleFlashInterval = null;
  let _expectedWidth      = 0;
  let _expectedHeight     = 0;
  let _onAutoEnd          = null;           // callback(reasonCode, logMsg)
  let _listenersAdded     = false;
  const ORIGINAL_TITLE    = document.title;

  // ── Helpers ──────────────────────────────────────────────────────
  function _fmt(ms) {
    const s = Math.max(0, Math.ceil(ms / 1000));
    const m = Math.floor(s / 60);
    const r = s % 60;
    return `${m}:${r.toString().padStart(2, '0')}`;
  }

  function _inStartupGrace() {
    return Date.now() < _startupGraceUntil;
  }

  function _log(msg, type = 'info') {
    const prefix = `[Lockdown ${new Date().toLocaleTimeString()}]`;
    if (type === 'violation' || type === 'error') {
      console.warn(prefix, msg);
    } else {
      console.log(prefix, msg);
    }
  }

  // ── Title flash ──────────────────────────────────────────────────
  function _startTitleFlash() {
    if (_titleFlashInterval) return;
    let on = false;
    _titleFlashInterval = setInterval(() => {
      document.title = on ? ORIGINAL_TITLE : '⚠ Return to interview!';
      on = !on;
    }, 1000);
  }

  function _stopTitleFlash() {
    if (_titleFlashInterval) {
      clearInterval(_titleFlashInterval);
      _titleFlashInterval = null;
    }
    document.title = ORIGINAL_TITLE;
  }

  // ── OS Desktop Notifications ─────────────────────────────────────
  function requestNotifyPermission() {
    if ('Notification' in window && Notification.permission === 'default') {
      return Notification.requestPermission().then((result) => {
        _log(`Desktop notification permission: ${result}.`, 'note');
        return result;
      }).catch(() => {});
    }
    return Promise.resolve(window.Notification ? Notification.permission : 'unsupported');
  }

  function _notifyIfAway(remainingMs) {
    if (!('Notification' in window) || Notification.permission !== 'granted') return;
    if (!document.hidden && document.hasFocus()) return;
    try {
      const n = new Notification('⚠ Interview paused', {
        body: `You switched away from the interview tab. Return within ${_fmt(remainingMs)} or it will end automatically.`,
        tag: 'interview-violation',
        renotify: true,
        requireInteraction: true,
      });
      n.onclick = () => { window.focus(); n.close(); };
      _activeNotification = n;
      _log('Desktop notification sent.', 'note');
    } catch (e) {
      _log('Desktop notification failed: ' + e.message, 'note');
    }
  }

  function _notifyEnded(logMsg) {
    if (_activeNotification) {
      _activeNotification.close();
      _activeNotification = null;
    }
    if (!('Notification' in window) || Notification.permission !== 'granted') return;
    try {
      const n = new Notification('⛔ Interview ended', {
        body: logMsg,
        tag: 'interview-ended',
        renotify: true,
        requireInteraction: true,
      });
      n.onclick = () => { window.focus(); n.close(); };
      _log('Desktop notification sent: interview ended.', 'note');
    } catch (e) {}
  }

  // ── Fullscreen helpers ───────────────────────────────────────────
  function enterFullscreen() {
    const el = document.documentElement;
    const req = el.requestFullscreen || el.webkitRequestFullscreen || el.msRequestFullscreen;
    if (req) {
      return req.call(el).then(() => {
        _startupGraceUntil = Date.now() + STARTUP_GRACE_MS;
        _expectedWidth     = window.innerWidth;
        _expectedHeight    = window.innerHeight;
        _log('Entered fullscreen mode successfully.');
      }).catch(err => {
        _log('Fullscreen request was blocked or denied by browser: ' + (err.message || err), 'violation');
        throw err;
      });
    }
    return Promise.resolve();
  }

  function exitFullscreen() {
    const exit = document.exitFullscreen || document.webkitExitFullscreen || document.msExitFullscreen;
    if (document.fullscreenElement && exit) {
      return exit.call(document).catch(() => {});
    }
    return Promise.resolve();
  }

  // ── Violation counter / debounce ─────────────────────────────────
  function _recordViolation(reason) {
    if (!_active || _interviewEnded) return;

    const now = Date.now();
    if (now - _lastViolationAt < COOLDOWN_MS) {
      _log(`(same action, within cooldown — not double-counted): ${reason}`, 'note');
      return;
    }
    _lastViolationAt = now;
    _violationCount++;
    _log(`Violation ${_violationCount}/${MAX_VIOLATIONS}: ${reason}`, 'violation');

    // Report to backend immediately
    _reportViolation('tab_switch');

    if (_violationCount >= MAX_VIOLATIONS) {
      _endInterview('violation_cap', `Interview auto-ended — reached ${MAX_VIOLATIONS} violations.`);
      return;
    }

    _startGraceWindowToast();
  }

  function _startDebounceWindow(reason) {
    if (_debounceTimer) return;
    _debounceTimer = setTimeout(() => {
      _debounceTimer = null;
      _recordViolation(reason);
    }, DEBOUNCE_MS);
  }

  function _cancelDebounceWindow() {
    if (_debounceTimer) {
      clearTimeout(_debounceTimer);
      _debounceTimer = null;
      _log('Returned before Debounce Window expired — no violation counted.', 'info');
    }
  }

  // ── Report violation to backend ──────────────────────────────────
  function _reportViolation(violationType = 'tab_switch') {
    if (!_sessionId) return;
    fetch('/api/reportViolation', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        session_id: _sessionId,
        violation_type: violationType,
      }),
    }).then(async res => {
      const data = await res.json().catch(() => ({}));
      if (res.status === 403 || data.tab_switch_cap_exceeded) {
        _log('Backend confirmed cap exceeded — ending session.', 'violation');
        _endInterview('violation_cap', `Interview auto-ended — reached ${MAX_VIOLATIONS} violations.`);
      }
    }).catch(e => _log('reportViolation request failed: ' + e.message, 'error'));
  }

  // ── Grace Window Toast UI ────────────────────────────────────────
  function _startGraceWindowToast() {
    _graceDeadline = Date.now() + GRACE_WINDOW_MS;
    _notifiedThisGrace = false;

    // Hide pill if shown
    _getPill()?.classList.remove('show');

    const toast = _getToast();
    const titleEl = document.getElementById('toastTitle') || document.getElementById('lk-toast-title');
    const bodyEl = document.getElementById('toastBody') || document.getElementById('lk-toast-body');

    if (titleEl) titleEl.textContent = `⚠ Violation ${_violationCount} of ${MAX_VIOLATIONS}`;
    if (bodyEl) {
      bodyEl.textContent = 'You switched away or exited fullscreen. Click "Resume Fullscreen" to continue, or the interview will end automatically when the timer runs out.';
    }

    if (toast) toast.style.display = 'block';

    _startTitleFlash();
    _tickGraceWindow();

    if (_graceInterval) clearInterval(_graceInterval);
    _graceInterval = setInterval(_tickGraceWindow, 1000);
  }

  function _tickGraceWindow() {
    const remaining = _graceDeadline - Date.now();
    const fmt = _fmt(remaining);

    const toastTimer = document.getElementById('toastTimer') || document.getElementById('lk-toast-timer');
    const pillTimer = document.getElementById('pillTimer') || document.getElementById('lk-pill-timer');
    const fillEl = document.getElementById('toastBarFill') || document.getElementById('lk-toast-bar-fill');

    if (toastTimer) toastTimer.textContent = fmt;
    if (pillTimer) pillTimer.textContent = fmt;
    if (fillEl) {
      fillEl.style.width = Math.max(0, (remaining / GRACE_WINDOW_MS) * 100) + '%';
    }

    // Fire OS notification ~every 30s while away
    if (!_notifiedThisGrace || remaining % 30000 < 1000) {
      _notifyIfAway(remaining);
      _notifiedThisGrace = true;
    }

    if (remaining <= 0) {
      clearInterval(_graceInterval);
      _graceInterval = null;
      _hideToast();
      _endInterview('grace_window_expired', 'Interview auto-ended — candidate did not return within the Grace Window.');
    }
  }

  function _hideToast() {
    const toast = _getToast();
    const pill = _getPill();
    if (toast) toast.style.display = 'none';
    if (pill) pill.classList.remove('show');
    if (_graceInterval) {
      clearInterval(_graceInterval);
      _graceInterval = null;
    }
    _stopTitleFlash();
    if (_activeNotification) {
      _activeNotification.close();
      _activeNotification = null;
    }
  }

  function _showGracePill() {
    if (!_graceInterval) return;
    const pill = _getPill();
    if (pill) {
      pill.classList.add('show');
      _tickGraceWindow();
    }
  }

  // ── Resume from Grace ────────────────────────────────────────────
  function _checkResumeFromGrace() {
    if (_graceInterval && document.fullscreenElement) {
      _hideToast();
      _startupGraceUntil = Date.now() + STARTUP_GRACE_MS;
      requestAnimationFrame(() => {
        _expectedWidth  = window.innerWidth;
        _expectedHeight = window.innerHeight;
      });
      _log('Candidate resumed within the Grace Window — same session, violation_count unchanged.', 'info');
    }
  }

  // ── Auto-End Termination ─────────────────────────────────────────
  function _endInterview(reasonCode, logMsg) {
    if (_interviewEnded) return;
    _interviewEnded = true;
    _active         = false;

    exitFullscreen();
    _hideToast();

    if (_debounceTimer) { clearTimeout(_debounceTimer); _debounceTimer = null; }
    if (_blurTimer)     { clearTimeout(_blurTimer);     _blurTimer = null; }

    _log(logMsg, 'violation');
    _notifyEnded(logMsg);
    document.title = '⛔ Interview ended';

    // Show terminal lock overlay
    const overlay = document.getElementById('lockOverlay');
    const overlayTitle = document.getElementById('lockOverlayTitle');
    const overlayMsg = document.getElementById('lockOverlayMsg');

    if (overlay) {
      if (overlayTitle) overlayTitle.textContent = '⛔ Interview ended';
      if (overlayMsg) {
        if (reasonCode === 'candidate_exit') {
          overlayMsg.textContent = 'You chose to exit the interview.';
        } else if (reasonCode === 'violation_cap') {
          overlayMsg.textContent = `Interview ended automatically. Reason: reached maximum violation limit (${MAX_VIOLATIONS} of ${MAX_VIOLATIONS}). Your session has been submitted to HR for evaluation.`;
        } else if (reasonCode === 'grace_window_expired') {
          overlayMsg.textContent = 'Interview ended automatically. Reason: did not return to fullscreen within the 2-minute Grace Window. Your session has been submitted to HR for evaluation.';
        } else {
          overlayMsg.textContent = logMsg;
        }
      }
      overlay.style.display = 'flex';
    }

    // Report terminal state to backend
    if (reasonCode === 'grace_window_expired' || reasonCode === 'candidate_exit') {
      _reportViolation(reasonCode);
    }

    if (typeof _onAutoEnd === 'function') {
      _onAutoEnd(reasonCode, logMsg);
    }
  }

  // ── DOM Getters ──────────────────────────────────────────────────
  function _getToast() {
    return document.getElementById('warnToast') || document.getElementById('lk-warn-toast');
  }
  function _getPill() {
    return document.getElementById('gracePill') || document.getElementById('lk-grace-pill');
  }

  // ── Inject lockdown UI matching the interviewer design system ────
  function _injectUI() {
    if (document.getElementById('warnToast') || document.getElementById('lk-warn-toast')) {
      return; // already injected
    }

    // ── Styles aligned with dark interviewer design system ──
    const style = document.createElement('style');
    style.id = 'lockdown-ui-styles';
    style.textContent = `
      /* ── Warning Bottom Toast (Violations 1 & 2) ── */
      #warnToast, #lk-warn-toast {
        display: none;
        position: fixed;
        left: 50%;
        bottom: 24px;
        transform: translateX(-50%);
        width: min(500px, calc(100% - 36px));
        background: rgba(26, 29, 39, 0.98);
        border: 1.5px solid #ef4444;
        border-radius: 14px;
        padding: 18px 20px;
        box-shadow: 0 16px 48px rgba(0, 0, 0, 0.65), 0 0 0 1px rgba(239, 68, 68, 0.2);
        backdrop-filter: blur(14px);
        z-index: 99999;
        font-family: 'Segoe UI', system-ui, -apple-system, sans-serif;
        box-sizing: border-box;
      }
      #warnToast .toastTop, #lk-warn-toast .toastTop {
        display: flex;
        align-items: center;
        justify-content: space-between;
        margin-bottom: 8px;
      }
      #warnToast .toastTitle, #toastTitle, #lk-toast-title {
        font-size: 15px;
        font-weight: 700;
        color: #ef4444;
        letter-spacing: -0.01em;
        display: flex;
        align-items: center;
        gap: 6px;
      }
      #warnToast .toastTimer, #toastTimer, #lk-toast-timer {
        font-family: 'SF Mono', 'Fira Code', ui-monospace, Menlo, Consolas, monospace;
        font-size: 15px;
        font-weight: 700;
        color: #f59e0b;
        background: rgba(245, 158, 11, 0.12);
        padding: 3px 8px;
        border-radius: 6px;
        border: 1px solid rgba(245, 158, 11, 0.25);
      }
      #warnToast .toastBody, #toastBody, #lk-toast-body {
        font-size: 13.5px;
        color: #9ca3af;
        margin-bottom: 14px;
        line-height: 1.45;
      }
      #warnToast .toastBtns, #lk-warn-toast .toastBtns {
        display: flex;
        flex-direction: column;
        gap: 8px;
      }
      #warnToast .toastBtnsRow, #lk-warn-toast .toastBtnsRow {
        display: flex;
        gap: 8px;
      }
      #warnToast button.resume, #resumeBtn, #lk-resume-btn {
        width: 100%;
        background: #4f8ef7;
        color: #ffffff;
        border: none;
        padding: 11px 16px;
        border-radius: 8px;
        font-size: 14px;
        font-weight: 600;
        cursor: pointer;
        transition: all 0.15s ease;
        box-shadow: 0 2px 8px rgba(79, 142, 247, 0.35);
        font-family: inherit;
      }
      #warnToast button.resume:hover, #resumeBtn:hover, #lk-resume-btn:hover {
        background: #3b82f6;
        transform: translateY(-1px);
      }
      #warnToast button.dismiss, #dismissBtn, #lk-dismiss-btn {
        background: rgba(255, 255, 255, 0.05);
        border: 1px solid rgba(255, 255, 255, 0.18);
        color: #e5e7eb;
        flex: 1;
        padding: 9px 14px;
        border-radius: 8px;
        font-size: 13px;
        font-weight: 600;
        cursor: pointer;
        transition: all 0.15s ease;
        font-family: inherit;
      }
      #warnToast button.dismiss:hover, #dismissBtn:hover, #lk-dismiss-btn:hover {
        background: rgba(255, 255, 255, 0.12);
      }
      #warnToast button.exit, #exitViaToastBtn, #lk-exit-btn {
        background: rgba(239, 68, 68, 0.15);
        border: 1px solid rgba(239, 68, 68, 0.4);
        color: #fca5a5;
        flex: 1;
        padding: 9px 14px;
        border-radius: 8px;
        font-size: 13px;
        font-weight: 600;
        cursor: pointer;
        transition: all 0.15s ease;
        font-family: inherit;
      }
      #warnToast button.exit:hover, #exitViaToastBtn:hover, #lk-exit-btn:hover {
        background: #ef4444;
        color: #ffffff;
      }
      #warnToast .toastBar, #lk-warn-toast .toastBar {
        height: 4px;
        border-radius: 4px;
        background: rgba(255, 255, 255, 0.1);
        margin-top: 14px;
        overflow: hidden;
      }
      #warnToast .toastBarFill, #toastBarFill, #lk-toast-bar-fill {
        height: 100%;
        background: #ef4444;
        width: 100%;
        transition: width 1s linear;
      }

      /* ── Persistent Grace Pill (shown after Dismiss) ── */
      #gracePill, #lk-grace-pill {
        display: none;
        position: fixed;
        left: 50%;
        bottom: 22px;
        transform: translateX(-50%);
        align-items: center;
        gap: 12px;
        background: rgba(26, 29, 39, 0.96);
        border: 1.5px solid rgba(239, 68, 68, 0.7);
        border-radius: 999px;
        padding: 8px 12px 8px 18px;
        font-size: 13px;
        color: #f3f4f6;
        box-shadow: 0 10px 30px rgba(0, 0, 0, 0.55);
        z-index: 99998;
        cursor: pointer;
        white-space: nowrap;
        backdrop-filter: blur(12px);
        font-family: 'Segoe UI', system-ui, -apple-system, sans-serif;
        box-sizing: border-box;
      }
      #gracePill.show, #lk-grace-pill.show { display: flex; }
      #gracePill #pillTimer, #pillTimer, #lk-pill-timer {
        font-family: 'SF Mono', 'Fira Code', ui-monospace, Menlo, Consolas, monospace;
        font-weight: 700;
        color: #f59e0b;
        font-size: 13.5px;
      }
      #gracePill .pillDivider, #pillDivider, #lk-pill-divider {
        color: rgba(255, 255, 255, 0.2);
      }
      #gracePill button, #pillResumeBtn, #lk-pill-resume-btn {
        background: #4f8ef7;
        border: none;
        color: #ffffff;
        padding: 6px 14px;
        border-radius: 999px;
        font-size: 12px;
        font-weight: 600;
        cursor: pointer;
        transition: all 0.15s ease;
        font-family: inherit;
      }
      #gracePill button:hover, #pillResumeBtn:hover, #lk-pill-resume-btn:hover {
        background: #3b82f6;
      }

      /* ── Terminal Fullscreen Overlay (End of Session) ── */
      #lockOverlay {
        display: none;
        position: fixed;
        inset: 0;
        background: rgba(10, 12, 18, 0.88);
        backdrop-filter: blur(14px);
        z-index: 999999;
        align-items: center;
        justify-content: center;
        padding: 24px;
        font-family: 'Segoe UI', system-ui, -apple-system, sans-serif;
        box-sizing: border-box;
      }
      #lockOverlayCard {
        width: min(480px, 100%);
        padding: 36px 32px;
        border: 1px solid rgba(239, 68, 68, 0.45);
        border-radius: 18px;
        background: rgba(34, 38, 58, 0.98);
        color: #ffffff;
        box-shadow: 0 24px 80px rgba(0, 0, 0, 0.6);
        text-align: center;
      }
      #lockOverlayIcon {
        display: grid;
        width: 52px;
        height: 52px;
        margin: 0 auto 18px;
        place-items: center;
        border: 2px solid #ef4444;
        border-radius: 50%;
        color: #ef4444;
        font-size: 1.75rem;
        background: rgba(239, 68, 68, 0.12);
      }
      #lockOverlayTitle {
        font-size: 1.45rem;
        font-weight: 700;
        color: #ffffff;
        margin-bottom: 12px;
      }
      #lockOverlayMsg {
        color: #d1d5db;
        font-size: 0.95rem;
        line-height: 1.55;
        margin: 0;
      }
    `;
    document.head.appendChild(style);

    // ── Toast HTML (provides both demo IDs and lk- aliases) ──
    const toast = document.createElement('div');
    toast.id = 'warnToast';
    toast.innerHTML = `
      <div class="toastTop">
        <span class="toastTitle" id="toastTitle">⚠ Violation 1 of 3</span>
        <span class="toastTimer" id="toastTimer">2:00</span>
      </div>
      <div class="toastBody" id="toastBody">You switched away or exited fullscreen. Click "Resume Fullscreen" to continue, or the interview will end automatically when the timer runs out.</div>
      <div class="toastBtns">
        <button class="resume" id="resumeBtn">Resume Fullscreen</button>
        <div class="toastBtnsRow">
          <button class="dismiss" id="dismissBtn">Dismiss</button>
          <button class="exit" id="exitViaToastBtn">Exit Interview</button>
        </div>
      </div>
      <div class="toastBar"><div class="toastBarFill" id="toastBarFill"></div></div>
    `;
    document.body.appendChild(toast);

    // ── Grace Pill HTML ──
    const pill = document.createElement('div');
    pill.id = 'gracePill';
    pill.setAttribute('role', 'status');
    pill.setAttribute('aria-live', 'polite');
    pill.innerHTML = `
      <span id="pillTimer">2:00</span>
      <span class="pillDivider">·</span>
      <button id="pillResumeBtn">Resume Fullscreen</button>
    `;
    document.body.appendChild(pill);

    // ── Terminal Overlay HTML ──
    const overlay = document.createElement('div');
    overlay.id = 'lockOverlay';
    overlay.innerHTML = `
      <div id="lockOverlayCard">
        <div id="lockOverlayIcon">⛔</div>
        <h2 id="lockOverlayTitle">⛔ Interview ended</h2>
        <p id="lockOverlayMsg">You have reached the maximum number of violations. In a real interview this would be a genuine, non-recoverable end of session.</p>
      </div>
    `;
    document.body.appendChild(overlay);

    // ── Button Listeners ──
    document.getElementById('resumeBtn')?.addEventListener('click', () => {
      enterFullscreen().catch(() => _log('Resume fullscreen failed — try clicking Resume again.', 'violation'));
    });

    document.getElementById('dismissBtn')?.addEventListener('click', () => {
      _getToast().style.display = 'none';
      if (_graceInterval) {
        _showGracePill();
        _log('Candidate dismissed the warning banner — grace pill shown, countdown continues.', 'note');
      }
    });

    document.getElementById('pillResumeBtn')?.addEventListener('click', (e) => {
      e.stopPropagation();
      enterFullscreen().catch(() => _log('Resume fullscreen failed.', 'violation'));
    });

    document.getElementById('gracePill')?.addEventListener('click', (e) => {
      if (e.target === document.getElementById('pillResumeBtn')) return;
      _getPill()?.classList.remove('show');
      _getToast().style.display = 'block';
      _tickGraceWindow();
    });

    document.getElementById('exitViaToastBtn')?.addEventListener('click', () => {
      if (_graceInterval) {
        clearInterval(_graceInterval);
        _graceInterval = null;
      }
      _endInterview('candidate_exit', 'Candidate chose to exit the interview from the warning banner.');
    });
  }

  // ── Event Handlers ───────────────────────────────────────────────

  function _onFullscreenChange() {
    const isFs = !!document.fullscreenElement;
    if (!isFs && _active) {
      if (_inStartupGrace()) {
        _log('Fullscreen flicker ignored — within startup grace.', 'note');
        return;
      }
      _recordViolation('Fullscreen exited (Esc, F11, or manual exit).');
    } else if (isFs) {
      _checkResumeFromGrace();
    }
  }

  function _onVisibilityChange() {
    if (!_active) return;
    if (document.hidden) {
      if (_inStartupGrace()) {
        _log('Visibility change ignored — within startup grace.', 'note');
        return;
      }
      _log('Tab hidden — starting Debounce Window (2s).');
      _startDebounceWindow('Tab switched away or window minimized (past Debounce Window).');
    } else {
      _cancelDebounceWindow();
      _checkResumeFromGrace();
    }
  }

  function _onBlur() {
    if (!_active) return;
    if (_inStartupGrace()) {
      _log('Focus loss ignored — within startup grace right after entering fullscreen.', 'note');
      return;
    }
    _log('Window lost focus — starting Debounce Window (2s).');
    _blurTimer = setTimeout(() => {
      _blurTimer = null;
      if (document.hasFocus()) return;
      _recordViolation('Sustained focus loss (Alt+Tab / Win+D / app switch) — past Debounce Window.');
    }, DEBOUNCE_MS);
  }

  function _onFocus() {
    if (_blurTimer) {
      clearTimeout(_blurTimer);
      _blurTimer = null;
      _log('Regained focus before Debounce Window expired.', 'info');
    }
    _checkResumeFromGrace();
  }

  function _onResize() {
    const w = window.innerWidth, h = window.innerHeight;
    if (!_active || !document.fullscreenElement) return;
    if (_inStartupGrace()) {
      _expectedWidth = w;
      _expectedHeight = h;
      return;
    }
    const delta = Math.abs(w - _expectedWidth) + Math.abs(h - _expectedHeight);
    if (delta > 40) {
      _recordViolation(`Window size changed unexpectedly while in fullscreen (possible snap/split view): ${_expectedWidth}x${_expectedHeight} → ${w}x${h}.`);
      _expectedWidth = w;
      _expectedHeight = h;
    }
  }

  function _onKeydown(e) {
    if (!_active) return;
    const k = e.key.toLowerCase();
    const ctrl = e.ctrlKey || e.metaKey;

    if (e.key === 'Escape') {
      _log('Esc pressed — browser will exit fullscreen regardless of preventDefault().');
      return;
    }

    // Copy / Paste / Cut / Select all
    if (ctrl && ['c', 'v', 'x', 'a'].includes(k)) {
      e.preventDefault();
      _log(`Blocked: Ctrl+${k.toUpperCase()}`);
      return;
    }

    // DevTools
    if (e.key === 'F12' || (ctrl && e.shiftKey && ['i', 'j', 'c'].includes(k))) {
      e.preventDefault();
      _log('Blocked: DevTools shortcut');
      return;
    }

    // View source, print, new window
    if (ctrl && k === 'u') { e.preventDefault(); _log('Blocked: Ctrl+U (view source)'); return; }
    if (ctrl && k === 'p') { e.preventDefault(); _log('Blocked: Ctrl+P (print)'); return; }
    if (ctrl && k === 'n') { e.preventDefault(); _log('Blocked: Ctrl+N (new window)'); return; }

    // New tab / Tab switch
    if (ctrl && k === 't') {
      e.preventDefault();
      _log('Ctrl+T pressed — attempted to block, but most browsers open a new tab anyway. Caught via visibilitychange if it succeeds.', 'note');
      return;
    }
    if (ctrl && k === 'tab') {
      e.preventDefault();
      _log('Ctrl+Tab pressed — attempted to block, but most browsers switch tabs anyway. Caught via visibilitychange if it succeeds.', 'note');
      return;
    }

    // F11 (native fullscreen toggle)
    if (e.key === 'F11') {
      e.preventDefault();
      _log('Blocked: F11 (native fullscreen toggle)');
      return;
    }

    // PrintScreen
    if (e.key === 'PrintScreen') {
      _log('PrintScreen pressed — logged only, the captured image itself cannot be blocked.', 'note');
      return;
    }
  }

  function _onContextMenu(e) {
    if (!_active) return;
    e.preventDefault();
    _log('Blocked: right-click context menu');
  }

  function _addListeners() {
    if (_listenersAdded) return;
    document.addEventListener('fullscreenchange', _onFullscreenChange);
    document.addEventListener('visibilitychange', _onVisibilityChange);
    window.addEventListener('blur',              _onBlur);
    window.addEventListener('focus',             _onFocus);
    window.addEventListener('resize',            _onResize);
    document.addEventListener('keydown',         _onKeydown);
    document.addEventListener('contextmenu',     _onContextMenu);
    _listenersAdded = true;
  }

  function _removeListeners() {
    if (!_listenersAdded) return;
    document.removeEventListener('fullscreenchange', _onFullscreenChange);
    document.removeEventListener('visibilitychange', _onVisibilityChange);
    window.removeEventListener('blur',              _onBlur);
    window.removeEventListener('focus',             _onFocus);
    window.removeEventListener('resize',            _onResize);
    document.removeEventListener('keydown',         _onKeydown);
    document.removeEventListener('contextmenu',     _onContextMenu);
    _listenersAdded = false;
  }

  // ── Public API ───────────────────────────────────────────────────

  /**
   * activate(sessionId, onAutoEnd)
   *   sessionId  — active interview session UUID
   *   onAutoEnd  — optional callback(reasonCode, logMsg) called when lockdown
   *                auto-ends the interview (cap exceeded, grace expired, exit).
   */
  async function activate(sid, onAutoEnd) {
    _sessionId          = sid;
    _onAutoEnd          = onAutoEnd || null;
    _interviewEnded     = false;
    _violationCount     = 0;
    _lastViolationAt    = 0;

    _injectUI();
    _addListeners();

    // If not already in fullscreen, try entering it now
    if (!document.fullscreenElement) {
      try {
        await enterFullscreen();
      } catch (err) {
        _log('activate: fullscreen not active, monitoring will enforce fullscreen upon candidate interaction.');
      }
    }

    _active             = true;
    _expectedWidth      = window.innerWidth;
    _expectedHeight     = window.innerHeight;
    _startupGraceUntil  = Date.now() + STARTUP_GRACE_MS;

    _log('Lockdown monitoring activated for session ' + sid);

    // If candidate is somehow not in fullscreen at activation time, show warning toast immediately
    if (!document.fullscreenElement) {
      _startGraceWindowToast();
    }
  }

  /**
   * deactivate()
   *   Called when interview ends normally or is terminated.
   */
  function deactivate() {
    _active = false;
    _hideToast();
    _removeListeners();
    _stopTitleFlash();
    exitFullscreen();
    if (_debounceTimer) { clearTimeout(_debounceTimer); _debounceTimer = null; }
    if (_blurTimer)     { clearTimeout(_blurTimer);     _blurTimer = null; }
    document.title = ORIGINAL_TITLE;
    _log('Lockdown deactivated.');
  }

  function isArmed() {
    return _active;
  }

  function getViolationCount() {
    return _violationCount;
  }

  // Self-inject UI on DOM ready so elements exist early
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', _injectUI);
  } else {
    _injectUI();
  }

  return {
    activate,
    deactivate,
    enterFullscreen,
    exitFullscreen,
    requestNotifyPermission,
    isArmed,
    getViolationCount,
  };

})();
