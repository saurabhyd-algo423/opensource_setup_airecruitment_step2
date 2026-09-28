import { useEffect, useRef, useState } from 'react';
import { InterviewEngine } from '../engine/InterviewEngine.js';

/**
 * Bridges the imperative InterviewEngine (WebRTC/STT/VAD/MediaRecorder — a
 * faithful port of the original interview.js) into React: one engine
 * instance per mount, its snapshot pushed into state on every change, plus
 * the video/canvas refs the engine needs direct DOM handles for.
 */
export function useInterviewEngine() {
  const engineRef = useRef(null);
  if (!engineRef.current) engineRef.current = new InterviewEngine();
  const engine = engineRef.current;

  const avatarVideoRef = useRef(null);
  const camVideoRef = useRef(null);
  const setupCamVideoRef = useRef(null);
  const recCanvasRef = useRef(null);

  const [snapshot, setSnapshot] = useState(engine.snapshot);

  useEffect(() => {
    engine.attachRefs({
      avatarVideo: avatarVideoRef,
      camVideo: camVideoRef,
      setupCamVideo: setupCamVideoRef,
      recCanvas: recCanvasRef,
    });
    return engine.subscribe(setSnapshot);
  }, [engine]);

  return {
    snapshot,
    refs: { avatarVideoRef, camVideoRef, setupCamVideoRef, recCanvasRef },
    actions: {
      requestStartInterview: (resumeId) => engine.requestStartInterview(resumeId),
      confirmConsent: () => engine.confirmConsent(),
      declineConsent: () => engine.declineConsent(),
      startInterview: (resumeId) => engine.startInterview(resumeId),
      endInterview: () => engine.endInterview(),
      toggleSetupCamera: () => engine.toggleSetupCamera(),
      toggleSetupMic: () => engine.toggleSetupMic(),
      retrySetupDevices: () => engine.retrySetupDevices(),
      resumeLockdownFullscreen: () => engine._lockdownResume(),
      exitViaLockdownToast: () => engine._lockdownExitViaToast(),
      closeConflictModal: () => engine.closeConflictModal(),
      retryStartInterviewFromConflict: () => engine.retryStartInterviewFromConflict(),
      dismissReconnectToast: () => engine.dismissReconnectToast(),
    },
  };
}