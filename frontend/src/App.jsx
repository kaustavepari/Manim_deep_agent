import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { api } from './api';
import SceneGrid from './components/SceneGrid';
import SequenceGroup from './components/SequenceGroup';
import MergeGrid from './components/MergeGrid';
import ChatPanel from './components/ChatPanel';
import WorkflowPanel, { deriveWorkflow } from './components/WorkflowPanel';
import './App.css';

export default function App() {
  const [scenes, setScenes] = useState([]);
  const [merges, setMerges] = useState([]);
  const [sequences, setSequences] = useState([]);
  const [lockedScene, setLockedScene] = useState(null);
  const [playingSequence, setPlayingSequence] = useState(null);
  // The last chat job's steps that included a declare_plan — kept around
  // (not cleared when the job finishes) so the workflow panel persists past
  // completion, and re-derived below against the live scenes poll so a lane
  // keeps updating even after the chat job itself has stopped polling.
  const [planSteps, setPlanSteps] = useState(null);
  const pollTimeout = useRef(null);

  function handleStepsUpdate(steps) {
    if ((steps || []).some((s) => s.type === 'tool_call' && s.tool === 'declare_plan')) {
      setPlanSteps(steps);
    }
  }

  const workflow = useMemo(() => deriveWorkflow(planSteps, scenes), [planSteps, scenes]);

  const poll = useCallback(async () => {
    const [scenesData, mergesData, sequencesData] = await Promise.all([
      api.listScenes(),
      api.listMerges(),
      api.listSequences(),
    ]);
    setScenes(scenesData);
    setMerges(mergesData);
    setSequences(sequencesData);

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

  async function handleDelete(name) {
    await api.deleteScene(name);
    if (lockedScene === name) setLockedScene(null);
    poll();
  }

  async function handleRerender(name) {
    await api.rerenderScene(name);
    poll();
  }

  async function handleCancel(name) {
    await api.cancelScene(name);
    poll();
  }

  async function handleAddToSequence(sceneName, sequenceName) {
    const existing = sequences.find((s) => s.name === sequenceName);
    const current = existing ? existing.scenes : [];
    if (current.includes(sceneName)) return;
    await api.setSequence(sequenceName, [...current, sceneName]);
    poll();
  }

  async function handleReorderSequence(sequenceName, newOrder) {
    setSequences((prev) => prev.map((s) => (s.name === sequenceName ? { ...s, scenes: newOrder } : s))); // optimistic
    await api.setSequence(sequenceName, newOrder);
  }

  async function handleRemoveFromSequence(sequenceName, sceneName) {
    const existing = sequences.find((s) => s.name === sequenceName);
    if (!existing) return;
    await api.setSequence(sequenceName, existing.scenes.filter((n) => n !== sceneName));
    poll();
  }

  async function handleDeleteSequence(sequenceName) {
    await api.deleteSequence(sequenceName);
    poll();
  }

  async function handlePlaySequence(sequenceName) {
    const { updated_at } = await api.playSequence(sequenceName);
    setPlayingSequence({ name: sequenceName, updatedAt: updated_at });
  }

  const scenesByName = new Map(scenes.map((s) => [s.name, s]));
  const groupedNames = new Set(sequences.flatMap((s) => s.scenes));
  const ungroupedScenes = scenes.filter((s) => !groupedNames.has(s.name));

  return (
    <div className="layout">
      <main className="main">
        <h1>Manim Deep Agent</h1>
        <div className="sub">
          Use the chat to create scenes. Group scenes into a sequence (via chat, or the "+ Sequence"
          button on a card) to play them back-to-back with no gap.
        </div>

        <WorkflowPanel workflow={workflow} />

        {playingSequence && (
          <div className="player-overlay">
            <div className="card-meta">Playing: {playingSequence.name}</div>
            <video
              autoPlay
              controls
              src={api.sequencePreviewUrl(playingSequence.name, playingSequence.updatedAt)}
            />
            <button className="secondary" style={{ marginTop: 8 }} onClick={() => setPlayingSequence(null)}>
              Close
            </button>
          </div>
        )}

        {sequences.length > 0 && (
          <>
            <h2>Sequences</h2>
            {sequences.map((sequence) => (
              <SequenceGroup
                key={sequence.name}
                sequence={sequence}
                scenesByName={scenesByName}
                lockedScene={lockedScene}
                onLock={setLockedScene}
                onReorder={(newOrder) => handleReorderSequence(sequence.name, newOrder)}
                onRemoveScene={(sceneName) => handleRemoveFromSequence(sequence.name, sceneName)}
                onDelete={() => handleDeleteSequence(sequence.name)}
                onPlay={() => handlePlaySequence(sequence.name)}
              />
            ))}
          </>
        )}

        <h2>{sequences.length > 0 ? 'Ungrouped Scenes' : 'Scenes'}</h2>
        <SceneGrid
          scenes={ungroupedScenes}
          sequences={sequences}
          lockedScene={lockedScene}
          onLock={setLockedScene}
          onDelete={handleDelete}
          onRerender={handleRerender}
          onCancel={handleCancel}
          onAddToSequence={handleAddToSequence}
        />

        <h2>Merged Outputs</h2>
        <MergeGrid merges={merges} />
      </main>

      <ChatPanel
        lockedScene={lockedScene}
        onUnlock={() => setLockedScene(null)}
        onResult={poll}
        onStepsUpdate={handleStepsUpdate}
        scenes={scenes}
      />
    </div>
  );
}
