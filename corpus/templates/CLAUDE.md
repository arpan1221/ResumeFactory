# corpus/templates/ — LaTeX templates

These are the source of truth for resume and cover letter formatting.

## Files

- `resume.tex.j2` — the resume template, Jinja2-rendered with `<<body_content>>` as the only injected variable
- `cover_letter.tex.j2` — the cover letter template, uses `<<company_name>>`, `<<body_paragraphs>>`, and optional `<<recipient_name>>` / `<<recipient_salutation>>`

## Custom Jinja delimiters

LaTeX uses `{` and `}` as part of its syntax, which collides with Jinja's
default `{{ ... }}` and `{% ... %}` delimiters. These templates use a
custom Jinja environment with non-colliding delimiters:

| Purpose      | Default Jinja  | Used here   |
|--------------|----------------|-------------|
| Variables    | `{{ var }}`    | `<<var>>`   |
| Blocks       | `{% if x %}`   | `<% if x %>`|
| Comments     | `{# x #}`      | `<# x #>`   |

The rendering happens through `app.agents._prompt_loader.render_latex_template()`.
Anywhere a `.tex.j2` file is loaded, use that function, not raw Jinja `Template()`.

The `.md` prompt files in `app/prompts/` still use default Jinja delimiters
(`{{ var }}`) because they're markdown, not LaTeX, and have no curly-brace
collision.

## Replacing the scaffold

The current `resume.tex.j2` is a **placeholder scaffold**, not Arpan's actual production template. Before going live, replace it with his real template, preserving these structural constraints:

1. 11pt font
2. `\setstretch{0.78}` default (range 0.68 to 0.78)
3. `$\circ$` bullets
4. `paracol` two-column layout with right column 4.5cm for date alignment
5. Color `primaryColor RGB{0, 79, 144}` for links
6. Spacing: `topsep`/`parsep` 0.06cm, `itemsep` 0.02cm
7. Margins: top/bottom ~0.3cm, left/right ~0.5cm
8. Education block uses `onecolentry` with `\hfill` for date alignment
9. Compiles to exactly one page with `pdflatex -interaction=nonstopmode`

## How the generator uses it

The generator reads the template content, passes it as a cached block in the system prompt, and produces a full `.tex` document as output. The generator is allowed to:

- Fill in the `{{ body_content }}` placeholder with section content
- Add or remove sections (Experience, Education, Projects, Publications, Skills)
- Adjust `\setstretch` within the allowed range to fit one page

The generator must NOT:

- Change the preamble or document class
- Change the color definition
- Use packages not already included
- Output anything that won't compile

## Testing a template change

After editing the template, run:

```bash
# Test compile with a known-good content fill
python scripts/test_template.py
```

This script (Phase 5 of the build plan) fills the template with a fixture body and runs `pdflatex` to confirm it compiles to one page.
