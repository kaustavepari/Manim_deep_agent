import { useState } from 'react';
import { createPortal } from 'react-dom';

const NAME_RE = /^[a-z0-9_-]+$/;

// Portal-based (see ConfirmModal.jsx for why: native dialogs aren't reliable
// in every browser/webview context this app gets viewed in) picker for
// "add this scene to a sequence" — pick an existing named group or type a
// new one, both funnel through the same onPick(name) callback.
export default function SequencePicker({ sequences, onPick, onCancel }) {
  const [newName, setNewName] = useState('');
  const [error, setError] = useState('');

  function createAndPick() {
    const name = newName.trim();
    if (!NAME_RE.test(name)) {
      setError('name must match [a-z0-9_-]+');
      return;
    }
    onPick(name);
  }

  return createPortal(
    <div className="modal-overlay" onClick={onCancel}>
      <div className="modal" onClick={(e) => e.stopPropagation()}>
        <div className="modal-message">Add to sequence</div>
        {sequences.length > 0 && (
          <div className="picker-list">
            {sequences.map((s) => (
              <button key={s.name} className="secondary picker-row" onClick={() => onPick(s.name)}>
                {s.name}
                <span className="card-meta">
                  {' '}
                  ({s.scenes.length} scene{s.scenes.length === 1 ? '' : 's'})
                </span>
              </button>
            ))}
          </div>
        )}
        <div className="picker-new">
          <input
            placeholder="new sequence name (a-z0-9_-)"
            value={newName}
            onChange={(e) => {
              setNewName(e.target.value);
              setError('');
            }}
            onKeyDown={(e) => e.key === 'Enter' && createAndPick()}
          />
          <button onClick={createAndPick}>Create &amp; add</button>
        </div>
        {error && <div className="picker-error">{error}</div>}
        <div className="modal-actions">
          <button className="secondary" onClick={onCancel}>
            Cancel
          </button>
        </div>
      </div>
    </div>,
    document.body
  );
}
