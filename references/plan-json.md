# Plan JSON (input to `recreate.py build`)

```json
{
  "title": "Flat 3B - Ground floor",
  "trace": "plan-trace.json",
  "coords": "px",
  "scale": {"p1": [150, 990], "p2": [1350, 990], "mm": 8000},
  "annotation_scale": 100,
  "elements": [
    {"region": "R1", "layer": "A-WALL-CUT", "hatch": "solid"},
    {"type": "window", "p1": [375, 167], "p2": [600, 167], "depth": 34.5},
    {"type": "door", "hinge": [843, 450], "jamb": [843, 585], "swing_toward": [977, 450]},
    {"segments": [2, 3, 4, 5, 6], "category": "bed"},
    {"type": "text", "text": "BEDROOM", "at": [1015, 335]},
    {"type": "dim", "p1": [150, 900], "p2": [1350, 900], "offset": -90}
  ]
}
```

## Top level

| Key | Meaning |
|---|---|
| `coords` | `"px"`: image pixels (origin top-left, y down). `"mm"`: drawing millimetres (y up). |
| `scale` | Needed for px. Either `{"mm_per_px": 6.67}`, or `{"p1", "p2", "mm"}`: two pixel points and the real distance between them. |
| `trace` | Path to the `trace` JSON (relative to this file). Lets elements reuse `segments` and `region`s by ID. It also supplies the image height. |
| `image` | `{"height": px}`. Only needed for px without a trace. |
| `annotation_scale` | Plot scale for text and dimension sizes (default 100, meaning 1:100). Text defaults to 2.5 mm on paper. |
| `text_height_mm` | Override the default text height (model mm). |
| `extra_layers` | Layers the standard lacks, e.g. `[{"layer": "A-STAIR", "aci": 5, "lineweight_mm": 0.25, "description": "stairs"}]` (optional `linetype`). Follow the family rules, and tell the user they extend the standard. |

Lengths such as `thickness`, `depth`, `radius` and `offset` are in the same units as `coords` (pixels when px), so measure them on the image. Keys ending in `_mm` are always millimetres.

## Layer for each element

Set one of:
- `"layer": "F-SOFA"`, an exact standard layer name, or
- `"category": "sofa"`, free text matched to a layer (bed, sofa, dining, wardrobe, kitchen, tv, storage, chair, wc, basin, shower, downlight, pendant, fan, switch, socket, ac, cold water, drain, ceiling, grid ...).

If neither is set, the type's default is used: wall/region -> A-WALL-CUT, door -> A-DOOR (+ A-DOOR-SWING), window -> A-WINDOW (+ A-GLASS), column -> A-COLUMN (+ A-HATCH), text -> A-TEXT, dim -> A-DIMENSIONS, hatch -> A-HATCH, symbol -> its electrical layer. Anything else must have a layer or category.

Use `A-WALL-CUT` for walls cut by the plan (the usual case) and `A-WALL` for low or uncut walls. For electrical or RCP drawings, use the E- and RCP- layers.

## Element types

| Type | Keys | Draws |
|---|---|---|
| `segments` (no `type`) | `segments: [ids]` | traced lines as LINEs |
| `region` (no `type`) | `region: "R1"`/`"H1"` or `regions: [...]`, `hatch: "solid"`/`true`, `pattern`, `pattern_scale`, `hatch_layer` | traced solid (R) or hatched-wall (H) area as closed outlines (holes included), optionally hatched (on A-HATCH) |
| `wall` | `points` (centre line), `thickness`, `closed`, `hatch` | wall outline. Segments are merged into one clean outline when shapely is installed. |
| `column` | `p1`, `p2` (corners), `hatch` (default true) | column outline + ANSI31 hatch |
| `door` | `hinge`, `jamb` (other side of the opening), `swing_toward` (any point on the side it opens into) | leaf at 90° on A-DOOR, arc on A-DOOR-SWING |
| `window` | `p1`, `p2` (opening ends, on the wall centre line), `depth` (wall thickness), `double_glazed` (default true) | frame on A-WINDOW, glass lines on A-GLASS |
| `line` | `points: [a, b]` | LINE |
| `polyline` | `points`, `closed` | LWPOLYLINE |
| `rect` | `p1`, `p2` (opposite corners) | closed rectangle, e.g. furniture |
| `circle` | `center`, `radius` | CIRCLE |
| `arc` | `center`, `start`, `end` (points), `short` (default true) | ARC |
| `text` | `text`, `at` (centre), `height_mm`, `rotation` | TEXT |
| `dim` | `p1`, `p2`, `offset` (+ is left of p1 -> p2 as seen on screen; - is right) or `offset_mm`, `text` (override) | aligned dimension, architectural ticks |
| `hatch` | `points` (boundary), `pattern` (ANSI31, SOLID, ...), `pattern_scale` | HATCH |
| `symbol` | `kind`: downlight, light, ceiling-light, pendant, fan, switch, socket, ac-point, rcp-light, rcp-ac; `at`; `size_mm` | electrical symbol on its layer |

`note` is ignored; use it to record what an element is.

## Tips

- Walls drawn solid in the image: use their trace `region`s. Walls drawn as two thin lines: use `wall` with a centre line and thickness (cleaner), or the traced `segments` on A-WALL-CUT.
- Draw openings by leaving gaps in walls, then put the door or window in the gap.
- Rooms in the image usually line up. Snap coordinates of the same wall to the same value.
- Check the scale by dimensioning one known distance and reading it back in the built DXF.
