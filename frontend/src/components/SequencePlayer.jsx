import { useState } from 'react';
import { api } from '../api';

export default function SequencePlayer({ names, onDone }) {
  const [index, setIndex] = useState(0);

  if (index >= names.length) {
    return (
      <div className="player-overlay">
        <div className="empty">Sequence finished.</div>
        <button className="secondary" onClick={onDone}>
          Close
        </button>
      </div>
    );
  }

  const name = names[index];

  return (
    <div className="player-overlay">
      <div className="card-meta">
        Playing {index + 1}/{names.length}: {name}
      </div>
      <video autoPlay src={api.videoUrl(name)} onEnded={() => setIndex((i) => i + 1)} />
    </div>
  );
}
