"""The prompt loader parses cache markers and Jinja variables correctly."""

from __future__ import annotations

from pathlib import Path

import pytest

from app.agents import _prompt_loader


def test_load_plain_substitutes_variables(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    prompts_dir = tmp_path / "prompts"
    prompts_dir.mkdir()
    (prompts_dir / "test.md").write_text("Hello {{ name }}", encoding="utf-8")
    monkeypatch.setattr(_prompt_loader, "_PROMPTS_DIR", prompts_dir)

    out = _prompt_loader.load_plain("test", name="world")
    assert out == "Hello world"


def test_load_system_blocks_splits_cache_markers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    prompts_dir = tmp_path / "prompts"
    prompts_dir.mkdir()
    content = """You are a helper.

<!-- cache-block-start -->
This is the cached part with {{ variable }}.
<!-- cache-block-end -->

This is the trailing part.
"""
    (prompts_dir / "test.md").write_text(content, encoding="utf-8")
    monkeypatch.setattr(_prompt_loader, "_PROMPTS_DIR", prompts_dir)

    blocks = _prompt_loader.load_system_blocks("test", variable="ABC")
    assert len(blocks) == 3
    assert "You are a helper" in blocks[0]["text"]
    assert "cache_control" not in blocks[0]
    assert blocks[1]["cache_control"] == {"type": "ephemeral"}
    assert "ABC" in blocks[1]["text"]
    assert "trailing part" in blocks[2]["text"]


def test_load_system_blocks_no_cache_markers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    prompts_dir = tmp_path / "prompts"
    prompts_dir.mkdir()
    (prompts_dir / "plain.md").write_text("just plain text", encoding="utf-8")
    monkeypatch.setattr(_prompt_loader, "_PROMPTS_DIR", prompts_dir)

    blocks = _prompt_loader.load_system_blocks("plain")
    assert blocks == [{"type": "text", "text": "just plain text"}]


def test_load_missing_prompt_raises(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(_prompt_loader, "_PROMPTS_DIR", tmp_path)
    with pytest.raises(FileNotFoundError):
        _prompt_loader.load_plain("does_not_exist")


def test_render_latex_template_uses_custom_delimiters() -> None:
    """LaTeX braces stay intact; <<var>> gets substituted."""
    template = r"""
\documentclass{article}
\begin{document}
\section{Header}
{\bfseries Bold text with $\circ$ bullets}
<<body>>
\end{document}
"""
    out = _prompt_loader.render_latex_template(template, body="Some content here")
    # LaTeX braces survived
    assert r"\section{Header}" in out
    assert r"{\bfseries Bold text with $\circ$ bullets}" in out
    # Custom delimiter substituted
    assert "Some content here" in out
    assert "<<body>>" not in out


def test_render_latex_template_supports_defaults() -> None:
    template = "Dear <<name | default('Friend')>>,"
    assert _prompt_loader.render_latex_template(template) == "Dear Friend,"
    assert _prompt_loader.render_latex_template(template, name="Alex") == "Dear Alex,"
