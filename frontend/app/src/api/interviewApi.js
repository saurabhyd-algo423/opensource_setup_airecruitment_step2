/**
 * interviewApi.js — one function per backend endpoint this app calls.
 * Backend contracts are unchanged (routes_avatar.py / routes_interview.py);
 * this module only centralizes the fetch calls that used to be scattered
 * across interview.js.
 */

async function getJson(url, opts) {
  const res = await fetch(url, opts);
  return res.json();
}

function postJson(url, body) {
  return getJson(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
}

export const interviewApi = {
  getConfig: () => getJson('/api/config'),

  synthesizeTts: async (text, session_id, voice_id) => {
    const res = await fetch('/api/tts/synthesize', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text, session_id, voice_id }),
    });
    if (!res.ok) {
      const error = await res.json().catch(() => ({}));
      throw new Error(error.error || `TTS request failed (${res.status})`);
    }
    return res.arrayBuffer();
  },

  getSpeechToken: (force = false) =>
    getJson(force ? '/api/getSpeechToken?force=1' : '/api/getSpeechToken'),

  startInterview: async (resume_id, connection_id, consent_timestamp) => {
    const res = await fetch('/api/startInterview', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        resume_id,
        connection_id,
        consent: {
          agreed: true,
          timestamp: consent_timestamp || new Date().toISOString(),
        },
      }),
    });
    const data = await res.json().catch(() => ({}));
    return { status: res.status, data };
  },

  semanticVad: (text, is_final = true) =>
    postJson('/api/semanticVad', { text, is_final }),

  analyzeCandidate: (session_id, partial_text) =>
    postJson('/api/analyzeCandidate', { session_id, partial_text }),

  notifyInterrupt: (payload) =>
    postJson('/api/notifyInterrupt', payload).catch(() => {}),

  sessionStatus: async (session_id, connection_id) => {
    const params = new URLSearchParams({ session_id, connection_id });
    const res = await fetch(`/api/sessionStatus?${params}`);
    const data = await res.json().catch(() => ({}));
    return { status: res.status, data };
  },

  saveTranscription: (session_id, save_reason, recording_timestamp) =>
    postJson('/api/saveTranscription', { session_id, save_reason, recording_timestamp }),

  saveTranscriptionBeacon: (session_id, save_reason, recording_timestamp) =>
    navigator.sendBeacon(
      '/api/saveTranscription',
      new Blob([JSON.stringify({ session_id, save_reason, recording_timestamp })], { type: 'application/json' })
    ),

  uploadRecording: (formData, keepalive = false) =>
    fetch('/api/uploadRecording', { method: 'POST', body: formData, keepalive }),

  uploadRecordingBlock: (formData) =>
    fetch('/api/uploadRecordingBlock', { method: 'POST', body: formData }),

  getRecordingSasToken: (session_id, recording_id) =>
    postJson('/api/getRecordingSasToken', { session_id, recording_id }),

  completeRecording: (payload) =>
    postJson('/api/completeRecording', payload),

  completeRecordingBeacon: (payload) =>
    navigator.sendBeacon(
      '/api/completeRecording',
      new Blob([JSON.stringify(payload)], { type: 'application/json' })
    ),

  finalizeInterview: (session_id) => postJson('/api/finalizeInterview', { session_id }),

  disconnectBeacon: (session_id, connection_id) =>
    navigator.sendBeacon(
      '/api/sessionDisconnect',
      new Blob([JSON.stringify({ session_id, connection_id })], { type: 'application/json' })
    ),

  integrityFlag: (payload) => postJson('/api/integrityFlag', payload).catch(() => {}),

  reportIntegrityEvent: async (payload, keepalive = false) => {
    const res = await fetch('/api/reportViolation', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
      keepalive,
    });
    const data = await res.json().catch(() => ({}));
    return { status: res.status, data };
  },

  /** Raw streaming POST — caller reads response.body via a ReadableStream reader. */
  postStream: (url, body) =>
    fetch(url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    }),
};