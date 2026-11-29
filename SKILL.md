---
name: cad-layer-standards
description: Architectural / interior AutoCAD layer standard - layer names, ACI colours, linetypes and lineweights for floor plans, furniture, electrical, plumbing, sections, elevations, RCP (false ceiling) and annotation. Use when setting up CAD layers, choosing a layer/colour/lineweight for an element, writing AutoLISP/SCR/DXF that creates layers, building a drawing template, auditing a DWG/DXF's layers against the standard, or fixing/cleaning up a CAD file so it follows the standard (moving objects to the right layers, correcting layer colours/linetypes/lineweights, removing per-object overrides). Triggers on "layer standard", "AutoCAD layers", "which layer", "lineweight", "colour code", "plot style", "RCP layers", "electrical layout layers", "audit layers", "create layers script", "fix my drawing", "clean up layers", "apply the layer standard", "standardise this DWG/DXF".
allowed-tools: Read, Bash(python *cad_layers.py*)
---

# CAD Layer Standards

A compact architectural/interior layer system: **colour = element family**, **lineweight = drawing hierarchy**, **linetype = visibility**. The full table (65 layers) lives in [references/layers.csv](references/layers.csv); the rationale and print guidance in [references/standard.md](references/standard.md).

## Colour code (AutoCAD ACI)

| ACI | Colour | Used for |
|---|---|---|
| 1 | Red | Structure (columns, beams), dimensions, hot water, revisions |
| 2 | Yellow | Doors, electrical devices (switches, sockets, fans, wiring) |
| 3 | Green | Furniture |
| 4 | Cyan | Windows, glass, centre lines, grids, cold water, AC points |
| 5 | Blue | Plumbing drainage / soil, stairs |
| 6 | Magenta | Ceiling (RCP) and lighting |
| 7 | White | Main walls, slabs, text, title block |
| 8 | Grey | Hidden / existing, storage, panels, section/elevation hatch |
| 9 | Light grey | Plan hatch & pattern |
| 30 | Orange | Fixtures, kitchen, levels (accent outside the 1-9 key) |

## Lineweight hierarchy (mm)

| mm | Use |
|---|---|
| 0.50 | Cut walls, columns, cut slabs |
| 0.35 | Main outlines (beams, elevation walls) |
| 0.30 | Uncut walls, drainage, ceiling drops |
| 0.25 | Doors, windows, furniture, primary services |
| 0.18 | Details, text, dimensions, devices |
| 0.13 | Secondary lines: grids, centre lines, hidden, wiring |
| 0.10 | Hatch and patterns (AutoCAD has no 0.10; scripts use 0.09) |

## Linetypes

Continuous = normal · HIDDEN = hidden objects / concealed pipes · CENTER = centre lines · DASHED = overhead · DASHDOT = reference · PHANTOM = special placement.

## Layers by drawing type

Prefixes: `A-` architecture/plan, `F-` furniture, `E-` electrical, `P-` plumbing, `S-` section, `EL-` elevation, `RCP-` reflected ceiling plan.

- **Floor plan**: A-WALL-CUT 7/0.50 · A-WALL 7/0.30 · A-COLUMN 1/0.50 · A-BEAM 1/0.35 · A-DOOR 2/0.25 · A-DOOR-SWING 2/0.18 · A-WINDOW 4/0.25 · A-GLASS 4/0.18 · A-FURNITURE 3/0.25 · A-FIXTURES 30/0.18 · A-HATCH 9/0.10 · A-DIMENSIONS 1/0.18 · A-TEXT 7/0.18 · A-CENTERLINE 4/CENTER/0.13 · A-HIDDEN 8/HIDDEN/0.13
- **Furniture**: F-BED, F-SOFA, F-DINING, F-WARDROBE 3/0.25 · F-KITCHEN 30/0.25 · F-TV-UNIT 3/0.18 · F-STORAGE 8/0.18 · F-LOOSE-FURN 3/0.18
- **Electrical**: E-LIGHT, E-CEILING-LIGHT, E-DOWNLIGHT, E-PENDANT 6/0.18 · E-FAN, E-SWITCH, E-SOCKET 2/0.18 · E-AC-POINT 4/0.18 · E-WIRING 2/0.13 · E-TEXT 7/0.18
- **Plumbing**: P-COLD-WATER 4/0.25 · P-HOT-WATER 1/0.25 · P-DRAINAGE 5/0.30 · P-SOIL-PIPE 5/HIDDEN/0.18 · P-FIXTURES 30/0.18
- **Section**: S-WALL-CUT, S-SLAB 7/0.50 · S-DOORW 2/0.25 · S-FURNITURE 3/0.25 · S-HATCH 8/0.10 · S-DIM 1/0.18 · S-TEXT 7/0.18
- **Elevation**: EL-WALL 7/0.35 · EL-PANEL 8/0.25 · EL-DOORWIN 2/0.25 · EL-CABINET 3/0.25 · EL-GLASS 4/0.18 · EL-HATCH 8/0.10 · EL-DIM 1/0.18 · EL-TEXT 7/0.18
- **RCP (false ceiling)**: RCP-CEILING 6/0.25 · RCP-DROP 6/0.30 · RCP-LIGHT 2/0.18 · RCP-HVAC 2/0.18 · RCP-DIM 1/0.18
- **General / annotation**: A-GRID, A-AXIS 4/0.13 · A-LEVEL 30/0.18 · A-SECTION-MARK 4/0.18 · A-NORTH-ARROW 2/0.18 · A-REVISION 1/0.18 · A-TITLEBLOCK 7/0.18

(Format: ACI colour / [linetype if not Continuous] / lineweight mm.)

## How to use this skill

**Answering "which layer?"** - Pick by drawing type first (prefix), then element. If an element isn't listed, follow the family rules: colour by element family from the colour table, lineweight by its place in the hierarchy (cut > outline > object > detail > secondary > hatch), linetype by visibility. Propose a name in the same `PREFIX-ELEMENT` pattern and say it's an extension of the standard.

**Generating layers** - Use the bundled script (stdlib only; DXF output needs `ezdxf`). Run it from this skill's directory:

```bash
python scripts/cad_layers.py list [--group electrical]          # print the table
python scripts/cad_layers.py lisp  -o layers.lsp [--group ...]  # AutoLISP: APPLOAD, then type CREATELAYERS
python scripts/cad_layers.py scr   -o layers.scr [--group ...]  # AutoCAD script: SCRIPT command
python scripts/cad_layers.py dxf   -o template.dxf [--group ...] # DXF with all layers (pip install ezdxf)
python scripts/cad_layers.py audit drawing.dxf                  # compare a DXF's layers to the standard
python scripts/cad_layers.py map   drawing.dxf                  # suggest standard targets -> drawing-layermap.csv
python scripts/cad_layers.py fix   drawing.dxf --map drawing-layermap.csv [--bylayer] [--add-missing] [--dry-run]
```

`--group` can repeat: `floor-plan`, `furniture`, `electrical`, `plumbing`, `section`, `elevation`, `rcp`, `general`. DWG works for `audit`, `map` and `fix` only when the free ODA File Converter is installed; otherwise ask the user to save as DXF from AutoCAD.

**Auditing** - `audit` reports missing standard layers, layers whose colour/linetype/lineweight differ from the standard, and non-standard layers. Exit code 1 means mismatched or non-standard layers remain.

## Fixing a drawing

When the user asks to fix, clean up or standardise a CAD file, follow these steps in order:

1. **Audit** the file and summarise what's wrong in a few lines.
2. **Map**: run `map` and show the suggested `source -> target` list with entity counts. Check each suggestion yourself against what the layer probably holds (the name and the standard). Edit the CSV where a suggestion is wrong. Leave `target_layer` blank for layers that should stay as they are, such as xref, survey or consultant layers. Ask the user to confirm the mapping before changing anything; this is the one review step.
3. **Dry run**: run `fix ... --map <csv> --dry-run` and show the change log.
4. **Fix**: run it for real. By default it writes `<name>-standard.dxf` next to the original and leaves the original untouched. Use `--in-place` only if the user asks; it keeps a `.bak` copy.
5. **Re-audit** the output and report what changed and what's left, for example unmapped layers, or missing standard layers that are just unused.

What `fix` changes:
- Moves every object (model space, paper space, inside block definitions, attributes) from each mapped layer to its standard layer, then deletes the emptied layer. If the current layer was one of them, it switches to the new layer.
- Sets the colour, linetype and lineweight of every standard layer in the drawing, loading HIDDEN/CENTER/etc. if they're missing. On/off, freeze and lock states are kept.
- `--bylayer`: resets per-object colour/linetype/lineweight overrides to ByLayer on objects that sit on standard layers. Recommend it, because the standard says objects stay ByLayer, but say it changes how overridden objects look.
- `--add-missing`: adds the rest of the standard's layers (limit with `--group`) so the file works as a template.
- `--auto-map`: moves objects using the suggestions without review. Use it only when the user explicitly says to skip the review.

It doesn't change geometry, blocks' own names, text content, dimension styles, plot styles or xrefs. Layer names that differ from the standard only in letter case are left as they are (and reported).

## Rules of thumb

- Walls = White, Columns = Red, Doors = Yellow, Windows = Cyan, Furniture = Green.
- Electrical = Magenta (lights) / Yellow (devices); Plumbing = Cyan (cold) / Red (hot) / Blue (drain).
- Text & dimensions: text White, dimensions Red. Hatch on Grey/Light grey at 0.10.
- Keep colour ByLayer on objects; never override colour per object.
- Lineweights only print as set if the plot style (CTB) uses "Use object lineweight" - see references/standard.md.
