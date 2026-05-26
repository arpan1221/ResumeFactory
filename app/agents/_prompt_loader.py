"""Load markdown prompts from app/prompts/ and LaTeX templates from corpus/templates/.

Two distinct rendering contexts:

1. Prompts (app/prompts/*.md): use default Jinja2 delimiters `{{ ... }}` and
   `{% ... %}`. This is fine for markdown prompt files which don't contain
   conflicting curly braces. Supports cache-block markers:

       <!-- cache-block-start -->
       Stable content that should be cached.
       <!-- cache-block-end -->

   Cached portions become `cache_control: ephemeral` blocks for the
   Anthropic API.

2. LaTeX templates (corpus/templates/*.tex.j2): LaTeX uses `{` and `}`
   everywhere, so default Jinja delimiters collide. We use a separate
   environment with custom delimiters:

       Variables:   <<var>>          (instead of {{ var }})
       Blocks:      <% if x %><% endif %>   (instead of {% if x %})
       Comments:    <# comment #>    (instead of {# comment #})

   This means LaTeX template files use `<<body_content>>` etc.
"""

from __future__ import annotations

import re
from pathlib import Path

from jinja2 import Environment, Template

_PROMPTS_DIR = Path(__file__).parent.parent / "prompts"
_CACHE_PATTERN = re.compile(
    r"<!--\s*cache-block-start\s*-->(.*?)<!--\s*cache-block-end\s*-->",
    re.DOTALL,
)

# Separate Jinja environment for LaTeX templates: custom delimiters that
# do not collide with LaTeX's own `{` and `}` usage.
_LATEX_ENV = Environment(
    variable_start_string="<<",
    variable_end_string=">>",
    block_start_string="<%",
    block_end_string="%>",
    comment_start_string="<#",
    comment_end_string="#>",
    autoescape=False,
    keep_trailing_newline=True,
)


def load_system_blocks(prompt_name: str, **variables: object) -> list[dict]:
    """Load a markdown prompt as Anthropic system blocks.

    Splits on `<!-- cache-block-start/end -->` markers, marks those
    portions with `cache_control: ephemeral`. Uses default Jinja
    delimiters `{{ ... }}` for variable substitution in the prompt
    body itself.

    Variables passed in here (like `template` or `scaffold_resume`) may
    contain LaTeX with curly braces. Jinja treats variable VALUES as
    raw strings (it does not re-process them as templates), so a LaTeX
    body passed in via `{{ template }}` is safe.
    """
    raw = _read(prompt_name)
    rendered = Template(raw).render(**variables)

    blocks: list[dict] = []
    last_end = 0
    for match in _CACHE_PATTERN.finditer(rendered):
        before = rendered[last_end : match.start()].strip()
        if before:
            blocks.append({"type": "text", "text": before})
        cached = match.group(1).strip()
        if cached:
            blocks.append(
                {
                    "type": "text",
                    "text": cached,
                    "cache_control": {"type": "ephemeral"},
                }
            )
        last_end = match.end()
    tail = rendered[last_end:].strip()
    if tail:
        blocks.append({"type": "text", "text": tail})

    if not blocks:
        return [{"type": "text", "text": rendered.strip()}]
    return blocks


def load_plain(prompt_name: str, **variables: object) -> str:
    """Load a markdown prompt as a single rendered string (no cache markers)."""
    raw = _read(prompt_name)
    return Template(raw).render(**variables)


def render_latex_template(template_source: str, **variables: object) -> str:
    """Render a LaTeX template file using custom delimiters.

    LaTeX templates live in corpus/templates/*.tex.j2 and use:
      <<variable>>      for substitution
      <% ... %>         for control flow
      <# ... #>         for comments

    This keeps LaTeX's own curly braces from being interpreted by Jinja.
    """
    return _LATEX_ENV.from_string(template_source).render(**variables)


def _read(prompt_name: str) -> str:
    path = _PROMPTS_DIR / f"{prompt_name}.md"
    if not path.exists():
        raise FileNotFoundError(f"prompt not found: {path}")
    return path.read_text(encoding="utf-8")
