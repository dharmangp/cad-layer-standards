# CAD Layer Standard - Reference

Plan your layers, design with clarity.

## 1. Three independent axes

| Axis | Encodes | Why |
|---|---|---|
| Colour (ACI) | Element family (structure, doors, furniture, services...) | Instantly readable on screen; maps to CTB pens if needed |
| Lineweight | Hierarchy (what's cut vs. seen vs. detail) | Gives the printed drawing depth |
| Linetype | Visibility (seen, hidden, overhead, centre) | Communicates what isn't physically visible |

Keep them independent: don't use colour to imply lineweight unless you plot with a colour-dependent (CTB) style that is mapped accordingly.

## 2. Colour code reference

| ACI | Colour | Family |
|---|---|---|
| 1 | Red | Structure |
| 2 | Yellow | Doors & electrical |
| 3 | Green | Furniture |
| 4 | Cyan | Windows & centre line |
| 5 | Blue | Plumbing & stairs |
| 6 | Magenta | Text & ceiling (this standard uses it for ceiling and lighting) |
| 7 | White | Main walls |
| 8 | Grey | Hidden / existing |
| 9 | Light grey | Hatch & pattern |

Orange appears on the fixture, kitchen and section-hatch layers but has no index in the reference ("Not shown"); ACI 30 is used. Light grey (9) is in the key but no layer in the current table uses it.

## 3. Line types

| Linetype | AutoCAD name | Meaning |
|---|---|---|
| Continuous | CONTINUOUS | Normal line |
| Hidden | HIDDEN | Hidden objects, concealed pipes |
| Center | CENTER | Centre line |
| Dashed | DASHED | Overhead (lofts, beams above, canopies) |
| Dash dot | DASHDOT | Reference |
| Phantom | PHANTOM | Special placement |

Load non-continuous linetypes from `acad.lin` (imperial) or `acadiso.lin` (metric); set `LTSCALE`/`PSLTSCALE` so dashes read at plot scale.

## 4. Lineweight hierarchy

| mm | Use |
|---|---|
| 0.50 | Cut walls, columns |
| 0.35 | Main outlines |
| 0.25 | Doors, furniture |
| 0.18 | Details, text |
| 0.13 | Secondary lines |
| 0.10 | Hatch, patterns |

0.30 is also used (A-WALL, P-DRAINAGE, RCP-DROP) between outlines and objects.

AutoCAD only accepts fixed lineweights (0.05, 0.09, 0.13, 0.15, 0.18, 0.20, 0.25, 0.30, 0.35, 0.40, 0.50 ...). 0.10 is not one of them, so the generator writes 0.09 for hatch layers and the audit expects 0.09.

## 5. Plotting

- With a **named/STB** or **monochrome.ctb** using "Use object lineweight", the layer lineweights above print directly. This is the recommended setup.
- With a **colour CTB** that assigns lineweight per colour, the per-layer lineweights are overridden - either set the CTB pens to "Use object lineweight" or accept the CTB's mapping.
- Turn on `LWDISPLAY` to preview weights on screen.

## 6. Naming convention

`PREFIX-ELEMENT[-SUBTYPE]`, uppercase, hyphen-separated.

| Prefix | Discipline / drawing |
|---|---|
| A- | Architecture: floor plan + general annotation |
| F- | Furniture layout |
| E- | Electrical layout |
| P- | Plumbing layout |
| S- | Section drawings |
| EL- | Elevation drawings |
| RCP- | Reflected ceiling (false ceiling) plan |

Extending: new layers follow the same prefix, take the colour of their family and the lineweight of their hierarchy level. Examples: `A-STAIR` Blue/0.25, `E-DATA` Yellow/0.18, `RCP-COVE` Magenta/0.18, `A-OVERHEAD` Grey/DASHED/0.13.

## 7. Source of truth

The standard is the user's Excel file `references/CAD Layer Colour Reference.xlsx` (sheet "Layer Reference"). `references/layers.csv` is generated from it by `python scripts/cad_layers.py import-xlsx "references/CAD Layer Colour Reference.xlsx"`. Edit the Excel file, then re-import; never hand-edit the CSV except for the description column, which the import keeps.

Notable values from the reference: A-HATCH is Grey (8), S-HATCH is Orange, EL-HATCH is Red, A-GRID is White, and RCP-IAC (ceiling AC) is Red.
