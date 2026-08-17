import { useCallback, useEffect, useRef, useState } from 'react';
import { api } from './api';
import SceneGrid from './components/SceneGrid';
import MergeGrid from './components/MergeGrid';
import NewSceneForm from './components/NewSceneForm';
import ChatPanel from './components/ChatPanel';
import SequencePlayer from './components/SequencePlayer';
import './App.css';

export default function App() {
  const [scenes, setScenes] = useState([]);
  const [merges, setMerges] = useState([]);
  const [sequence, setSequenceState] = useState([]);
  const [lockedScene, setLockedScene] = useState(null);
  const [playingSequence, setPlayingSequence] = useState(null);
  const pollTimeout = useRef(null);

  const poll = useCallback(async () => {
    const [scenesData, mergesData, sequenceData] = await Promise.all([
      api.listScenes(),
      api.listMerges(),
      api.getSequence(),
    ]);
    setScenes(scenesData);
    setMerges(mergesData);
    setSequenceState(sequenceData.order);

    const anyActive = [...scenesData, ...mergesData].some(
      (s) => s.state === 'generating' || s.state === 'rendering'
    );
    clearTimeout(pollTimeout.current);
    if (anyActive) pollTimeout.current = setTimeout(poll, 2000);
  }, []);

  useEffect(() => {
    poll();
    return () => clearTimeout(pollTimeout.current);
  }, [poll]);

  async function handleCreate(name, description) {
    await api.createScene(name, description);
    poll();
  }

  async function handleDelete(name) {
    await api.deleteScene(name);
    if (lockedScene === name) setLockedScene(null);
    poll();
  }

  async function handleRerender(name) {
    await api.rerenderScene(name);
    poll();
  }

  async function handleReorder(newOrder) {
    setSequenceState(newOrder); // optimistic
    await api.setSequence(newOrder);
  }

  return (
    <div className="layout">
      <main className="main">
        <h1>Manim Deep Agent</h1>
        <div className="sub">
          Describe a scene, drag cards to reorder the sequence, click a card to lock chat to it.
        </div>

        <NewSceneForm onCreate={handleCreate} />

        <h2>
          Scenes{' '}
          {sequence.length > 0 && (
            <span className="empty">
              ({sequence.join(' → ')}){' '}
              <button className="secondary" style={{ padding: '2px 8px', fontSize: 11 }} onClick={() => setPlayingSequence(sequence)}>
                ▶ Play sequence
              </button>
            </span>
          )}
        </h2>

        {playingSequence && (
          <SequencePlayer names={playingSequence} onDone={() => setPlayingSequence(null)} />
        )}

        <SceneGrid
          scenes={scenes}
          order={sequence}
          lockedScene={lockedScene}
          onLock={setLockedScene}
          onReorder={handleReorder}
          onDelete={handleDelete}
          onRerender={handleRerender}
        />

        <h2>Merged Outputs</h2>
        <MergeGrid merges={merges} />
      </main>

      <ChatPanel lockedScene={lockedScene} onUnlock={() => setLockedScene(null)} onResult={poll} scenes={scenes} />
    </div>
  );
}
