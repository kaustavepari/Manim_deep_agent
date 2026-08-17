import { useState } from 'react';
import { api } from '../api';
import ConfirmModal from './ConfirmModal';

function SeqChip({ scene, name, locked, dragOver, onLock, onRemove, onDragStart, onDragEnd, onDragOver, onDragLeave, onDrop }) {
  return (
    <div
      className={`seq-chip${locked ? ' locked' : ''}${dragOver ? ' dragover' : ''}`}
      draggable
      onClick={onLock}
      onDragStart={onDragStart}
      onDragEnd={onDragEnd}
      onDragOver={(e) => {
        e.preventDefault();
        onDragOver();
      }}
      onDragLeave={onDragLeave}
      onDrop={(e) => {
        e.preventDefault();
        onDrop();
      }}
    >
      <div className="seq-chip-thumb">
        {scene && scene.state === 'done' ? (
          <img src={api.thumbnailUrl(scene.name, scene.updated_at)} alt="" onMouseDown={(e) => e.stopPropagation()} />
        ) : (
          <span className="seq-chip-state">{scene ? scene.state : 'missing'}</span>
        )}
      </div>
      <div className="seq-chip-name">{name}</div>
      <button
        className="seq-chip-remove"
        title="Remove from sequence"
        onClick={(e) => {
          e.stopPropagation();
          onRemove();
        }}
      >
        ×
      </button>
    </div>
  );
}

// One named, ordered scene grouping, rendered as its own visual unit — arrow
// markers between members show play order at a glance, dragging a chip
// reorders within this group only (same drag/drop pattern as SceneGrid, just
// scoped to this sequence's own scene list), and the × on a chip removes it
// from *this* group without touching the underlying scene. Play always
// re-renders a fresh gapless concat server-side (see sequence_manager.
// render_preview) rather than switching between separate <video> sources
// client-side, which is what actually eliminates the gap.
export default function SequenceGroup({ sequence, scenesByName, lockedScene, onLock, onReorder, onRemoveScene, onDelete, onPlay }) {
  const [dragName, setDragName] = useState(null);
  const [dragOverName, setDragOverName] = useState(null);
  const [confirmingDelete, setConfirmingDelete] = useState(false);

  function handleDrop(targetName) {
    if (!dragName || dragName === targetName) {
      setDragOverName(null);
      return;
    }
    const next = [...sequence.scenes];
    const from = next.indexOf(dragName);
    const to = next.indexOf(targetName);
    next.splice(to, 0, next.splice(from, 1)[0]);
    setDragOverName(null);
    onReorder(next);
  }

  return (
    <div className="sequence-group">
      <div className="sequence-header">
        <span className="sequence-name">{sequence.name}</span>
        <span className="card-meta">
          {sequence.scenes.length} scene{sequence.scenes.length === 1 ? '' : 's'}
        </span>
        <div className="sequence-actions">
          <button onClick={onPlay} disabled={sequence.scenes.length === 0}>
            ▶ Play
          </button>
          <button className="secondary" onClick={() => setConfirmingDelete(true)}>
            Delete group
          </button>
        </div>
      </div>
      <div className="sequence-flow">
        {sequence.scenes.map((name, i) => (
          <div className="sequence-flow-item" key={name}>
            {i > 0 && <span className="seq-arrow">→</span>}
            <SeqChip
              scene={scenesByName.get(name)}
              name={name}
              locked={lockedScene === name}
              dragOver={dragOverName === name}
              onLock={() => onLock(name)}
              onRemove={() => onRemoveScene(name)}
              onDragStart={() => setDragName(name)}
              onDragEnd={() => setDragName(null)}
              onDragOver={() => setDragOverName(name)}
              onDragLeave={() => setDragOverName((cur) => (cur === name ? null : cur))}
              onDrop={() => handleDrop(name)}
            />
          </div>
        ))}
      </div>
      {confirmingDelete && (
        <ConfirmModal
          message={`Delete sequence '${sequence.name}'? (The scenes themselves won't be deleted.)`}
          onCancel={() => setConfirmingDelete(false)}
          onConfirm={() => {
            setConfirmingDelete(false);
            onDelete();
          }}
        />
      )}
    </div>
  );
}
