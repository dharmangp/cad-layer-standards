---
name: cad-layer-standards
description: AutoCAD layer standard (CAD Layer Colour Reference) - layer names, ACI colours, linetypes, lineweights. Use to recreate a floor plan from an attached DXF, DWG, PNG or JPEG as a new DXF on standard layers; to fix or audit a drawing's layers; to pick a layer/colour/lineweight; or to make layer scripts and templates. Triggers - "recreate this plan", "redraw in CAD", "convert image to DXF", "fix my drawing", "audit layers", "which layer".
allowed-tools: Read, Bash(python *cad_layers.py*), Bash(python *recreate.py*)
---

# CAD Layer Standards

An architectural/interior layer system from the user's **CAD Layer Colour Reference** (Excel copy in `references/`). Rules: **colour = element family**, **lineweight = drawing hierarchy**, **linetype = visibility**. The full table (65 layers) is [references/layers.csv](references/layers.csv); [references/standard.md](references/standard.md) covers plotting and naming.

All paths below are relative to this skill's folder. Run the scripts with that folder's full path, for example `python "<skill dir>/scripts/recreate.py" ...`. Needs Python 3.9+ and `pip install ezdxf opencv-python numpy matplotlib shapely` (shapely is optional; `openpyxl` only for `import-xlsx`).

## Colour code (AutoCAD ACI)

| ACI | Colour | Family |
|---|---|---|
| 1 | Red | Structure (columns, beams), dimensions, hot water, RCP AC, section marks |
| 2 | Yellow | Doors, electrical devices (switches, sockets, fans, AC points, wiring) |
| 3 | Green | Furniture, cabinets |
| 4 | Cyan | Windows, glass, centre lines, cold water, levels, revisions |
| 5 | Blue | Drainage, soil pipes, stairs |
| 6 | Magenta | Lighting, ceiling (RCP) |
| 7 | White | Walls, slabs, text, grid, title block |
| 8 | Grey | Hidden / existing, plan hatch |
| 30 | Orange | Fixtures, kitchen, section hatch (the reference shows orange without an index; ACI 30 is used) |

Lineweights (mm): 0.50 cut walls, columns · 0.35 main outlines · 0.30 uncut walls, ceiling drops · 0.25 doors, windows, furniture · 0.18 details, text, dims · 0.13 secondary, grid, wiring · 0.10 hatch (AutoCAD has no 0.10, so files use 0.09).
Linetypes: Continuous normal · HIDDEN hidden/concealed · CENTER centre line · DASHED overhead · DASHDOT reference · PHANTOM special placement.

## Layers (ACI / [linetype] / lineweight)

- **Floor plan**: A-WALL-CUT 7/0.50 · A-WALL 7/0.30 · A-COLUMN 1/0.50 · A-BEAM 1/0.35 · A-DOOR 2/0.25 · A-DOOR-SWING 2/0.18 · A-WINDOW 4/0.25 · A-GLASS 4/0.18 · A-FURNITURE 3/0.25 · A-FIXTURES 30/0.18 · A-HATCH 8/0.10 · A-DIMENSIONS 1/0.18 · A-TEXT 7/0.18 · A-CENTERLINE 4/CENTER/0.13 · A-HIDDEN 8/HIDDEN/0.13
- **Furniture**: F-BED 3/0.25 · F-SOFA 3/0.25 · F-DINING 3/0.25 · F-WARDROBE 3/0.25 · F-KITCHEN 30/0.25 · F-TV-UNIT 3/0.18 · F-STORAGE 3/0.18 · F-LOOSE-FURN 3/0.18
- **Electrical**: E-LIGHT 6/0.18 · E-CEILING-LIGHT 6/0.18 · E-DOWNLIGHT 6/0.18 · E-PENDANT 6/0.18 · E-FAN 2/0.18 · E-SWITCH 2/0.18 · E-SOCKET 2/0.18 · E-AC-POINT 2/0.18 · E-WIRING 2/0.13 · E-TEXT 7/0.18
- **Plumbing**: P-COLD-WATER 4/0.25 · P-HOT-WATER 1/0.25 · P-DRAINAGE 5/0.25 · P-SOIL-PIPE 5/HIDDEN/0.18 · P-FIXTURES 30/0.18
- **Section**: S-WALL-CUT 7/0.50 · S-SLAB 7/0.50 · S-DOOR 2/0.25 · S-FURNITURE 3/0.25 · S-HATCH 30/0.10 · S-DIM 1/0.18 · S-TEXT 7/0.18
- **Elevation**: EL-WALL 7/0.35 · EL-PANEL 7/0.25 · EL-DOOR 2/0.25 · EL-CABINET 3/0.25 · EL-GLASS 4/0.18 · EL-HATCH 1/0.10 · EL-DIM 1/0.18 · EL-TEXT 7/0.18
- **RCP (false ceiling)**: RCP-CEILING 6/0.25 · RCP-DROP 6/0.30 · RCP-LIGHT 2/0.18 · RCP-IAC 1/0.18 · RCP-DIM 1/0.18
- **General / annotation**: A-GRID 7/0.13 · A-AXIS 4/0.13 · A-LEVEL 4/0.18 · A-SECTION-MARK 1/0.18 · A-NORTH-ARROW 2/0.18 · A-REVISION 4/0.18 · A-TITLEBLOCK 7/0.18

Element not listed? Pick by drawing type (prefix), then follow the family: colour from the colour code, lineweight from the hierarchy, linetype from visibility. Name it `PREFIX-ELEMENT` and say it extends the standard.

## Recreate a plan from an attached file

Output is always a **new DXF** (millimetres) with all 65 standard layers, every object on its standard layer and ByLayer, plus an A3 paper-space layout with a title block. The source file is never changed. Always finish by looking at the preview PNG yourself and comparing it with the source.

### DXF (or DWG) source

1. `python scripts/recreate.py recreate SRC.dxf --dry-run` prints how each source layer and block is read, and writes `SRC-recreate-map.csv`. It reads layer names (WALL, DOOR, FURN, ELEC ...), block names (KING_BED -> F-BED, DOOR-900 -> A-DOOR), and object types (text -> text layer, dimensions -> dim layer, hatches -> hatch layer, door arcs -> A-DOOR-SWING), all within the drawing type (E-, S-, EL- ...).
2. Check the reading. Anything listed under "Needs review" has no match: open the CSV, fill in `target_layer` for those rows (and correct any wrong suggestions). Ask the user only when you can't tell what a layer holds.
3. `python scripts/recreate.py recreate SRC.dxf --map SRC-recreate-map.csv --title "<project>" --preview SRC-recreated.png` writes `SRC-recreated.dxf`. Unmatched objects stay on `X-REVIEW-<source layer>` (grey); say so.
4. Open the preview PNG, compare it with the source, and report the layer counts and anything left for review.

DWG files work only when the free ODA File Converter is installed. Otherwise ask the user to save as DXF from AutoCAD.

### Image source (PNG / JPEG of a plan)

You do the understanding; the scripts do exact geometry.

1. **Look** at the image. Identify walls, openings, doors, windows, furniture, fixtures, electrical symbols, text, and dimension strings.
2. **Trace**: `python scripts/recreate.py trace PLAN.png` writes `PLAN-trace.json` and `PLAN-overlay.png`. Solid fills (walls, columns) show as red regions `R1, R2 ...`, hatched walls as blue regions `H1, H2 ...` (with holes, windows left out), and straight lines are numbered (longest first). Open the overlay and match the numbers to the elements.
3. **Scale**: find a dimension string and the two points it spans in pixels, and use `"scale": {"p1": [x,y], "p2": [x,y], "mm": 3600}`. With no dimension, use a known size (door = 900, single bed 900 x 1900) and tell the user the scale is assumed. If the plan carries no dimensions or known objects, ask.
4. **Describe** the plan in `PLAN.json` in image-pixel coordinates (the format is in [references/plan-json.md](references/plan-json.md)). Reuse traced lines and regions by ID wherever they are right, and add doors, windows, text, symbols and anything the trace missed. Give every element a `layer` or a `category` (bed, sofa, wc, downlight ...). Ignore noise lines from text and dimension ticks.
5. **Build**: `python scripts/recreate.py build PLAN.json --preview PLAN-built.png` writes `PLAN.dxf`.
6. **Check**: open `PLAN-built.png` next to the source image. Fix missing or misplaced elements in the JSON and build again. Confirm one known dimension measures right in the DXF. Then report what was recreated, the scale used, and anything uncertain.

Photos taken at an angle, or very low-resolution scans, trace poorly. Say so, and rely more on hand-placed elements.

## Other tasks

```bash
python scripts/cad_layers.py list [--group electrical]        # print the standard
python scripts/cad_layers.py lisp -o layers.lsp               # AutoCAD: APPLOAD, then CREATELAYERS
python scripts/cad_layers.py scr  -o layers.scr               # AutoCAD: SCRIPT
python scripts/cad_layers.py dxf  -o template.dxf             # empty template with all layers
python scripts/cad_layers.py audit drawing.dxf                # missing / wrong / non-standard layers
python scripts/cad_layers.py map   drawing.dxf                # suggest targets for non-standard layers
python scripts/cad_layers.py fix   drawing.dxf --map drawing-layermap.csv [--bylayer] [--dry-run]
python scripts/cad_layers.py import-xlsx "references/CAD Layer Colour Reference.xlsx"   # after the user edits the Excel
python scripts/recreate.py preview drawing.dxf                # render any DXF to PNG
```

**Fix vs recreate**: `fix` edits the user's own drawing in place of layers (a copy, `-standard.dxf`). Use it when they want to keep their file, blocks and settings. `recreate` makes a fresh, clean drawing. For `fix`: audit, then map, then show the mapping and get the user's OK, then dry run, then fix, then audit again. `--bylayer` resets per-object overrides; `--add-missing` adds the rest of the standard; `--in-place` overwrites and keeps a `.bak`.

**Changing the standard**: the user edits the Excel file, then you run `import-xlsx`. It reports every added, removed and changed layer.
