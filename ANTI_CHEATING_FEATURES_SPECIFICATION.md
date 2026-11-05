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
- A continuous condition is shown as one interval from detection to recovery, even when other integrity events occur in between.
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

Tab switches and fullscreen exits are advisory events:

- Every detected tab switch and fullscreen exit is recorded in the evaluation report.
- The candidate sees: **“You have exited fullscreen. Please return to fullscreen to continue.”**
- The candidate can return to fullscreen using the reminder button.
- These events never end the interview, regardless of how often they occur.

Tab switches and fullscreen exits are recorded as separate event types. Switching tabs does not stop the interview recording.

## 3. Page Refresh and Session Resumption

If the candidate refreshes the page or temporarily loses the connection:

- The current interview session is preserved, with no reconnect grace period or reconnect-count limit.
- The page returns to setup; the candidate re-enters their ID, grants the required permissions, and starts again to resume the active session.
- The interview timer is adjusted so the disconnection period is not incorrectly counted.
- The refresh and subsequent reconnection are recorded in the integrity report.
- The candidate sees: **“You refreshed the page. We are resuming your interview from where you left off.”**

The system continues to detect:

- A session being opened on another device or browser tab.

## 4. Late Joining and Reconnection Timeout

The candidate must join within the configured allowed time after the interview session becomes available.

If the candidate does not join within three minutes of the scheduled interview start time, the interview is automatically closed and marked as not completed.

Page refreshes and reconnections do not expire and do not end the interview. Any scheduled late-join policy is separate and must not be applied to an active interview refresh.

The three-minute late-join rule and the reconnect timeout should be treated as separate rules unless they intentionally use the same timer.

## 5. Integrity Report

Every integrity event should include:

- Timestamp.
- Elapsed interview time.
- Event category.
- Event description.
- Duration, where applicable.
- Interview phase.
- Whether it was a camera flag, tab switch, fullscreen exit, page refresh, or reconnection.
- A tab switch, fullscreen exit, or page refresh is never an automatic interview termination reason.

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
