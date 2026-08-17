import { useState } from 'react';
import { api } from '../api';
import ConfirmModal from './ConfirmModal';
import SequencePicker from './SequencePicker';

function fmtTime(t) {
  return t ? new Date(t * 1000).toLocaleTimeString() : '';
}

export default function SceneCard({
  scene,
  locked,
  sequences,
  onClick,
  onDelete,
  onRerender,
  onCancel,
  onAddToSequence,
}) {
  const [confirmingDelete, setConfirmingDelete] = useState(false);
  const [pickingSequence, setPickingSequence] = useState(false);
  const label = scene.stale ? 'stale' : scene.state;
  const active = scene.state === 'generating' || scene.state === 'rendering';

  return (
    <div className={`card${locked ? ' locked' : ''}`} onClick={onClick}>
      <div className="thumb">
        {scene.state === 'done' ? (
          <video
            controls
            preload="metadata"
            poster={api.thumbnailUrl(scene.name, scene.updated_at)}
            src={api.videoUrl(scene.name, scene.updated_at)}
            onMouseDown={(e) => e.stopPropagation()}
          />
        ) : (
          scene.state
        )}
      </div>
      <div className="card-body">
        <div className="card-title-row">
          <span className="card-title">{scene.name}</span>
          <span className={`badge ${label}`}>{label}</span>
        </div>
        <div className="card-desc">{scene.description || ''}</div>
        <div className="card-meta">updated {fmtTime(scene.updated_at)}</div>
        {scene.state === 'error' && scene.error && <pre className="err">{scene.error}</pre>}
        <div className="card-actions">
          {active ? (
            <button
              className="danger"
              onClick={(e) => {
                e.stopPropagation();
                onCancel();
              }}
            >
              Stop
            </button>
          ) : (
            <>
              <button
                className="secondary"
                onClick={(e) => {
                  e.stopPropagation();
                  onRerender();
                }}
              >
                Re-render
              </button>
              <button
                className="secondary"
                onClick={(e) => {
                  e.stopPropagation();
                  setConfirmingDelete(true);
                }}
              >
                Delete
              </button>
              <button
                className="secondary"
                onClick={(e) => {
                  e.stopPropagation();
                  setPickingSequence(true);
                }}
              >
                + Sequence
              </button>
            </>
          )}
        </div>
      </div>
      {pickingSequence && (
        <SequencePicker
          sequences={sequences}
          onCancel={() => setPickingSequence(false)}
          onPick={(sequenceName) => {
            setPickingSequence(false);
            onAddToSequence(sequenceName);
          }}
        />
      )}
      {confirmingDelete && (
        <ConfirmModal
          message={`Delete scene '${scene.name}'?`}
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
