# cad-layer-standards

A [Claude Code](https://claude.com/claude-code) skill that gives Claude an architectural / interior AutoCAD layer standard: 65 layers with names, ACI colours, linetypes and lineweights for floor plans, furniture, electrical, plumbing, sections, elevations, RCP (false ceiling) and annotation. It also ships a small tool that generates the layers for AutoCAD and audits drawings against the standard.

## What Claude can do with it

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
| Grey (8) | Hidden / existing |
| Light grey (9) | Hatch & pattern |

| Lineweight (mm) | Use |
|---|---|
| 0.50 | Cut walls, columns |
| 0.35 | Main outlines |
| 0.25 | Doors, furniture |
| 0.18 | Details, text |
| 0.13 | Secondary lines |
| 0.10* | Hatch, patterns |

\* AutoCAD has no 0.10 mm lineweight; the generator uses 0.09.

Full table: [references/layers.csv](references/layers.csv). Rationale and plotting notes: [references/standard.md](references/standard.md).

## Install

Personal (all projects). The repo is private, so cloning needs GitHub access (for example after `gh auth login`):

```powershell
git clone https://github.com/dharmangp/cad-layer-standards "$env:USERPROFILE\.claude\skills\cad-layer-standards"
```

```bash
git clone https://github.com/dharmangp/cad-layer-standards ~/.claude/skills/cad-layer-standards
```

Single project: clone into `<project>/.claude/skills/cad-layer-standards` instead. Restart Claude Code; the skill loads when you ask about CAD layers.

## Tool usage

Requires Python 3.9+. `dxf` and `audit` also need `pip install ezdxf`.

```bash
python scripts/cad_layers.py list --group electrical
python scripts/cad_layers.py lisp -o layers.lsp      # AutoCAD: APPLOAD layers.lsp, then CREATELAYERS
python scripts/cad_layers.py scr  -o layers.scr      # AutoCAD: SCRIPT layers.scr
python scripts/cad_layers.py dxf  -o template.dxf    # DXF with all 65 layers
python scripts/cad_layers.py audit drawing.dxf       # exit code 1 if mismatched/non-standard layers
python scripts/cad_layers.py map   drawing.dxf       # suggested mapping -> drawing-layermap.csv (review it)
python scripts/cad_layers.py fix   drawing.dxf --map drawing-layermap.csv --bylayer --dry-run
python scripts/cad_layers.py fix   drawing.dxf --map drawing-layermap.csv --bylayer   # -> drawing-standard.dxf
```

`fix` options: `--bylayer` (reset object overrides), `--add-missing` (add the rest of the standard layers), `--auto-map` (use suggestions without review), `--in-place` (overwrite, keeping `.bak`), `--dry-run`.

**DWG files:** install the free [ODA File Converter](https://www.opendesign.com/guestfiles/oda_file_converter) and `audit`/`map`/`fix` read and write `.dwg` directly. Without it, save as DXF from AutoCAD first.

Groups: `floor-plan`, `furniture`, `electrical`, `plumbing`, `section`, `elevation`, `rcp`, `general` (repeat `--group` to combine).

## License

MIT
