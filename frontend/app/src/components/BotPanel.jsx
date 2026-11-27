import AvatarVideo from '../../../../src/components/AvatarVideo.jsx';
import './BotPanel.css';

const LABELS = {
  speaking: 'AI is speaking\u2026',
  listening: 'Listening\u2026 your turn.',
  thinking: 'Thinking\u2026',
};

export default function BotPanel({
  state = 'idle',
  micLevel = 0,
  text = '',
  speaker = 'ai',
}) {
  const currentState = ['speaking', 'listening', 'thinking', 'idle'].includes(state)
    ? state
    : 'idle';

  const labelText = LABELS[currentState] || '';
  const clampedMicLevel = Math.max(4, Math.min(100, Number(micLevel) || 0));
  const hasText = Boolean(text && text.trim());
  const isYou = speaker === 'you';

  return (
    <div className={`bot-panel bot-panel--${currentState}`}>
      <div className="bot-avatar-wrap">
        <div className="bot-ring bot-ring--1" />
        <div className="bot-ring bot-ring--2" />
        <div className="bot-ring bot-ring--3" />
        <div className="bot-avatar">
          <AvatarVideo isSpeaking={currentState === 'speaking'} />
        </div>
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
        {currentState === 'listening' && (
          <div className="bot-vol" aria-hidden="true">
            <svg
              className="bot-vol-icon"
              viewBox="0 0 24 24"
              fill="none"
              stroke="currentColor"
              strokeWidth="2"
              strokeLinecap="round"
              strokeLinejoin="round"
            >
              <rect x="9" y="3" width="6" height="11" rx="3" />
              <path d="M5 11a7 7 0 0 0 14 0M12 18v3" />
            </svg>
            <div className="bot-vol-track">
              <div
                className="bot-vol-fill"
                style={{ width: `${clampedMicLevel}%` }}
              />
            </div>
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

      {hasText && (
        <div className="bot-transcript">
          <p className="bot-transcript-text">
            <b
              className={`bot-transcript-prefix ${
                isYou ? 'bot-transcript-prefix--you' : 'bot-transcript-prefix--ai'
              }`}
            >
              {isYou ? 'You:' : 'AI:'}
            </b>
            <span
              className={
                isYou ? 'bot-transcript-body--you' : 'bot-transcript-body--ai'
              }
            >
              {text}
            </span>
          </p>
        </div>
      )}
    </div>
  );
}

