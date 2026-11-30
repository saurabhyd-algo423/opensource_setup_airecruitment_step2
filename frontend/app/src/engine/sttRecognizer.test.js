import assert from 'node:assert/strict';
import test from 'node:test';
import { hasRecentVadSpeech } from './sttRecognizer.js';

test('rejects transcripts when connected VAD has not recently detected speech', () => {
  const engine = { _vadConnected: true, _lastVadSpeechMs: 10_000 };

  assert.equal(hasRecentVadSpeech(engine, 12_499), true);
  assert.equal(hasRecentVadSpeech(engine, 12_501), false);
  assert.equal(hasRecentVadSpeech({ _vadConnected: true, _lastVadSpeechMs: 0 }, 10_000), false);
});

test('does not block STT when the VAD connection is unavailable', () => {
  assert.equal(hasRecentVadSpeech({ _vadConnected: false, _lastVadSpeechMs: 0 }, 10_000), true);
});
