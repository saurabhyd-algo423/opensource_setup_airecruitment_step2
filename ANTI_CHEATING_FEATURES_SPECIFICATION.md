# Anti-Cheating and Interview Integrity Features

## 1. Face and Camera Integrity Monitoring

The interview uses MediaPipe Face Landmarker to monitor the candidate's camera feed in the browser.

It detects:

- **No face detected:** The candidate is not visible or the camera is blocked.
- **Multiple faces detected:** More than one person appears in the camera frame.
- **Candidate looking away:** The candidate's head remains turned away from the screen for a sustained period.

The system does not flag a single failed frame. It waits for a configured duration to reduce false positives caused by blinking, movement, lighting changes, or brief camera issues.

These events:

- Display a warning to the candidate.
- Are recorded in the interview integrity log.
- Appear in the evaluation report with their timestamp, duration, category, and interview phase.
- Do not currently auto-end the interview by themselves.

## 2. Fullscreen and Tab-Switch Monitoring

The interview is expected to run in fullscreen mode. The system monitors:

- Exiting fullscreen using `Esc` or `F11`.
- Switching to another browser tab or window.
- Minimizing the browser.
- Using application-switching shortcuts such as `Alt+Tab` or `Win+Tab`.
- Resizing or snapping the browser window.
- Visibility and focus loss.

The system also blocks common shortcuts where the browser permits it, including copy, paste, cut, print, view-source, and developer-tools shortcuts. Browser security restrictions mean that shortcuts such as `Ctrl+Tab` cannot be blocked reliably in every browser.

The violation policy is:

- Brief or accidental focus loss is ignored using a debounce period.
- Duplicate events from the same action are merged using a cooldown period.
- Violations 1 and 2 display warnings and start a grace-period countdown.
- The third confirmed violation automatically ends and submits the interview.
- The backend independently validates the violation limit, so the candidate cannot rely only on client-side controls.

Important distinction: fullscreen exit, tab switching, window blur, and visibility loss are different browser signals, but they are currently treated as tab-lockdown violations.

## 3. Page Refresh and Session Resumption

If the candidate refreshes the page or temporarily loses the connection:

- The current interview session is preserved.
- The candidate can resume from the last unanswered question or current interview phase.
- The interview timer is adjusted so the disconnection period is not incorrectly counted.
- The reconnection is recorded in the integrity report as a **Page Refresh** or **Reconnect** event.
- The candidate receives a notification explaining how many resumptions remain.

The current policy allows two reconnections. A third reconnection attempt automatically ends and submits the interview.

The system also detects:

- A session being opened on another device or browser tab.
- Returning after the reconnect grace period has expired.

## 4. Late Joining and Reconnection Timeout

The candidate must join within the configured allowed time after the interview session becomes available.

If the candidate does not join within three minutes of the scheduled interview start time, the interview is automatically closed and marked as not completed.

For reconnections, use separate wording:

> If the candidate disconnects during the interview and does not return within the configured reconnection grace period, the interview is automatically finalized and cannot be resumed.

The three-minute late-join rule and the reconnect timeout should be treated as separate rules unless they intentionally use the same timer.

## 5. Integrity Report

Every integrity event should include:

- Timestamp.
- Elapsed interview time.
- Event category.
- Event description.
- Duration, where applicable.
- Interview phase.
- Whether it was a warning, violation, reconnection, or automatic termination.
- The final termination reason, if the interview ended automatically.

## 6. Additional Requirements to Define

The implementation should also define:

- What happens when camera or microphone permission is denied.
- What happens when the camera disconnects during the interview.
- Whether face flags are warnings only or contribute to the termination policy.
- How false positives can be reviewed by recruiters.
- Whether integrity events are stored server-side rather than trusted only from the browser.
- What happens if the browser crashes or the network is unavailable.
- Whether the candidate receives a clear final message explaining why the interview ended.
- Privacy and consent wording for camera monitoring and recording.

## Terminology Correction

Use **"sustained 30 seconds"**, not **"sunstained 30 s."**

The exact duration should match the configured MediaPipe threshold and the duration recorded by the report-generation logic.
