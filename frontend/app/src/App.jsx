import { useInterviewEngine } from './hooks/useInterviewEngine';
import BotPanel from './components/BotPanel';
import CandidatePipVideo from './components/CandidatePipVideo';
import RecordingBadge from './components/RecordingBadge';
import RecordingCanvas from './components/RecordingCanvas';
import TopBar from './components/TopBar';
import Timer from './components/Timer';
import PhaseProgressBar from './components/PhaseProgressBar';
import MicStatusPill from './components/MicStatusPill';
import LoadingOverlay from './components/LoadingOverlay';
import SubtitleDisplay from './components/SubtitleDisplay';
import IntegrityWarningBanner from './components/IntegrityWarningBanner';
import WarnToast from './components/WarnToast';
import LockOverlay from './components/LockOverlay';
import ConflictModal from './components/ConflictModal';
import ReconnectToast from './components/ReconnectToast';
import EndInterviewButton from './components/EndInterviewButton';
import SetupScreen from './components/SetupScreen';
import InterviewEndedScreen from './components/InterviewEndedScreen';
import ConsentModal from './components/ConsentModal';

// App.jsx — root component. Wires useInterviewEngine's snapshot/refs/actions
// into every UI piece; holds no state or logic of its own.
//
// The original page kept every element always mounted and toggled
// visibility via style.display — this mirrors that structure so the
// ported engine (InterviewEngine) drives the same always-present DOM.
export default function App() {
  const { snapshot, refs, actions } = useInterviewEngine();

  return (
    <>
      <BotPanel
        state={
          snapshot.micDotClass === 'speaking'
            ? 'speaking'
            : snapshot.micDotClass === 'listening'
            ? 'listening'
            : snapshot.micDotClass === 'thinking'
            ? 'thinking'
            : 'idle'
        }
        micLevel={snapshot.micLevel ?? 0}
        text={
          snapshot.micDotClass === 'speaking'
            ? (snapshot.transcriptText || '')
            : (snapshot.micPartial || '')
        }
        speaker={snapshot.micDotClass === 'speaking' ? 'ai' : 'you'}
      />
      <CandidatePipVideo snapshot={snapshot} camVideoRef={refs.camVideoRef} />
      <RecordingBadge snapshot={snapshot} />
      <RecordingCanvas recCanvasRef={refs.recCanvasRef} />
      <TopBar snapshot={snapshot} />
      <Timer snapshot={snapshot} />
      <PhaseProgressBar snapshot={snapshot} />
      <MicStatusPill snapshot={snapshot} />
      <LoadingOverlay snapshot={snapshot} />
      <SubtitleDisplay snapshot={snapshot} />
      <IntegrityWarningBanner snapshot={snapshot} />
      <WarnToast snapshot={snapshot} actions={actions} />
      <LockOverlay snapshot={snapshot} />
      <ConflictModal snapshot={snapshot} actions={actions} />
      <ReconnectToast snapshot={snapshot} actions={actions} />
      <EndInterviewButton snapshot={snapshot} onClick={actions.endInterview} />

      <SetupScreen snapshot={snapshot} refs={refs} actions={actions} />
      <InterviewEndedScreen snapshot={snapshot} />
      <ConsentModal snapshot={snapshot} actions={actions} />
    </>
  );
}