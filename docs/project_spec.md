# Manim Deep Agent — Feature Spec

Living document. Append new features as discussed.

## Core Concept
Agent-driven app for creating Manim (Mathematical Animation Engine, by 3Blue1Brown's Grant Sanderson) animations. Not a single LLM call — a deep agent system with planning, sub-agent spawning, persistent state, and self-correction.

## Why "Deep Agent" (not just LLM wrapper)
Naive version (generate code once, render once) does NOT qualify as deep agent.
Qualifies as deep agent only with:
- Explicit planning/task decomposition
- Sub-agent spawning for subtasks
- Persistent file-system-backed state
- Long-horizon, multi-step autonomous execution
- Self-correction across iterations (render → critique → fix loop)

## Features Discussed So Far

### 1. Scene Generation & Rendering
- User describes math concept in natural language
- LLM generates Manim Python script
- Agent executes script in sandbox, renders video
- Video playable inside the app itself (not just file download)

### 2. Multi-Scene / Large Animations
- Large animations broken into multiple scenes
- Sub-agent spawned per scene, executed in parallel
- Each sub-agent: generate code → execute → render → self-correct on error
- Orchestrator merges rendered scenes into final sequence

### 3. Todo-List / Progress Tracking
- Shared task board tracks each sub-agent/scene
- Status per scene: `pending / generating / rendering / error / done`
- UI polls and displays live progress board
- Failed/retrying states shown, not silent hangs
- Timeout per sub-agent to avoid infinite loops

### 4. User-Controlled Scene Fragmentation (File-System-First)
- User manually creates/names scenes via file system (not agent-only auto-planning)
- Each scene = independent file/folder, independently editable
- File schema:
  - `/project/scenes/{scene_name}/scene.py`
  - `/project/scenes/{scene_name}/render.mp4`
  - `/project/scenes/{scene_name}/status.json`
  - `/project/sequence.json` (defines play order, separate from creation order)

### 5. Conversational Scene Management
- Chat with agent to: select, edit, merge, sequence, or play scenes
- Example commands: "edit scene intro", "merge scene1, scene3, scene2", "play sequentially"
- Agent must fuzzy-match ambiguous names (e.g. "the intro one") to actual filenames

### 6. UI / Scene Manager
- Grid/list view of scene cards: thumbnail, name, status badge, last-modified
- Drag-to-reorder for sequence
- Click a scene → chat context locks to that scene (removes ambiguity)
- Global chat still available for merge/sequence-level commands

### 7. Change Detection (Identified Gap — Needs Design)
- Problem: editing scene.py doesn't auto-invalidate old render.mp4
- Needed: hash/timestamp check on source → mark render stale → re-render on next play/merge request
- Without this: stale videos play silently (bug risk)

### 8. Scene Dependency Handling — RESOLVED: Strict Scene Isolation
- Decision: full scene isolation enforced. No scene may reference another scene, shared file, or shared asset.
- Each scene is fully self-contained: own imports (manim/numpy/stdlib only), own embedded assets, own style constants.
- Enables true parallel generation/rendering — no dependency graph needed.
- Reordering becomes a pure metadata operation (edit `sequence.json`), zero re-render cost.

**Tradeoffs introduced by isolation:**
- Continuity loss: camera position/zoom/state resets between scenes by default; reordering may create visual jumps.
- Visual identity drift: color scheme/font/background must be independently consistent per scene, since no shared config file is allowed. Fix: agent injects a shared style template into every generated scene at creation time (duplicated per scene, not referenced).
- Asset duplication: shared images/SVGs must be embedded/copied into each scene individually. No shared `/assets` folder. Storage cost accepted as tradeoff for true portability.

**Enforcement mechanism (needed, not optional):**
- Static validation on every generated/edited scene.py:
  - Scan imports — reject anything outside manim / numpy / stdlib
  - Reject any local file path references (relative imports, file reads outside scene's own folder)
- On violation: reject and regenerate, don't silently allow.

### 9. Agent Tool Schema (Proposed, Not Finalized)
Tools needed for agent to operate on file system:
- `list_scenes`
- `read_scene`
- `edit_scene`
- `render_scene`
- `set_sequence`
- `merge_scenes`
- `play_scene`

## Proposed Stack (Discussed, Not Finalized)
- Orchestrator: Claude API, tool use for structured scene planning
- Sub-agents: parallel Claude API calls, each with Manim execution tool
- Execution: Docker sandbox (Manim + LaTeX preinstalled), one container/pool per scene
- State: Redis/SQLite for task board + sequence state
- Frontend: React app — scene manager UI, chat panel, embedded video player
- Merge: ffmpeg concat
- Optional: vision model reviews rendered frames for visual bugs (self-correction loop)

## Known Hard Parts / Risks
- Manim syntax unstable across versions (ManimCE vs ManimGL) — LLM may hallucinate deprecated methods
- Rendering is slow (minutes, not seconds)
- LaTeX dependency adds heavy environment setup
- Visual/positioning bugs invisible without a vision-based review step
- Existing "text-to-manim" projects already exist on GitHub — need differentiation (e.g. error-correction loop, narrated voiceover sync, file-system-first UX)

## Open Questions
- Scene dependency graph design (see #8)
- Change-invalidation policy (see #7)
- How much planning should be agent-driven vs. fully user-driven (current direction: user-driven via file system, agent as executor/assistant)

---
*Append new features below as discussed.*