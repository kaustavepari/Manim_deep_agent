import { api } from '../api';

export default function MergeGrid({ merges }) {
  if (merges.length === 0) return <div className="empty">No merges yet.</div>;

  return (
    <div className="grid">
      {merges.map((m) => (
        <div className="card" key={m.name}>
          <div className="thumb">
            {m.state === 'done' ? (
              <video controls src={api.mergeVideoUrl(m.name, m.updated_at)} />
            ) : (
              m.state
            )}
          </div>
          <div className="card-body">
            <div className="card-title-row">
              <span className="card-title">{m.name}</span>
              <span className={`badge ${m.state}`}>{m.state}</span>
            </div>
            <div className="card-desc">{(m.scenes || []).join(' + ')}</div>
            {m.state === 'error' && m.error && <pre className="err">{m.error}</pre>}
          </div>
        </div>
      ))}
    </div>
  );
}
