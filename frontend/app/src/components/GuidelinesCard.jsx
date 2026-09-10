// GuidelinesCard.jsx — static list of interview instructions shown on the
// pre-interview SetupScreen. No props — purely presentational.
export default function GuidelinesCard() {
  return (
    <div id="guidelines-card">
      <h3>Interview Guidelines</h3>
      <ul className="guidelines-list">
        <li><strong>AI-Interview:</strong> This interview is conducted using an AI-powered interview platform.</li>
        <li><strong>Check your setup:</strong> Ensure your camera and microphone are working properly before starting.</li>
        <li><strong>Find a quiet place:</strong> Minimize background noise and distractions to ensure a smooth conversation.</li>
        <li><strong>Speak clearly:</strong> The AI needs to hear your answers clearly to evaluate them accurately.</li>
        <li><strong>Pacing:</strong> Allow the AI to finish its questions. You can interrupt if needed, but it's best to wait until it finishes speaking.</li>
        <li><strong>Time management:</strong> Keep an eye on the timer at the top left. The interview will automatically conclude when time is up.</li>
      </ul>
    </div>
  );
}
