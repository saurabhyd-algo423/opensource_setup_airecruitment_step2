// SubtitleDisplay.jsx — live captions for whatever the AI avatar is currently
// speaking (text streamed in via avatarSession.js / sseStream.js).
export default function SubtitleDisplay({ snapshot }) {
  return (
    <div id="subtitle-container">
      {snapshot.subtitleText && (
        // key={text} forces a fresh element per sentence so the CSS fade-in
        // (subFadeIn, which only plays on mount) replays for every new line —
        // matching the original innerHTML-replacement behavior.
        <div key={snapshot.subtitleText} className="subtitle-line">{snapshot.subtitleText}</div>
      )}
    </div>
  );
}
