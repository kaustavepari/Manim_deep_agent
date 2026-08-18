// Full-width "workflow" panel, rendered outside the chat sidebar, showing the
// most recently declared multi-scene plan as a fork: one Plan node branching
// into one lane per scene/sub-agent, so parallel dispatch is visible at a
// glance instead of read off a scrolling chat log.
//
// Data comes from two already-existing sources — no new backend endpoint:
//   - the chat job's step trace (`declare_plan` and `task(subagent_type=
//     "scene_builder")` tool calls/results, from `_extract_steps` in
//     server.py)
//   - the existing `GET /scenes` poll (already used by the main scene grid)
//     for each scene's real, live state.
// Note: a sub-agent's own internal tool calls (e.g. its `create_scene` call)
// run inside its own subgraph and never reach the orchestrator's message
// list, so they can't appear here without LangGraph subgraph streaming
// (deliberately out of scope). What a lane *can* honestly show is: whether
// its scene has been dispatched, its live state from the scenes poll, and
// the sub-agent's final result text once it returns.

import { useState } from 'react';

const STEP_ORDER = ['queued', 'dispatched', 'generating', 'rendering', 'done'];

const BADGE_CLASS = {
  queued: 'pending',
  dispatched: 'generating',
  generating: 'generating',
  rendering: 'rendering',
  done: 'done',
  failed: 'error',
};

// Pure derivation: chat job steps + live scenes -> a renderable workflow, or
// null when there's no declared plan to show (e.g. the single-scene path).
export function deriveWorkflow(steps, liveScenes) {
  const planStep = (steps || []).find((s) => s.type === 'tool_call' && s.tool === 'declare_plan');
  if (!planStep) return null;
  const plannedScenes = planStep.args?.scenes;
  if (!Array.isArray(plannedScenes) || plannedScenes.length === 0) return null;

  // The orchestrator emits one task() call per planned scene, same turn.
  // Match each call back to its scene by name (the scene name is normally
  // present in the task's own description); fall back to emission order.
  const taskCalls = (steps || []).filter((s) => s.type === 'tool_call' && s.tool === 'task');
  const taskResults = (steps || []).filter((s) => s.type === 'tool_result' && s.tool === 'task');
  const liveByName = new Map((liveScenes || []).map((s) => [s.name, s]));

  const lanes = plannedScenes.map((planned, i) => {
    const name = planned.name;
    const call =
      taskCalls.find((c) => (c.args?.description || '').toLowerCase().includes(String(name).toLowerCase())) ||
      taskCalls[i];
    const dispatched = Boolean(call);
    const callIndex = call ? taskCalls.indexOf(call) : -1;
    const result = callIndex >= 0 ? taskResults[callIndex] : undefined;
    const liveState = liveByName.get(name)?.state;

    let status;
    if (liveState === 'done') status = 'done';
    else if (liveState === 'error') status = 'failed';
    else if (liveState === 'generating' || liveState === 'rendering') status = liveState;
    else if (dispatched) status = 'dispatched';
    else status = 'queued';

    return {
      name,
      description: planned.description,
      operation: planned.operation || 'create',
      status,
      resultSummary: result ? String(result.result) : null,
    };
  });

  return {
    scenes: lanes,
    total: lanes.length,
    doneCount: lanes.filter((l) => l.status === 'done').length,
    failedCount: lanes.filter((l) => l.status === 'failed').length,
  };
}

function laneProgress(status) {
  if (status === 'failed') return STEP_ORDER.length;
  const idx = STEP_ORDER.indexOf(status);
  return idx < 0 ? 0 : idx + 1;
}

function Lane({ lane }) {
  const [open, setOpen] = useState(false);
  const pct = Math.round((laneProgress(lane.status) / STEP_ORDER.length) * 100);

  return (
    <div className={`wf-lane wf-lane-${lane.status}`}>
      <button className="wf-lane-head" onClick={() => setOpen((o) => !o)}>
        <span className="wf-lane-name" title={lane.name}>{lane.name}</span>
        <span className={`badge ${BADGE_CLASS[lane.status]}`}>{lane.status}</span>
      </button>
      <div className="wf-lane-bar">
        <div className="wf-lane-bar-fill" style={{ width: `${pct}%` }} />
      </div>
      {open && (
        <div className="wf-lane-detail">
          <div className="wf-lane-desc">{lane.description}</div>
          {lane.resultSummary && <div className="wf-lane-result">{lane.resultSummary.slice(0, 280)}</div>}
        </div>
      )}
    </div>
  );
}

export default function WorkflowPanel({ workflow }) {
  if (!workflow) return null;

  return (
    <div className="workflow-panel">
      <div className="wf-plan-node">
        <span>Plan</span>
        <span className="wf-plan-count">
          {workflow.doneCount}/{workflow.total} complete
          {workflow.failedCount > 0 ? `, ${workflow.failedCount} failed` : ''}
        </span>
      </div>
      <div className="wf-fork">
        <div className="wf-fork-lanes">
          {workflow.scenes.map((lane) => (
            <Lane key={lane.name} lane={lane} />
          ))}
        </div>
      </div>
    </div>
  );
}
