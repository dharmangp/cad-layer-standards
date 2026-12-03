# cad-layer-standards

A skill for [Claude Code](https://claude.com/claude-code) and [Codex](https://developers.openai.com/codex) that gives the agent an architectural / interior AutoCAD layer standard: 65 layers with names, ACI colours, linetypes and lineweights for floor plans, furniture, electrical, plumbing, sections, elevations, RCP (false ceiling) and annotation. It also ships a small tool that generates the layers for AutoCAD and audits drawings against the standard.

## What the agent can do with it

- **Recreate a plan** from an attached DXF, DWG, PNG or JPEG as a new DXF on the standard layers, with an A3 layout and a preview image to check against the source

- Answer "which layer / colour / lineweight should X go on?"
- Extend the standard consistently for elements that aren't listed
- Generate an AutoLISP command, an AutoCAD script or a DXF template with the layers
- Audit a DXF's layers: missing layers, wrong colour/linetype/lineweight, non-standard layers
- **Fix a drawing**: move objects from non-standard layers onto standard ones (after you approve a mapping), correct layer properties, and reset per-object overrides to ByLayer. Saves a new `-standard` file and leaves your original untouched.

## The standard at a glance

| Colour (ACI) | Family |
|---|---|
| Red (1) | Structure, dimensions |
| Yellow (2) | Doors & electrical |
| Green (3) | Furniture |
| Cyan (4) | Windows & centre lines |
| Blue (5) | Plumbing & stairs |
| Magenta (6) | Text & ceiling / lighting |
| White (7) | Main walls |
| Grey (8) | Hidden / existing, hatch |
| Orange (30) | Fixtures, kitchen (no index in the reference) |

| Lineweight (mm) | Use |
|---|---|
| 0.50 | Cut walls, columns |
| 0.35 | Main outlines |
| 0.25 | Doors, furniture |
| 0.18 | Details, text |
| 0.13 | Secondary lines |
| 0.10* | Hatch, patterns |

\* AutoCAD has no 0.10 mm lineweight; the generator uses 0.09.

Source of truth: [references/CAD Layer Colour Reference.xlsx](references/CAD%20Layer%20Colour%20Reference.xlsx), imported into [references/layers.csv](references/layers.csv). Rationale and plotting notes: [references/standard.md](references/standard.md).

## Install

The repo is private, so cloning needs GitHub access (for example after `gh auth login`). Then install the requirements:

```powershell
pip install ezdxf opencv-python numpy matplotlib shapely openpyxl
```

**Claude Code** (all projects):

```powershell
git clone https://github.com/dharmangp/cad-layer-standards "$env:USERPROFILE\.claude\skills\cad-layer-standards"
```

**Codex** (all projects):

```powershell
git clone https://github.com/dharmangp/cad-layer-standards "$env:USERPROFILE\.codex\skills\cad-layer-standards"
```

For a single project, clone into `<project>/.claude/skills/` (Claude Code) or `<project>/.codex/skills/` (Codex) instead. Restart the agent afterwards. To update, run `git pull` in the skill folder.

## Recreating a plan

Attach a plan and ask, for example: *"Recreate this plan in CAD using the layer standard."*

- **DXF/DWG**: the agent reads each layer, block and object type, sends it to the right standard layer, asks about anything it can't place, and writes `<name>-recreated.dxf`. DWG needs the free ODA File Converter.
- **PNG/JPEG**: the agent looks at the image. `recreate.py trace` finds the solid walls and straight lines, the agent works out the scale from a dimension and describes the plan (walls, doors, windows, furniture, text, dimensions) in a JSON file ([format](references/plan-json.md)), and `recreate.py build` draws it exactly on the standard layers.
- Every result is a new DXF in millimetres with all 65 standard layers, objects ByLayer, an A3 layout with a title block, and a PNG preview the agent compares against the source.

## Tool usage

Requires Python 3.9+ and the packages in [requirements.txt](requirements.txt).

```bash
python scripts/cad_layers.py list --group electrical
python scripts/cad_layers.py lisp -o layers.lsp      # AutoCAD: APPLOAD layers.lsp, then CREATELAYERS
python scripts/cad_layers.py scr  -o layers.scr      # AutoCAD: SCRIPT layers.scr
python scripts/cad_layers.py dxf  -o template.dxf    # DXF with all 65 layers
python scripts/cad_layers.py audit drawing.dxf       # exit code 1 if mismatched/non-standard layers
python scripts/cad_layers.py map   drawing.dxf       # suggested mapping -> drawing-layermap.csv (review it)
python scripts/cad_layers.py fix   drawing.dxf --map drawing-layermap.csv --bylayer --dry-run
python scripts/cad_layers.py fix   drawing.dxf --map drawing-layermap.csv --bylayer   # -> drawing-standard.dxf
python scripts/recreate.py recreate drawing.dxf --dry-run   # how each layer/block will be read
python scripts/recreate.py recreate drawing.dxf --map drawing-recreate-map.csv --preview out.png
python scripts/recreate.py trace plan.png                  # plan-trace.json + plan-overlay.png
python scripts/recreate.py build plan.json --preview plan.png
python scripts/cad_layers.py import-xlsx "references/CAD Layer Colour Reference.xlsx"
```

`fix` options: `--bylayer` (reset object overrides), `--add-missing` (add the rest of the standard layers), `--auto-map` (use suggestions without review), `--in-place` (overwrite, keeping `.bak`), `--dry-run`.

**DWG files:** install the free [ODA File Converter](https://www.opendesign.com/guestfiles/oda_file_converter) and `audit`/`map`/`fix` read and write `.dwg` directly. Without it, save as DXF from AutoCAD first.

Groups: `floor-plan`, `furniture`, `electrical`, `plumbing`, `section`, `elevation`, `rcp`, `general` (repeat `--group` to combine).

## License

MIT
