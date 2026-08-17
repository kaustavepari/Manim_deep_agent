import { api } from '../api';

function fmtTime(t) {
  return t ? new Date(t * 1000).toLocaleTimeString() : '';
}

export default function SceneCard({
  scene,
  locked,
  dragOver,
  onClick,
  onDelete,
  onRerender,
  onDragStart,
  onDragEnd,
  onDragOver,
  onDragLeave,
  onDrop,
}) {
  const label = scene.stale ? 'stale' : scene.state;

  return (
    <div
      className={`card${locked ? ' locked' : ''}${dragOver ? ' dragover' : ''}`}
      draggable
      onClick={onClick}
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
              if (confirm(`Delete scene '${scene.name}'?`)) onDelete();
            }}
          >
            Delete
          </button>
        </div>
      </div>
    </div>
  );
}
