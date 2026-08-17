async function req(path, opts) {
  const res = await fetch(path, opts);
  if (!res.ok) throw new Error(`${path}: ${res.status}`);
  return res.json();
}

export const api = {
  listScenes: () => req('/scenes'),
  createScene: (name, description) =>
    req('/scenes', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name, description }),
    }),
  deleteScene: (name) => req(`/scenes/${name}`, { method: 'DELETE' }),
  rerenderScene: (name) => req(`/scenes/${name}/render`, { method: 'POST' }),
  cancelScene: (name) => req(`/scenes/${name}/cancel`, { method: 'POST' }),

  listSequences: () => req('/sequences'),
  setSequence: (name, scenes) =>
    req(`/sequences/${name}`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ scenes }),
    }),
  deleteSequence: (name) => req(`/sequences/${name}`, { method: 'DELETE' }),
  playSequence: (name) => req(`/sequences/${name}/play`, { method: 'POST' }),

  listMerges: () => req('/merges'),

  sendChat: (message) =>
    req('/chat', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ message }),
    }),
  getChatJob: (jobId) => req(`/chat/${jobId}`),
  confirmChatJob: (jobId, decision, message) =>
    req(`/chat/${jobId}/confirm`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ decision, message }),
    }),

  videoUrl: (name, updatedAt) => `/scenes/${name}/video?t=${updatedAt}`,
  thumbnailUrl: (name, updatedAt) => `/scenes/${name}/thumbnail?t=${updatedAt}`,
  mergeVideoUrl: (name, updatedAt) => `/merges/${name}/video?t=${updatedAt}`,
  sequencePreviewUrl: (name, updatedAt) => `/sequences/${name}/preview_video?t=${updatedAt}`,
};
