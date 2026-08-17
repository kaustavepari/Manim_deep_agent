"""Covers issue 01: editing a scene must append to status.json's `description`
rather than leaving it frozen at the original creation prompt or replacing it.

Calls scene_manager.generate_scene/edit_scene directly (rather than through the
/chat HTTP seam) since that's the more direct, already-established boundary for
exercising this logic, and stubs out the LLM call (scene_manager._generate) so
the test needs no network access and no real model credentials.
"""
from __future__ import annotations

import shutil

import pytest

from app import scene_manager

VALID_SCENE_BODY = '''
class GeneratedScene(Scene):
    def construct(self):
        self.camera.background_color = BACKGROUND_COLOR
        pass
'''


@pytest.fixture
def scene_name(monkeypatch, tmp_path):
    scenes_dir = tmp_path / "scenes"
    monkeypatch.setattr(scene_manager, "SCENES_DIR", scenes_dir)
    name = "my_scene"
    yield name
    if scenes_dir.exists():
        shutil.rmtree(scenes_dir, ignore_errors=True)


def test_two_sequential_edits_append_to_description(monkeypatch, scene_name):
    # Every call to the stubbed LLM just returns a minimally valid scene body —
    # the content of scene.py isn't what this test is about.
    monkeypatch.setattr(scene_manager, "_generate", lambda prompt: VALID_SCENE_BODY)

    creation_prompt = "a blue circle growing from the center"
    scene_manager.generate_scene(scene_name, creation_prompt)

    first_edit = "make the circle red instead"
    second_edit = "add a title that says 'Hello'"
    scene_manager.edit_scene(scene_name, first_edit)
    scene_manager.edit_scene(scene_name, second_edit)

    status = scene_manager.read_status(scene_name)
    description = status["description"]

    assert creation_prompt in description
    assert first_edit in description
    assert second_edit in description
    # Sanity: it's not just the latest instruction overwriting everything else.
    assert description != second_edit

    # scene.py itself is still fully rewritten by each edit as before — this
    # fix only changes description bookkeeping.
    scene_source = (scene_manager.scene_dir(scene_name) / "scene.py").read_text()
    assert "GeneratedScene" in scene_source
