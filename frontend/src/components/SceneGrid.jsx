import SceneCard from './SceneCard';

// Renders scenes that aren't part of any sequence yet — grouped scenes live
// in their own SequenceGroup instead (see App.jsx). No drag-reorder here:
// ordering only means something within a named sequence now.
export default function SceneGrid({ scenes, lockedScene, sequences, onLock, onDelete, onRerender, onCancel, onAddToSequence }) {
  return (
    <div className="grid">
      {scenes.map((scene) => (
        <SceneCard
          key={scene.name}
          scene={scene}
          locked={lockedScene === scene.name}
          sequences={sequences}
          onClick={() => onLock(scene.name)}
          onDelete={() => onDelete(scene.name)}
          onRerender={() => onRerender(scene.name)}
          onCancel={() => onCancel(scene.name)}
          onAddToSequence={(sequenceName) => onAddToSequence(scene.name, sequenceName)}
        />
      ))}
    </div>
  );
}
