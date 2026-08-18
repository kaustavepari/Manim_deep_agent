import { useRef, useState } from 'react';
import { api } from '../api';

function truncate(str, max) {
  const s = String(str);
  return s.length > max ? `${s.slice(0, max)}…` : s;
}

// One line per step, the decision only — not the raw args/result blob.
// declare_plan and task() carry long free-text descriptions the model wrote
// for itself; those are noise here (the full description is one click away
// in the workflow panel's lane drill-in), so they get special-cased down to
// "what was decided" instead of dumped verbatim.
function describeStep(step) {
  if (step.type === 'tool_call') {
    if (step.tool === 'declare_plan') {
      const names = (step.args?.scenes || []).map((s) => s.name);
      return `→ declare_plan: ${names.length} scene${names.length === 1 ? '' : 's'} — ${names.join(', ')}`;
    }
    if (step.tool === 'task') {
      const subagent = step.args?.subagent_type || 'agent';
      const description = step.args?.description || '';
      const named = description.match(/named\s+"([^"]+)"/i)?.[1];
      const summary = named || truncate(description.split('\n')[0], 60);
      return `→ task → ${subagent}: ${summary}`;
    }
    const args = Object.entries(step.args || {})
      .map(([k, v]) => `${k}=${truncate(typeof v === 'string' ? v : JSON.stringify(v), 40)}`)
      .join(', ');
    return `→ ${step.tool}(${args})`;
  }
  const result = typeof step.result === 'string' ? step.result : JSON.stringify(step.result);
  return `✓ ${step.tool} → ${truncate(result, 100)}`;
}

function ProgressBubble({ steps }) {
  return (
    <div className="msg agent" style={{ opacity: 0.75 }}>
      {steps.length === 0 ? (
        'thinking…'
      ) : (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 4, fontSize: 12, fontFamily: 'monospace' }}>
          {steps.map((s, i) => (
            <div key={i}>{describeStep(s)}</div>
          ))}
        </div>
      )}
    </div>
  );
}

function ConfirmBubble({ actions, steps, onDecide, busy }) {
  const list = actions || [];
  const plural = list.length > 1;
  return (
    <div className="msg agent">
      {steps.length > 0 && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 4, fontSize: 12, fontFamily: 'monospace', opacity: 0.7, marginBottom: 8 }}>
          {steps.map((s, i) => (
            <div key={i}>{describeStep(s)}</div>
          ))}
        </div>
      )}
      <div style={{ marginBottom: 8 }}>
        <b>Approval needed{plural ? ` (${list.length} actions)` : ''}:</b>
        <div style={{ display: 'flex', flexDirection: 'column', gap: 2, marginTop: 4, fontFamily: 'monospace', fontSize: 12 }}>
          {list.map((action, i) => (
            <div key={i}>
              {action.name}({Object.entries(action.args || {}).map(([k, v]) => `${k}=${JSON.stringify(v)}`).join(', ')})
            </div>
          ))}
        </div>
      </div>
      {/* One decision here applies to every listed action (approve-all / reject-all) — */}
      {/* per-action decisions aren't supported yet. */}
      <div style={{ display: 'flex', gap: 8 }}>
        <button disabled={busy} onClick={() => onDecide('approve')} style={{ padding: '4px 10px', fontSize: 12 }}>
          {plural ? 'Approve all' : 'Approve'}
        </button>
        <button
          className="secondary"
          disabled={busy}
          onClick={() => onDecide('reject')}
          style={{ padding: '4px 10px', fontSize: 12 }}
        >
          {plural ? 'Reject all' : 'Reject'}
        </button>
      </div>
    </div>
  );
}

export default function ChatPanel({ lockedScene, onUnlock, onResult, onStepsUpdate, scenes }) {
  const [log, setLog] = useState([]);
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  const logRef = useRef(null);

  function scrollToEnd() {
    logRef.current?.scrollTo({ top: logRef.current.scrollHeight });
  }

  function updateEntry(index, entry) {
    setLog((l) => l.map((m, i) => (i === index ? entry : m)));
  }

  async function pollJob(jobId, index, retriesLeft = 5) {
    let job;
    try {
      job = await api.getChatJob(jobId);
    } catch (err) {
      // A transient blip (dev-server proxy hiccup, backend mid-restart) should
      // not permanently wedge the chat — without this, busy never resets and
      // Send stays disabled forever even though the job may have finished.
      if (retriesLeft > 0) {
        setTimeout(() => pollJob(jobId, index, retriesLeft - 1), 1500);
        return;
      }
      updateEntry(index, {
        who: 'agent',
        kind: 'text',
        text: `Lost connection to the backend while checking this job's status: ${err.message || err}`,
        steps: [],
      });
      setBusy(false);
      scrollToEnd();
      return;
    }
    if (job.status === 'running') {
      updateEntry(index, { who: 'agent', kind: 'progress', steps: job.steps || [] });
      onStepsUpdate?.(job.steps);
      onResult(); // a tool call may have just flipped a scene to generating/rendering — refresh the grid now, don't wait for this turn to finish
      setTimeout(() => pollJob(jobId, index), 1500);
      return;
    }
    if (job.status === 'waiting_confirmation') {
      updateEntry(index, { who: 'agent', kind: 'confirm', jobId, actions: job.pending_actions, steps: job.steps || [] });
      onStepsUpdate?.(job.steps);
      setBusy(false);
      scrollToEnd();
      onResult();
      return;
    }
    updateEntry(index, { who: 'agent', kind: 'text', text: job.reply, steps: job.steps || [] });
    onStepsUpdate?.(job.steps);
    setBusy(false);
    onResult();
    scrollToEnd();
  }

  async function decide(jobId, index, decision) {
    setBusy(true);
    await api.confirmChatJob(jobId, decision, decision === 'reject' ? 'User declined via the UI.' : undefined);
    pollJob(jobId, index);
  }

  async function send() {
    const raw = text.trim();
    if (!raw) return;
    if (raw === '/clean') {
      // Local-only: clears this chat log's visible history. Doesn't touch
      // scenes/sequences, and doesn't affect the workflow panel above the
      // grid — that's deliberately persistent past a chat clear (see
      // App.jsx's planSteps).
      setLog([]);
      setText('');
      return;
    }
    if (busy) return;
    const message = lockedScene ? `[scene: ${lockedScene}] ${raw}` : raw;
    setText('');
    setBusy(true);
    setLog((l) => [...l, { who: 'user', text: raw }, { who: 'agent', kind: 'progress', steps: [] }]);
    scrollToEnd();

    const { job_id } = await api.sendChat(message);
    setLog((l) => {
      pollJob(job_id, l.length - 1);
      return l;
    });
  }

  function onKeyDown(e) {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      send();
    }
  }

  return (
    <div className="side">
      <div className="side-header">
        {lockedScene && (
          <div className="locked-banner">
            <span>Editing: {lockedScene}</span>
            <button className="secondary" onClick={onUnlock}>
              unlock
            </button>
          </div>
        )}
      </div>
      <div className="chat-log" ref={logRef}>
        {log.length === 0 ? (
          <div className="empty">
            Try: "merge intro and outro", "create a scene about X then merge it with outro",
            "edit the intro scene to use a red circle", "delete the intro scene". Destructive
            actions ask for approval before running. Type "/clean" to clear this chat.
          </div>
        ) : (
          log.map((m, i) => {
            if (m.who === 'user') return <div className="msg user" key={i}>{m.text}</div>;

            if (m.kind === 'progress') return <ProgressBubble key={i} steps={m.steps} />;
            if (m.kind === 'confirm')
              return (
                <ConfirmBubble
                  key={i}
                  actions={m.actions}
                  steps={m.steps}
                  busy={busy}
                  onDecide={(decision) => decide(m.jobId, i, decision)}
                />
              );
            return (
              <div key={i} className="msg agent">
                {m.text}
              </div>
            );
          })
        )}
      </div>
      <div className="chat-input">
        <textarea
          rows={2}
          placeholder="Type a command…"
          value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={onKeyDown}
        />
        <button onClick={send} disabled={busy}>
          {busy ? '…' : 'Send'}
        </button>
      </div>
    </div>
  );
}
