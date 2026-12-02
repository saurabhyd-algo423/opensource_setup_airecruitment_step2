import { useEffect, useRef } from 'react';
import AvatarVideo from './AvatarVideo.jsx';
import CandidatePipVideo from './CandidatePipVideo.jsx';
import './BotPanel.css';

const CHIP_LABELS = {
  speaking: 'Speaking',
  listening: 'Listening',
  thinking: 'Thinking\u2026',
};

export default function BotPanel({
  state = 'idle',
  micLevel = 0,
  text = '',
  speaker = 'ai',
  question = '',
  answer = '',
  snapshot,
  camVideoRef,
}) {
  const currentState = ['speaking', 'listening', 'thinking', 'idle'].includes(state)
    ? state
    : 'idle';

  const labelText = CHIP_LABELS[currentState] || '';
  const clampedMicLevel = Math.max(4, Math.min(100, Number(micLevel) || 0));
  const answerBodyRef = useRef(null);
  const answerText = answer || '';
  const hasAnswer = Boolean(answerText.trim());
  const answerStatus =
    currentState === 'listening'
      ? 'Listening\u2026'
      : currentState === 'thinking'
        ? 'Processing\u2026'
        : '';

  useEffect(() => {
    if (answerBodyRef.current) {
      answerBodyRef.current.scrollTop = answerBodyRef.current.scrollHeight;
    }
  }, [answerText]);

  return (
    <div className={`bot-panel bot-panel--${currentState}`}>
      <div className="bot-col-left">
        <div className="bot-avatar-area">
          <div className="bot-avatar-wrap">
            <div className="bot-ring bot-ring--1" />
            <div className="bot-ring bot-ring--2" />
            <div className="bot-ring bot-ring--3" />
            <div className="bot-avatar">
              <AvatarVideo isSpeaking={currentState === 'speaking'} />
            </div>
            {currentState !== 'idle' && (
              <div className="bot-status-chip" aria-live="polite">
                <span className="bot-status-dot" aria-hidden="true" />
                {currentState === 'speaking' && (
                  <span className="bot-chip-bars" aria-hidden="true">
                    <i className="bot-chip-bar" />
                    <i className="bot-chip-bar" />
                    <i className="bot-chip-bar" />
                  </span>
                )}
                <span className="bot-status-text">{labelText}</span>
              </div>
            )}
            <div className="bot-tile-label">AI Interviewer</div>
            {currentState !== 'idle' && (
              <div className="bot-badge">
                {currentState === 'speaking' && (
                  <svg
                    className="bot-badge-icon"
                    viewBox="0 0 24 24"
                    fill="none"
                    stroke="currentColor"
                    strokeWidth="2"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    aria-hidden="true"
                  >
                    <path d="M4 9v6h4l5 4V5L8 9H4zM16.5 8.5a5 5 0 0 1 0 7M19 6a8.5 8.5 0 0 1 0 12" />
                  </svg>
                )}
                {currentState === 'listening' && (
                  <svg
                    className="bot-badge-icon"
                    viewBox="0 0 24 24"
                    fill="none"
                    stroke="currentColor"
                    strokeWidth="2"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    aria-hidden="true"
                  >
                    <rect x="9" y="3" width="6" height="11" rx="3" />
                    <path d="M5 11a7 7 0 0 0 14 0M12 18v3" />
                  </svg>
                )}
                {currentState === 'thinking' && (
                  <svg
                    className="bot-badge-icon"
                    viewBox="0 0 24 24"
                    fill="none"
                    stroke="currentColor"
                    strokeWidth="2"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    aria-hidden="true"
                  >
                    <path d="M9 4a3 3 0 0 0-3 3 3 3 0 0 0-2 5 3 3 0 0 0 6 1V5a3 3 0 0 0-3-1zM15 4a3 3 0 0 1 3 3 3 3 0 0 1 2 5 3 3 0 0 1-6 1" />
                  </svg>
                )}
              </div>
            )}
          </div>
        </div>

        <div className="bot-indicator">
          {currentState === 'speaking' && (
            <div className="bot-wave" aria-hidden="true">
              <i className="bot-wave-bar" />
              <i className="bot-wave-bar" />
              <i className="bot-wave-bar" />
              <i className="bot-wave-bar" />
              <i className="bot-wave-bar" />
              <i className="bot-wave-bar" />
              <i className="bot-wave-bar" />
            </div>
          )}
          {currentState === 'thinking' && (
            <div className="bot-dots" aria-hidden="true">
              <i className="bot-dot" />
              <i className="bot-dot" />
              <i className="bot-dot" />
            </div>
          )}
        </div>

        <div className="bot-label" aria-live="polite">
          {labelText}
        </div>

        <div className={`bot-card bot-card--question${currentState === 'speaking' ? ' on' : ''}`}>
          <div className="bot-card-header">
            <span className="bot-card-title">
              <span className="bot-card-dot" aria-hidden="true" />
              Current question
            </span>
          </div>
          <div className="bot-card-body bot-card-body--question">
            {question || ''}
          </div>
        </div>
      </div>

      <div className="bot-col-right">
        <CandidatePipVideo
          snapshot={snapshot}
          camVideoRef={camVideoRef}
          isListening={currentState === 'listening'}
          micLevel={clampedMicLevel}
        />
        <div className={`bot-card bot-card--answer${currentState === 'listening' ? ' on' : ''}`}>
          <div className="bot-card-header">
            <span className="bot-card-title">
              <span className="bot-card-dot" aria-hidden="true" />
              Your answer
            </span>
            {answerStatus && <span className="bot-card-status">{answerStatus}</span>}
          </div>
          <div ref={answerBodyRef} className="bot-card-body bot-card-body--answer">
            {hasAnswer ? (
              answerText
            ) : (
              <span className="bot-card-placeholder">
                Your words will appear here as you speak.
              </span>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}

