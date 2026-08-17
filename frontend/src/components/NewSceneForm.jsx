import { useState } from 'react';

const NAME_RE = /^[a-z0-9_-]+$/;

export default function NewSceneForm({ onCreate }) {
  const [name, setName] = useState('');
  const [description, setDescription] = useState('');
  const [submitting, setSubmitting] = useState(false);

  async function submit() {
    if (!name.trim() || !description.trim()) {
      alert('name and description required');
      return;
    }
    if (!NAME_RE.test(name.trim())) {
      alert('scene name must match [a-z0-9_-]+');
      return;
    }
    setSubmitting(true);
    try {
      await onCreate(name.trim(), description.trim());
      setName('');
      setDescription('');
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="new-scene">
      <input
        placeholder="scene name (a-z0-9_-)"
        value={name}
        onChange={(e) => setName(e.target.value)}
      />
      <button onClick={submit} disabled={submitting}>
        {submitting ? 'Queuing…' : 'Generate'}
      </button>
      <textarea
        rows={2}
        placeholder="Describe the animation…"
        value={description}
        onChange={(e) => setDescription(e.target.value)}
      />
    </div>
  );
}
