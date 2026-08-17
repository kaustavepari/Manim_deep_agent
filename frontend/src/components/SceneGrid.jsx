import { useState } from 'react';
import SceneCard from './SceneCard';

export default function SceneGrid({ scenes, order, lockedScene, onLock, onReorder, onDelete, onRerender }) {
  const [dragName, setDragName] = useState(null);
  const [dragOverName, setDragOverName] = useState(null);

  const byName = new Map(scenes.map((s) => [s.name, s]));
  const ordered = [
    ...order.filter((n) => byName.has(n)),
    ...scenes.map((s) => s.name).filter((n) => !order.includes(n)),
  ];

  function handleDrop(targetName) {
    if (!dragName || dragName === targetName) {
      setDragOverName(null);
      return;
    }
    const next = [...ordered];
    const from = next.indexOf(dragName);
    const to = next.indexOf(targetName);
    next.splice(to, 0, next.splice(from, 1)[0]);
    setDragOverName(null);
    onReorder(next);
  }

  return (
    <div className="grid">
      {ordered.map((name) => {
        const scene = byName.get(name);
        if (!scene) return null;
        return (
          <SceneCard
            key={name}
            scene={scene}
            locked={lockedScene === name}
            dragOver={dragOverName === name}
            onClick={() => onLock(name)}
            onDelete={() => onDelete(name)}
            onRerender={() => onRerender(name)}
            onDragStart={() => setDragName(name)}
            onDragEnd={() => setDragName(null)}
            onDragOver={() => setDragOverName(name)}
            onDragLeave={() => setDragOverName((cur) => (cur === name ? null : cur))}
            onDrop={() => handleDrop(name)}
          />
        );
      })}
    </div>
  );
}
