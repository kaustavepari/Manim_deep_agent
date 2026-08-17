// Coarse-grained plan-scoped progress panel for multi-scene chat requests.
//
// The chat agent may call `declare_plan` once, up front, before dispatching a
// scene_builder sub-agent per scene. This panel finds that `declare_plan` step
// (if any) in a chat job's step trace, cross-references the scene names it
// lists against the existing GET /scenes poll data (already fetched for the
// scene grid), and renders each planned scene's live status plus an overall
// "X/N complete" readout. It deliberately does not show anything more
// granular than that (no per-subagent tool-call streaming), and it renders
// nothing at all when there's no declare_plan step (single-scene path).

// Pull the planned scene list (if any) out of a chat job's step trace.
// Returns null when there's no declare_plan step, so callers can treat that
// as "nothing to show" without extra checks.
export function extractPlanScenes(steps) {
  const step = (steps || []).find((s) => s.type === 'tool_call' && s.tool === 'declare_plan');
  if (!step) return null;
  const scenes = step.args?.scenes;
  return Array.isArray(scenes) && scenes.length > 0 ? scenes : null;
}

export default function PlanTrackerPanel({ planScenes, scenes }) {
  if (!planScenes || planScenes.length === 0) return null;

  const liveByName = new Map((scenes || []).map((s) => [s.name, s]));
  const rows = planScenes.map((p) => {
    const live = liveByName.get(p.name);
    return {
      name: p.name,
      description: p.description,
      state: live?.state || 'pending',
    };
  });
  const doneCount = rows.filter((r) => r.state === 'done').length;

  return (
    <div className="plan-tracker">
      <div className="plan-tracker-header">
        Plan: {doneCount}/{rows.length} complete
      </div>
      <ul className="plan-tracker-list">
        {rows.map((r) => (
          <li key={r.name} className="plan-tracker-row">
            <span className="plan-tracker-name" title={r.description || ''}>
              {r.name}
            </span>
            <span className={`badge ${r.state}`}>{r.state}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}
