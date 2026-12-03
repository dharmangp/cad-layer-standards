#!/usr/bin/env python3
"""Recreate a plan as a new, clean DXF on the standard layers.

Subcommands:
  recreate SRC.dxf|.dwg   copy a vector drawing into a new DXF, putting every object on
                          its standard layer (use --dry-run first to see the classification)
  trace    IMAGE          find straight lines and solid wall areas in a PNG/JPEG plan;
                          writes trace.json and an overlay PNG with numbered lines
  build    PLAN.json      draw a plan described in JSON (usually read from an image) into a new DXF
  preview  DRAWING.dxf    render a DXF to PNG so it can be compared with the source

Needs ezdxf. trace needs opencv-python + numpy; build uses shapely (optional) to merge walls;
preview needs matplotlib. DWG input needs ODA File Converter.
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import re
import sys
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cad_layers as cl  # noqa: E402

STD = {r["layer"].upper(): r for r in cl.load_layers()}
REVIEW_PREFIX = "X-REVIEW-"
REVIEW_ACI = 8

DIM_TYPES = {"DIMENSION", "ARC_DIMENSION", "LARGE_RADIAL_DIMENSION", "LEADER", "MULTILEADER", "TOLERANCE"}
TEXT_TYPES = {"TEXT", "MTEXT", "ATTRIB", "ATTDEF"}
TEXT_BY_FAMILY = {"E-": "E-TEXT", "S-": "S-TEXT", "EL-": "EL-TEXT"}
DIM_BY_FAMILY = {"S-": "S-DIM", "EL-": "EL-DIM", "RCP-": "RCP-DIM"}
HATCH_BY_FAMILY = {"S-": "S-HATCH", "EL-": "EL-HATCH"}
DIM_LAYERS = {"A-DIMENSIONS", "S-DIM", "EL-DIM", "RCP-DIM"}
TEXT_LAYERS = {"A-TEXT", "E-TEXT", "S-TEXT", "EL-TEXT"}
ANNOTATION_LAYERS = {"A-TITLEBLOCK", "A-REVISION", "A-LEVEL", "A-NORTH-ARROW", "A-SECTION-MARK", "A-GRID", "A-AXIS"}
SHEETS = {"A4": (297, 210), "A3": (420, 297), "A2": (594, 420), "A1": (841, 594), "A0": (1189, 841)}
SCALES = [1, 2, 5, 10, 20, 25, 50, 75, 100, 125, 150, 200, 250, 500, 1000, 2000, 5000]
UNIT_MM = {0: 1.0, 1: 25.4, 2: 304.8, 4: 1.0, 5: 10.0, 6: 1000.0}


def ezdxf_mod():
    return cl.need_ezdxf()


def family(layer: str | None) -> str:
    u = (layer or "").upper()
    for p in ("RCP-", "EL-", "S-", "E-", "P-", "F-", "A-"):
        if u.startswith(p):
            return p
    return "A-"


def std_layer(name: str) -> str:
    r = STD.get(name.strip().upper())
    if not r:
        sys.exit(f"'{name}' is not a layer in the standard (see references/layers.csv)")
    return r["layer"]


def new_standard_doc(insunits: int = 4):
    ezdxf = ezdxf_mod()
    doc = ezdxf.new("R2018", setup=True, units=insunits)
    doc.header["$MEASUREMENT"] = 0 if insunits in (1, 2) else 1  # inches/feet -> acad.lin sizes
    cl.ensure_linetypes(doc, cl.used_linetypes(cl.load_layers()), replace=True)
    for r in cl.load_layers():
        lay = doc.layers.get(r["layer"]) if doc.layers.has_entry(r["layer"]) else doc.layers.add(r["layer"])
        cl.apply_standard(lay, r)
    if not doc.layers.has_entry("Defpoints"):
        doc.layers.add("Defpoints", color=7).dxf.plot = 0
    return doc


def bylayer(e) -> None:
    for attr, value in (("color", 256), ("linetype", "BYLAYER"), ("lineweight", -1)):
        if e.dxf.is_supported(attr):
            e.dxf.set(attr, value)
    if e.dxf.hasattr("true_color"):
        e.dxf.discard("true_color")


def set_layer(e, layer: str) -> None:
    """Set the layer on an entity and its linked sub-entities (polyline vertices, SEQEND)."""
    e.dxf.layer = layer
    if e.dxftype() == "POLYLINE":
        for v in e.vertices:
            v.dxf.layer = layer
    seqend = getattr(e, "seqend", None)
    if seqend is not None:
        seqend.dxf.layer = layer


def dim_geometry_on_layer(dim) -> None:
    """Put a dimension's generated geometry on the dimension's own layer (ByLayer), so it
    shows in the layer colour in every viewer, not only those that resolve ByBlock."""
    blk = dim.get_geometry_block()
    if blk is None:
        return
    for e in blk:
        if e.dxf.is_supported("layer") and e.dxf.get("layer", "0").upper() != "DEFPOINTS":
            e.dxf.layer = dim.dxf.layer
            bylayer(e)


def regenerate_dimensions(doc) -> int:
    """Rebuild dimension geometry blocks (they are not always copied between drawings)."""
    n = 0
    for layout in [doc.modelspace(), *[b for b in doc.blocks if not b.name.startswith("*")]]:
        for dim in layout.query("DIMENSION"):
            try:
                ov = dim.override()
                ov.update({"dimclrd": 0, "dimclre": 0, "dimclrt": 0})  # ByBlock = colour of the dimension's layer
                ov.render()
                dim_geometry_on_layer(dim)
                n += 1
            except Exception as exc:  # keep going; report the odd one
                print(f"  could not regenerate a dimension on {dim.dxf.layer}: {exc}")
    return n


def byblock(e) -> None:
    for attr, value in (("color", 0), ("linetype", "BYBLOCK"), ("lineweight", -2)):
        if e.dxf.is_supported(attr):
            e.dxf.set(attr, value)
    if e.dxf.hasattr("true_color"):
        e.dxf.discard("true_color")


# ======================================================================= vector recreate
def load_overrides(path: str | None) -> dict[str, str]:
    """source_layer -> target_layer ('' = send to review)."""
    if not path:
        return {}
    out = {}
    with open(path, newline="", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            src = (row.get("source_layer") or "").strip()
            dst = (row.get("target_layer") or "").strip()
            if src:
                out[src.upper()] = std_layer(dst) if dst else ""
    return out


def base_target(src_layer: str, overrides: dict) -> str | None:
    u = src_layer.upper()
    if u in overrides:
        return overrides[u] or None
    if u in STD:
        return STD[u]["layer"]
    t, _ = cl.suggest_layer(src_layer)
    return t or None


def classify_entity(e, overrides: dict, block_hint: dict) -> tuple[str | None, str]:
    """Return (standard layer or None, reason)."""
    t = e.dxftype()
    src = e.dxf.get("layer", "0")
    base = base_target(src, overrides)
    why = f"layer '{src}'" if base else ""
    if t == "INSERT":
        # A block's name is usually more specific than its layer (KING_BED on FURN -> F-BED),
        # unless the user mapped the layer or it is already a standard layer.
        name = e.dxf.name
        bt, _ = cl.suggest_layer(name)
        user_chose = bool(overrides.get(src.upper())) or src.upper() in STD
        if bt and not user_chose:
            base, why = bt, f"block name '{name}'"
        elif base is None and block_hint.get(name.upper()):
            base, why = block_hint[name.upper()], f"layer used inside block '{name}'"
    fam = family(base)
    if t in DIM_TYPES:
        return (base if base in DIM_LAYERS else DIM_BY_FAMILY.get(fam, "A-DIMENSIONS")), "dimension/leader"
    if t in TEXT_TYPES:
        if base in ANNOTATION_LAYERS or base in TEXT_LAYERS:
            return base, why
        return TEXT_BY_FAMILY.get(fam, "A-TEXT"), "text"
    if t == "HATCH":
        if base and "HATCH" in base:
            return base, why
        return HATCH_BY_FAMILY.get(fam, "A-HATCH"), "hatch"
    if t == "ARC" and base == "A-DOOR":
        return "A-DOOR-SWING", "arc on a door layer"
    return base, why


def review_layer(doc, src_layer: str) -> str:
    name = REVIEW_PREFIX + re.sub(r'[<>/\\":;?*|=`]', "_", src_layer)[:200]
    if not doc.layers.has_entry(name):
        doc.layers.add(name, color=REVIEW_ACI, lineweight=18)
    return name


def graphic_entities(container):
    for e in container:
        if e.is_alive and e.dxf.is_supported("layer"):
            yield e


def cmd_recreate(args) -> int:
    ezdxf = ezdxf_mod()
    from ezdxf.addons import Importer

    src = cl.read_cad(args.file)
    overrides = load_overrides(args.map)
    insunits = src.header.get("$INSUNITS", 4) or 4
    dst = new_standard_doc(insunits)
    for var in ("$LTSCALE", "$MEASUREMENT"):
        if var in src.header:
            dst.header[var] = src.header[var]
    imp = Importer(src, dst)
    imp.import_modelspace()
    imp.finalize()
    msp = dst.modelspace()

    # What layer does each simple block draw on? (helps classify inserts on layer 0)
    block_layers: dict[str, set] = {}
    for blk in dst.blocks:
        if blk.name.upper().startswith(("*MODEL_SPACE", "*PAPER_SPACE", "*D")):
            continue
        block_layers[blk.name.upper()] = {e.dxf.layer.upper() for e in graphic_entities(blk)}
    block_hint = {}
    for name, layers in block_layers.items():
        named = layers - {"0"}
        if len(named) == 1:
            block_hint[name] = base_target(next(iter(named)), overrides)

    insert_target: dict[str, Counter] = defaultdict(Counter)
    placed: Counter = Counter()
    review: dict[str, Counter] = defaultdict(Counter)
    reasons: dict[str, str] = {}

    def place(e, target, reason):
        src_layer = e.dxf.get("layer", "0")
        if target:
            set_layer(e, target)
            placed[target] += 1
            reasons.setdefault(f"{src_layer} -> {target}", reason)
        else:
            set_layer(e, review_layer(dst, src_layer))
            review[src_layer][e.dxftype()] += 1
        bylayer(e)

    for e in list(graphic_entities(msp)):
        target, reason = classify_entity(e, overrides, block_hint)
        place(e, target, reason)
        if e.dxftype() == "INSERT":
            insert_target[e.dxf.name.upper()][target] += 1
            for att in e.attribs:
                t, r = classify_entity(att, overrides, block_hint)
                if t not in ANNOTATION_LAYERS and t not in TEXT_LAYERS:
                    t = TEXT_BY_FAMILY.get(family(target), "A-TEXT")
                att.dxf.layer = t
                bylayer(att)

    # Block contents: simple symbols take the insert's layer (0 + ByBlock); mixed blocks are
    # classified object by object like model space.
    for blk in dst.blocks:
        if blk.name.upper().startswith(("*MODEL_SPACE", "*PAPER_SPACE", "*D")):
            continue
        ents = list(graphic_entities(blk))
        named = {e.dxf.layer.upper() for e in ents} - {"0"}
        if len(named) <= 1:
            used_as = insert_target.get(blk.name.upper())
            as_door = bool(used_as) and used_as.most_common(1)[0][0] == "A-DOOR"
            for e in ents:
                if as_door and e.dxftype() == "ARC":
                    set_layer(e, "A-DOOR-SWING")
                    bylayer(e)
                else:
                    set_layer(e, "0")
                    byblock(e)
        else:
            for e in ents:
                if e.dxf.layer.upper() == "0":
                    continue
                target, reason = classify_entity(e, overrides, block_hint)
                place(e, target, reason)

    ndim = regenerate_dimensions(dst)
    cl.ensure_linetypes(dst, cl.used_linetypes(cl.load_layers()))  # in case the import dropped any

    # Drop imported non-standard layers that are now empty.
    used = Counter(e.dxf.layer.upper() for e in dst.entitydb.values()
                   if e.is_alive and e.dxf.is_supported("layer") and e.dxf.hasattr("layer"))
    for lay in list(dst.layers):
        n = lay.dxf.name
        if n.upper() in STD or n.upper() in ("0", "DEFPOINTS") or n.upper().startswith(REVIEW_PREFIX):
            continue
        if not used.get(n.upper()):
            dst.layers.remove(n)

    print(f"Recreate of {args.file}  (units: {insunits})")
    print(f"\nPlaced on standard layers ({sum(placed.values())} objects):")
    for layer, n in sorted(placed.items()):
        print(f"  {layer:<16} {n:>6}")
    print("\nHow source layers were read:")
    for k, r in sorted(reasons.items()):
        print(f"  {k:<45} ({r})")
    nrev = sum(sum(c.values()) for c in review.values())
    print(f"\nNeeds review ({nrev} objects, on {REVIEW_PREFIX}<source layer>):")
    for src_layer, c in sorted(review.items()):
        print(f"  {src_layer:<30} " + ", ".join(f"{n} {t}" for t, n in c.most_common()))

    if args.dry_run:
        out_map = args.write_map or str(Path(args.file).with_suffix("")) + "-recreate-map.csv"
        with open(out_map, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(["source_layer", "target_layer", "entities", "note"])
            seen = set()
            for k in sorted(reasons):
                s, t = k.split(" -> ")
                if s.upper() in seen or s.upper() in STD or not reasons[k].startswith("layer '"):
                    continue
                seen.add(s.upper())
                w.writerow([s, t, "", "suggested from the layer name; text, dims, hatches and named blocks are placed by type"])
            for s, c in sorted(review.items()):
                w.writerow([s, "", sum(c.values()), "no match - fill in a standard layer or leave blank to keep for review"])
        print(f"\nDry run: nothing saved. Editable mapping written to {out_map} (use with --map).")
        return 0

    p = Path(args.file)
    out = args.output or str(p.with_name(p.stem + "-recreated.dxf"))
    if args.sheet != "none":
        add_sheet(dst, args.sheet, title=args.title or p.stem, scale=args.scale)
    dst.saveas(out)
    print(f"\nSaved: {out}")
    if args.preview:
        render_png(out, args.preview)
    return 0


# ======================================================================= sheet layout + preview
def add_sheet(doc, size: str, title: str, scale: int | None = None, prefer: int | None = None) -> None:
    from ezdxf import bbox
    msp = doc.modelspace()
    ext = bbox.extents(msp, fast=True)
    if not ext.has_data:
        return
    unit = UNIT_MM.get(doc.header.get("$INSUNITS", 4), 1.0)
    w, h = SHEETS[size]
    margin, tb_h = 10.0, 22.0
    vw, vh = w - 2 * margin - 4, h - 2 * margin - tb_h - 4
    need = max(ext.size.x * unit / vw, ext.size.y * unit / vh) * 1.05
    if not scale:
        # use the scale text and dims were sized for, when the plan fits the sheet at it
        scale = prefer if prefer and prefer >= need else next((s for s in SCALES if s >= need), math.ceil(need))
    name = f"{size} Plan"
    if "Layout1" in doc.layouts:
        doc.layouts.rename("Layout1", name)
    layout = doc.layouts.get(name) if name in doc.layouts else doc.layouts.new(name)
    layout.page_setup(size=(w, h), margins=(0, 0, 0, 0), units="mm")
    tb = {"layer": "A-TITLEBLOCK"}
    layout.add_lwpolyline([(margin, margin), (w - margin, margin), (w - margin, h - margin), (margin, h - margin)],
                          close=True, dxfattribs=tb)
    layout.add_line((margin, margin + tb_h), (w - margin, margin + tb_h), dxfattribs=tb)
    col = w - margin - 110
    layout.add_line((col, margin), (col, margin + tb_h), dxfattribs=tb)
    layout.add_text(title.upper(), height=5, dxfattribs=tb).set_placement((margin + 5, margin + 12))
    layout.add_text("Layers per CAD Layer Colour Reference", height=2.5, dxfattribs=tb).set_placement((margin + 5, margin + 5))
    layout.add_text(f"SCALE 1:{scale} @ {size}", height=3.5, dxfattribs=tb).set_placement((col + 5, margin + 12))
    layout.add_text(f"DATE {date.today():%d-%m-%Y}", height=2.5, dxfattribs=tb).set_placement((col + 5, margin + 5))
    cx, cy = w / 2, margin + tb_h + 2 + vh / 2
    layout.add_viewport(center=(cx, cy), size=(vw, vh), view_center_point=ext.center,
                        view_height=vh * scale / unit, dxfattribs={"layer": "Defpoints"})


def render_png(dxf_path: str, png_path: str, dpi: int = 200) -> None:
    try:
        import matplotlib
        matplotlib.use("Agg")
        from ezdxf.addons.drawing import matplotlib as dm
    except ImportError:
        print("Preview skipped: pip install matplotlib")
        return
    ezdxf = ezdxf_mod()
    doc = ezdxf.readfile(dxf_path)
    dm.qsave(doc.modelspace(), png_path, bg="#1b1f24", dpi=dpi, size_inches=(16, 11))
    print(f"Preview: {png_path}")


def cmd_preview(args) -> int:
    render_png(args.file, args.output or str(Path(args.file).with_suffix(".png")), args.dpi)
    return 0


# ======================================================================= raster trace
def read_image_gray(path: str):
    import cv2
    import numpy as np
    data = np.fromfile(path, dtype=np.uint8)  # works with non-ASCII Windows paths
    img = cv2.imdecode(data, cv2.IMREAD_GRAYSCALE)
    if img is None:
        sys.exit(f"Could not read image: {path}")
    return img


def merge_segments(segs, ang_tol=2.0, dist_tol=3.0, gap=6.0):
    """Merge collinear, overlapping or nearly touching segments; snap near-orthogonal ones."""
    def norm(s):
        x1, y1, x2, y2 = s
        a = math.degrees(math.atan2(y2 - y1, x2 - x1)) % 180
        if a < ang_tol or a > 180 - ang_tol:
            y = (y1 + y2) / 2
            return (min(x1, x2), y, max(x1, x2), y), 0.0
        if abs(a - 90) < ang_tol:
            x = (x1 + x2) / 2
            return (x, min(y1, y2), x, max(y1, y2)), 90.0
        return (x1, y1, x2, y2), a

    items = [norm(s) for s in segs]
    groups: list[list] = []
    for (seg, a) in items:
        th = math.radians(a)
        d = (math.cos(th), math.sin(th))
        n = (-d[1], d[0])
        off = seg[0] * n[0] + seg[1] * n[1]
        t1, t2 = sorted((seg[0] * d[0] + seg[1] * d[1], seg[2] * d[0] + seg[3] * d[1]))
        for g in groups:
            if min(abs(g[0] - a), 180 - abs(g[0] - a)) <= ang_tol and abs(g[1] - off) <= dist_tol:
                g[2].append((t1, t2))
                break
        else:
            groups.append([a, off, [(t1, t2)]])
    out = []
    for a, off, spans in groups:
        th = math.radians(a)
        d = (math.cos(th), math.sin(th))
        n = (-d[1], d[0])
        spans.sort()
        cur = list(spans[0])
        merged = []
        for t1, t2 in spans[1:]:
            if t1 <= cur[1] + gap:
                cur[1] = max(cur[1], t2)
            else:
                merged.append(cur)
                cur = [t1, t2]
        merged.append(cur)
        for t1, t2 in merged:
            p1 = (d[0] * t1 + n[0] * off, d[1] * t1 + n[1] * off)
            p2 = (d[0] * t2 + n[0] * off, d[1] * t2 + n[1] * off)
            out.append((p1, p2))
    return out


def orthogonalize(pts: list, tol_deg: float = 4.0, max_chamfer: float = 16.0) -> list:
    """Make nearly horizontal/vertical polygon edges exactly horizontal/vertical."""
    pts = [list(map(float, p)) for p in pts]
    t = math.tan(math.radians(tol_deg))
    n = len(pts)
    for _ in range(2):
        for i in range(n):
            a, b = pts[i], pts[(i + 1) % n]
            dx, dy = b[0] - a[0], b[1] - a[1]
            if abs(dy) <= t * abs(dx):
                a[1] = b[1] = (a[1] + b[1]) / 2
            elif abs(dx) <= t * abs(dy):
                a[0] = b[0] = (a[0] + b[0]) / 2
    # Square off short chamfers left by image processing: a short diagonal edge between a
    # horizontal and a vertical edge becomes a single right-angle corner.
    def kind(a, b):
        return "h" if abs(a[1] - b[1]) < 0.01 else "v" if abs(a[0] - b[0]) < 0.01 else "d"
    changed = True
    while changed and len(pts) > 4:
        changed = False
        n = len(pts)
        for i in range(n):
            a, b = pts[i], pts[(i + 1) % n]
            if kind(a, b) != "d" or math.dist(a, b) > max_chamfer:
                continue
            prev_k = kind(pts[i - 1], a)
            next_k = kind(b, pts[(i + 2) % n])
            if {prev_k, next_k} == {"h", "v"}:      # chamfered corner -> right angle
                pts[i] = [b[0], a[1]] if prev_k == "h" else [a[0], b[1]]
                del pts[(i + 1) % n]
            elif prev_k == next_k == "h":          # slanted jog -> step
                pts.insert(i + 1, [a[0], b[1]])
            elif prev_k == next_k == "v":
                pts.insert(i + 1, [b[0], a[1]])
            else:
                continue
            changed = True
            break
    return [[round(x, 1), round(y, 1)] for x, y in pts]


def cmd_trace(args) -> int:
    import cv2
    import numpy as np

    img = read_image_gray(args.image)
    h, w = img.shape
    _, ink = cv2.threshold(img, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)

    # Typical stroke width from the distance transform ridge; walls are much thicker.
    dt = cv2.distanceTransform(ink, cv2.DIST_L2, 3)
    ridge = (dt == cv2.dilate(dt, np.ones((3, 3), np.uint8))) & (dt > 0)
    widths = 2 * dt[ridge]
    # Thin lines and text far outnumber walls in ridge pixels, so a low percentile is the
    # drawing's ordinary line width; solid walls are several times thicker.
    stroke = max(1.0, float(np.percentile(widths, 25))) if widths.size else 2.0
    wall_px = args.wall_px or max(5, int(round(stroke * 3)))
    k = cv2.getStructuringElement(cv2.MORPH_RECT, (wall_px, wall_px))
    thick = cv2.morphologyEx(ink, cv2.MORPH_OPEN, k)

    regions = []
    contours, _ = cv2.findContours(thick, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    min_area = (wall_px * 3) ** 2
    for c in sorted(contours, key=cv2.contourArea, reverse=True):
        area = cv2.contourArea(c)
        if area < min_area:
            continue
        poly = orthogonalize(cv2.approxPolyDP(c, 1.5, True).reshape(-1, 2).tolist())
        x, y, bw, bh = cv2.boundingRect(c)
        regions.append({"id": f"R{len(regions) + 1}", "points": poly, "area_px": int(area), "bbox": [x, y, bw, bh]})

    # Hatched walls: areas full of short diagonal strokes (ANSI31-style poche). Windows,
    # dimension lines and text have no diagonal hatch, so they stay out.
    hatched = []
    if not args.no_hatch_walls:
        L = max(7, int(round(stroke * 4.5)))
        k45 = np.eye(L, dtype=np.uint8)[::-1].copy()
        k135 = np.eye(L, dtype=np.uint8)
        diag = cv2.morphologyEx(ink, cv2.MORPH_OPEN, k45) | cv2.morphologyEx(ink, cv2.MORPH_OPEN, k135)
        ck = max(5, int(round(stroke * 3.5)))
        band = cv2.morphologyEx(diag, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_RECT, (ck, ck)))
        band = cv2.dilate(band, np.ones((3, 3), np.uint8), iterations=2) &             cv2.morphologyEx(ink, cv2.MORPH_CLOSE, np.ones((5, 5), np.uint8))
        band = cv2.morphologyEx(band, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (ck, ck)))
        band = cv2.subtract(band, cv2.dilate(thick, np.ones((3, 3), np.uint8), iterations=1))
        n, lab, st, _ = cv2.connectedComponentsWithStats(band)
        min_a = 160 * stroke * stroke
        keep = np.zeros_like(band)
        for i in range(1, n):
            x, y, bw, bh, a = st[i]
            if a >= min_a * 2 or (a >= min_a and max(bw, bh) >= 3 * min(bw, bh)):
                keep[lab == i] = 255
        cnts, hier = cv2.findContours(keep, cv2.RETR_CCOMP, cv2.CHAIN_APPROX_SIMPLE)
        if hier is not None:
            hier = hier[0]
            for i, c in enumerate(cnts):
                if hier[i][3] != -1:
                    continue  # holes are collected with their parent
                outer = orthogonalize(cv2.approxPolyDP(c, 1.5, True).reshape(-1, 2).tolist())
                holes, j = [], hier[i][2]
                while j != -1:
                    if cv2.contourArea(cnts[j]) >= min_a:
                        holes.append(orthogonalize(cv2.approxPolyDP(cnts[j], 1.5, True).reshape(-1, 2).tolist()))
                    j = hier[j][0]
                x, y, bw, bh = cv2.boundingRect(c)
                hatched.append({"id": f"H{len(hatched) + 1}", "points": outer, "holes": holes,
                                "area_px": int(cv2.contourArea(c)), "bbox": [x, y, bw, bh]})
        thick = thick | keep

    thin = cv2.subtract(ink, cv2.dilate(thick, np.ones((3, 3), np.uint8), iterations=2))
    min_len = args.min_len or max(15, int(0.015 * max(w, h)))
    raw = cv2.HoughLinesP(thin, 1, math.pi / 360, threshold=max(15, min_len // 2),
                          minLineLength=min_len, maxLineGap=max(2, int(stroke * 2)))
    raw = [] if raw is None else [tuple(map(float, l)) for l in raw.reshape(-1, 4)]  # OpenCV 4 and 5 shapes
    merged = merge_segments(raw, dist_tol=max(2.0, stroke * 1.5), gap=max(4.0, stroke * 3))
    merged = [m for m in merged if math.dist(*m) >= min_len]
    merged.sort(key=lambda m: -math.dist(*m))
    segments = []
    for i, (p1, p2) in enumerate(merged, 1):
        ang = math.degrees(math.atan2(p2[1] - p1[1], p2[0] - p1[0])) % 180
        segments.append({"id": i, "p1": [round(p1[0], 1), round(p1[1], 1)], "p2": [round(p2[0], 1), round(p2[1], 1)],
                         "length_px": round(math.dist(p1, p2), 1), "angle": round(ang, 1)})

    out = args.output or str(Path(args.image).with_suffix("")) + "-trace.json"
    data = {"image": {"file": str(Path(args.image).resolve()), "width": w, "height": h},
            "stroke_px": round(stroke, 2), "wall_px_threshold": wall_px,
            "coords": "image pixels, origin top-left, y down",
            "regions": regions, "hatched_walls": hatched, "segments": segments}
    Path(out).write_text(json.dumps(data, indent=1), encoding="utf-8")

    # Overlay: faded source, wall regions in red, numbered segments in blue/green.
    ov = cv2.cvtColor((255 - (255 - img) * 0.35).astype(np.uint8), cv2.COLOR_GRAY2BGR)
    fill = ov.copy()
    for r in regions:
        cv2.fillPoly(fill, [np.array(r["points"], np.int32)], (60, 60, 230))
    for r in hatched:
        cv2.fillPoly(fill, [np.array(r["points"], np.int32)] + [np.array(h, np.int32) for h in r["holes"]], (230, 140, 40))
    ov = cv2.addWeighted(fill, 0.45, ov, 0.55, 0)
    fs = max(0.35, min(w, h) / 2200)
    for r in regions + hatched:
        x, y, bw, bh = r["bbox"]
        cv2.putText(ov, r["id"], (x, max(12, y - 3)), cv2.FONT_HERSHEY_SIMPLEX, fs * 1.1, (0, 0, 200), 2, cv2.LINE_AA)
    for s in segments:
        p1 = tuple(int(round(v)) for v in s["p1"])
        p2 = tuple(int(round(v)) for v in s["p2"])
        color = (200, 90, 0) if s["angle"] in (0.0, 90.0) else (0, 150, 0)
        cv2.line(ov, p1, p2, color, max(1, int(stroke)), cv2.LINE_AA)
        mid = ((p1[0] + p2[0]) // 2, (p1[1] + p2[1]) // 2)
        cv2.putText(ov, str(s["id"]), mid, cv2.FONT_HERSHEY_SIMPLEX, fs, (180, 0, 180), 1, cv2.LINE_AA)
    ov_path = args.overlay or str(Path(args.image).with_suffix("")) + "-overlay.png"
    ok, buf = cv2.imencode(".png", ov)
    buf.tofile(ov_path)

    print(f"Image {w}x{h}px, stroke ~{stroke:.1f}px, wall threshold {wall_px}px")
    print(f"{len(regions)} solid regions (R), {len(hatched)} hatched wall regions (H), {len(segments)} line segments")
    print(f"Trace:   {out}\nOverlay: {ov_path}")
    return 0


# ======================================================================= build from JSON
class Frame:
    """Maps plan coordinates (image px or mm) to drawing millimetres."""

    def __init__(self, spec: dict, trace: dict | None, spec_dir: Path):
        self.coords = spec.get("coords", "mm")
        self.s = 1.0
        self.h = 0.0
        if self.coords == "px":
            sc = spec.get("scale") or sys.exit("coords 'px' needs a 'scale' (mm_per_px, or p1/p2/mm)")
            if "mm_per_px" in sc:
                self.s = float(sc["mm_per_px"])
            else:
                self.s = float(sc["mm"]) / math.dist(sc["p1"], sc["p2"])
            img = spec.get("image") or (trace or {}).get("image") or {}
            self.h = float(img.get("height") or sys.exit("coords 'px' needs image.height (or a trace)"))
        elif self.coords != "mm":
            sys.exit("coords must be 'px' or 'mm'")

    def p(self, pt):
        x, y = float(pt[0]), float(pt[1])
        return (x * self.s, (self.h - y) * self.s) if self.coords == "px" else (x, y)

    def d(self, length):
        return float(length) * self.s


TYPE_DEFAULT_LAYER = {"wall": "A-WALL-CUT", "door": "A-DOOR", "window": "A-WINDOW", "dim": "A-DIMENSIONS",
                      "text": "A-TEXT", "hatch": "A-HATCH", "column": "A-COLUMN", "region": "A-WALL-CUT"}
SYMBOL_LAYER = {"downlight": "E-DOWNLIGHT", "light": "E-LIGHT", "ceiling-light": "E-CEILING-LIGHT",
                "pendant": "E-PENDANT", "fan": "E-FAN", "switch": "E-SWITCH", "socket": "E-SOCKET",
                "ac-point": "E-AC-POINT", "rcp-light": "RCP-LIGHT", "rcp-ac": "RCP-IAC"}


def resolve_layer(el: dict, kind: str) -> str:
    if el.get("layer"):
        return std_layer(el["layer"])
    if el.get("category"):
        t, _ = cl.suggest_layer(el["category"])
        if t:
            return t
        sys.exit(f"category '{el['category']}' does not match a standard layer; give 'layer' instead: {el}")
    if kind == "symbol" and el.get("kind") in SYMBOL_LAYER:
        return SYMBOL_LAYER[el["kind"]]
    if kind in TYPE_DEFAULT_LAYER:
        return TYPE_DEFAULT_LAYER[kind]
    sys.exit(f"element needs 'layer' or 'category': {el}")


def setup_dimstyle(doc, scale: float):
    if "STD" not in doc.dimstyles:
        ds = doc.dimstyles.new("STD")
        for k, v in dict(dimtxt=2.5, dimasz=2.0, dimexo=1.5, dimexe=1.5, dimgap=1.0, dimtad=1, dimtih=0,
                         dimtoh=0, dimdec=0, dimclrd=0, dimclre=0, dimclrt=0, dimlunit=2).items():
            ds.dxf.set(k, v)
        ds.set_arrows(blk="ARCHTICK")
    doc.dimstyles.get("STD").dxf.dimscale = scale


def wall_outlines(segments: list[tuple], thickness: float):
    """Rectangles around each centre-line segment, merged with shapely when available.
    Returns a list of shapes, each a list of rings: [outer, hole, hole, ...]."""
    rects = []
    for a, b in segments:
        L = math.dist(a, b)
        if L == 0:
            continue
        ux, uy = (b[0] - a[0]) / L, (b[1] - a[1]) / L
        nx, ny = -uy * thickness / 2, ux * thickness / 2
        # extend by half thickness so corners meet
        ex, ey = ux * thickness / 2, uy * thickness / 2
        a2, b2 = (a[0] - ex, a[1] - ey), (b[0] + ex, b[1] + ey)
        rects.append([(a2[0] + nx, a2[1] + ny), (b2[0] + nx, b2[1] + ny), (b2[0] - nx, b2[1] - ny), (a2[0] - nx, a2[1] - ny)])
    try:
        from shapely.geometry import Polygon
        from shapely.ops import unary_union
        u = unary_union([Polygon(r) for r in rects])
        polys = [u] if u.geom_type == "Polygon" else list(u.geoms)
        return [[list(poly.exterior.coords)[:-1], *[list(i.coords)[:-1] for i in poly.interiors]] for poly in polys]
    except ImportError:
        return [[r] for r in rects]


def draw_symbol(msp, kind: str, c, size: float, attrs: dict):
    r = size / 2
    if kind in ("downlight", "rcp-light"):
        msp.add_circle(c, r, dxfattribs=attrs)
        msp.add_line((c[0] - r, c[1]), (c[0] + r, c[1]), dxfattribs=attrs)
        msp.add_line((c[0], c[1] - r), (c[0], c[1] + r), dxfattribs=attrs)
    elif kind in ("light", "ceiling-light"):
        msp.add_circle(c, r, dxfattribs=attrs)
        d = r * 0.707
        msp.add_line((c[0] - d, c[1] - d), (c[0] + d, c[1] + d), dxfattribs=attrs)
        msp.add_line((c[0] - d, c[1] + d), (c[0] + d, c[1] - d), dxfattribs=attrs)
    elif kind == "pendant":
        msp.add_circle(c, r, dxfattribs=attrs)
        msp.add_circle(c, r * 0.5, dxfattribs=attrs)
    elif kind == "fan":
        msp.add_circle(c, r * 0.25, dxfattribs=attrs)
        for k in range(3):
            a = math.radians(90 + k * 120)
            msp.add_line((c[0] + math.cos(a) * r * 0.25, c[1] + math.sin(a) * r * 0.25),
                         (c[0] + math.cos(a) * r, c[1] + math.sin(a) * r), dxfattribs=attrs)
    elif kind == "switch":
        msp.add_lwpolyline([(c[0] - r, c[1] - r), (c[0] + r, c[1] - r), (c[0] + r, c[1] + r), (c[0] - r, c[1] + r)],
                           close=True, dxfattribs=attrs)
        msp.add_text("S", height=size * 0.6, dxfattribs=attrs).set_placement(c, align=_mid())
    elif kind == "socket":
        msp.add_arc(c, r, 0, 180, dxfattribs=attrs)
        msp.add_line((c[0] - r, c[1]), (c[0] + r, c[1]), dxfattribs=attrs)
    elif kind in ("ac-point", "rcp-ac"):
        msp.add_lwpolyline([(c[0] - r * 1.5, c[1] - r * 0.6), (c[0] + r * 1.5, c[1] - r * 0.6),
                            (c[0] + r * 1.5, c[1] + r * 0.6), (c[0] - r * 1.5, c[1] + r * 0.6)], close=True, dxfattribs=attrs)
        msp.add_text("AC", height=size * 0.5, dxfattribs=attrs).set_placement(c, align=_mid())
    else:
        sys.exit(f"unknown symbol kind '{kind}' (use one of {', '.join(SYMBOL_LAYER)})")


def _mid():
    from ezdxf.enums import TextEntityAlignment
    return TextEntityAlignment.MIDDLE_CENTER


def arc_angles(c, p_start, p_end, short=True):
    a1 = math.degrees(math.atan2(p_start[1] - c[1], p_start[0] - c[0])) % 360
    a2 = math.degrees(math.atan2(p_end[1] - c[1], p_end[0] - c[0])) % 360
    if short and (a2 - a1) % 360 > 180:
        a1, a2 = a2, a1
    return a1, a2


def cmd_build(args) -> int:
    spec_path = Path(args.spec)
    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    trace = None
    if spec.get("trace"):
        tp = Path(spec["trace"])
        tp = tp if tp.is_absolute() else spec_path.parent / tp
        trace = json.loads(tp.read_text(encoding="utf-8"))
    fr = Frame(spec, trace, spec_path.parent)
    scale = float(spec.get("annotation_scale", 100))
    doc = new_standard_doc(4)
    # Layers the standard lacks (e.g. A-STAIR): declared in the plan, reported as extensions.
    extra = []
    for xl in spec.get("extra_layers", []):
        name = xl["layer"].strip().upper()
        if name in STD:
            continue
        r = {"group": "extension", "layer": name, "color_name": xl.get("colour", ""), "aci": int(xl["aci"]),
             "linetype": xl.get("linetype", "Continuous"), "lineweight_mm": float(xl["lineweight_mm"]),
             "description": xl.get("description", "extension of the standard")}
        STD[name] = r
        cl.ensure_linetypes(doc, [r["linetype"]])
        cl.apply_standard(doc.layers.add(name), r)
        extra.append(name)
    setup_dimstyle(doc, scale)
    msp = doc.modelspace()
    text_h = float(spec.get("text_height_mm", 2.5 * scale))
    segs = {s["id"]: s for s in (trace or {}).get("segments", [])}
    regs = {r["id"]: r for r in (trace or {}).get("regions", []) + (trace or {}).get("hatched_walls", [])}
    counts: Counter = Counter()

    def A(layer):
        counts[layer] += 1
        return {"layer": layer}

    for i, el in enumerate(spec.get("elements", []), 1):
        kind = el.get("type") or ("segments" if "segments" in el else "region" if ("region" in el or "regions" in el) else None)
        if not kind:
            sys.exit(f"element {i} has no type: {el}")
        try:
            if kind == "segments":
                lay = resolve_layer(el, kind)
                for sid in el["segments"]:
                    s = segs.get(sid) or sys.exit(f"element {i}: segment {sid} not in trace")
                    msp.add_line(fr.p(s["p1"]), fr.p(s["p2"]), dxfattribs=A(lay))
            elif kind == "region":
                lay = resolve_layer(el, kind)
                for rid in el.get("regions", [el.get("region")]):
                    r = regs.get(rid) or sys.exit(f"element {i}: region {rid} not in trace")
                    rings = [[fr.p(p) for p in r["points"]]] + [[fr.p(p) for p in h] for h in r.get("holes", [])]
                    for ring in rings:
                        msp.add_lwpolyline(ring, close=True, dxfattribs=A(lay))
                    if el.get("hatch"):
                        hh = msp.add_hatch(dxfattribs=A(std_layer(el.get("hatch_layer", "A-HATCH"))))
                        for k, ring in enumerate(rings):
                            hh.paths.add_polyline_path(ring, is_closed=True, flags=1 if k == 0 else 16)
                        if el["hatch"] == "solid":
                            hh.set_solid_fill(color=256)
                        else:
                            hh.set_pattern_fill(el.get("pattern", "ANSI31"), scale=float(el.get("pattern_scale", scale / 10)))
            elif kind == "line":
                msp.add_line(fr.p(el["points"][0]), fr.p(el["points"][1]), dxfattribs=A(resolve_layer(el, kind)))
            elif kind == "polyline":
                msp.add_lwpolyline([fr.p(p) for p in el["points"]], close=bool(el.get("closed")),
                                   dxfattribs=A(resolve_layer(el, kind)))
            elif kind == "rect":
                (x1, y1), (x2, y2) = fr.p(el["p1"]), fr.p(el["p2"])
                msp.add_lwpolyline([(x1, y1), (x2, y1), (x2, y2), (x1, y2)], close=True, dxfattribs=A(resolve_layer(el, kind)))
            elif kind == "circle":
                msp.add_circle(fr.p(el["center"]), fr.d(el["radius"]), dxfattribs=A(resolve_layer(el, kind)))
            elif kind == "arc":
                c = fr.p(el["center"])
                a1, a2 = arc_angles(c, fr.p(el["start"]), fr.p(el["end"]), el.get("short", True))
                r = math.dist(c, fr.p(el["start"]))
                msp.add_arc(c, r, a1, a2, dxfattribs=A(resolve_layer(el, kind)))
            elif kind == "text":
                t = msp.add_text(str(el["text"]), height=float(el.get("height_mm", text_h)),
                                 rotation=float(el.get("rotation", 0)), dxfattribs=A(resolve_layer(el, kind)))
                t.set_placement(fr.p(el["at"]), align=_mid())
            elif kind == "dim":
                p1, p2 = fr.p(el["p1"]), fr.p(el["p2"])
                # offset: distance from p1-p2 to the dimension line (plan units, or offset_mm);
                # positive = left of the p1->p2 direction as seen on screen
                off = float(el["offset_mm"]) if "offset_mm" in el else fr.d(el.get("offset", 0)) or 6 * scale
                dim = msp.add_aligned_dim(p1=p1, p2=p2, distance=off, dimstyle="STD", dxfattribs=A(resolve_layer(el, kind)))
                if el.get("text"):
                    dim.dimension.dxf.text = str(el["text"])
                dim.render()
                dim_geometry_on_layer(dim.dimension)
            elif kind == "wall":
                lay = resolve_layer(el, kind)
                pts = [fr.p(p) for p in el["points"]]
                pairs = list(zip(pts, pts[1:])) + ([(pts[-1], pts[0])] if el.get("closed") else [])
                for rings in wall_outlines(pairs, fr.d(el["thickness"])):
                    for ring in rings:
                        msp.add_lwpolyline(ring, close=True, dxfattribs=A(lay))
                    if el.get("hatch"):
                        # one hatch per shape with its holes, so a closed wall loop fills only the wall band
                        hh = msp.add_hatch(dxfattribs=A(std_layer(el.get("hatch_layer", "A-HATCH"))))
                        for k, ring in enumerate(rings):
                            hh.paths.add_polyline_path(ring, is_closed=True, flags=1 if k == 0 else 16)
                        hh.set_solid_fill(color=256) if el["hatch"] == "solid" else hh.set_pattern_fill("ANSI31", scale=scale / 10)
            elif kind == "column":
                (x1, y1), (x2, y2) = fr.p(el["p1"]), fr.p(el["p2"])
                lay = resolve_layer(el, kind)
                msp.add_lwpolyline([(x1, y1), (x2, y1), (x2, y2), (x1, y2)], close=True, dxfattribs=A(lay))
                if el.get("hatch", True):
                    hh = msp.add_hatch(dxfattribs=A("A-HATCH"))
                    hh.paths.add_polyline_path([(x1, y1), (x2, y1), (x2, y2), (x1, y2)], is_closed=True)
                    hh.set_pattern_fill("ANSI31", scale=scale / 20)
            elif kind == "door":
                hinge, jamb, toward = fr.p(el["hinge"]), fr.p(el["jamb"]), fr.p(el["swing_toward"])
                w = math.dist(hinge, jamb)
                vx, vy = (jamb[0] - hinge[0]) / w, (jamb[1] - hinge[1]) / w
                nx, ny = -vy, vx
                if (toward[0] - hinge[0]) * nx + (toward[1] - hinge[1]) * ny < 0:
                    nx, ny = -nx, -ny
                leaf_end = (hinge[0] + nx * w, hinge[1] + ny * w)
                door_layer = resolve_layer(el, kind)
                msp.add_line(hinge, leaf_end, dxfattribs=A(door_layer))
                a1, a2 = arc_angles(hinge, jamb, leaf_end, True)
                msp.add_arc(hinge, w, a1, a2, dxfattribs=A("A-DOOR-SWING"))
            elif kind == "window":
                p1, p2 = fr.p(el["p1"]), fr.p(el["p2"])
                depth = fr.d(el["depth"])
                L = math.dist(p1, p2)
                ux, uy = (p2[0] - p1[0]) / L, (p2[1] - p1[1]) / L
                nx, ny = -uy * depth / 2, ux * depth / 2
                lay = resolve_layer(el, kind)
                msp.add_lwpolyline([(p1[0] + nx, p1[1] + ny), (p2[0] + nx, p2[1] + ny),
                                    (p2[0] - nx, p2[1] - ny), (p1[0] - nx, p1[1] - ny)], close=True, dxfattribs=A(lay))
                for f in ((-0.08, 0.08) if el.get("double_glazed", True) else (0,)):
                    msp.add_line((p1[0] + nx * f * 2, p1[1] + ny * f * 2), (p2[0] + nx * f * 2, p2[1] + ny * f * 2),
                                 dxfattribs=A("A-GLASS"))
            elif kind == "hatch":
                hh = msp.add_hatch(dxfattribs=A(resolve_layer(el, kind)))
                hh.paths.add_polyline_path([fr.p(p) for p in el["points"]], is_closed=True)
                pat = el.get("pattern", "ANSI31")
                hh.set_solid_fill(color=256) if pat.upper() == "SOLID" else hh.set_pattern_fill(pat, scale=float(el.get("pattern_scale", scale / 10)))
            elif kind == "symbol":
                draw_symbol(msp, el["kind"], fr.p(el["at"]), float(el.get("size_mm", 3 * scale)),
                            A(resolve_layer(el, kind)))
            else:
                sys.exit(f"element {i}: unknown type '{kind}'")
        except KeyError as exc:
            sys.exit(f"element {i} ({kind}) is missing {exc}: {el}")

    for e in msp:
        bylayer(e)
    out = args.output or str(spec_path.with_suffix(".dxf"))
    if args.sheet != "none":
        add_sheet(doc, args.sheet, title=spec.get("title", spec_path.stem), scale=args.scale, prefer=int(scale))
    doc.saveas(out)
    print(f"Built {out}: {sum(counts.values())} objects")
    if extra:
        print("Extension layers (not in the reference): " + ", ".join(extra))
    for layer, n in sorted(counts.items()):
        print(f"  {layer:<16} {n:>5}")
    if args.preview:
        render_png(out, args.preview)
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)

    sp = sub.add_parser("recreate", help="vector DXF/DWG -> new DXF on standard layers")
    sp.add_argument("file")
    sp.add_argument("-o", "--output", help="default: <name>-recreated.dxf next to the source")
    sp.add_argument("--map", help="CSV source_layer,target_layer to override the automatic reading")
    sp.add_argument("--dry-run", action="store_true", help="report the classification and write a mapping CSV")
    sp.add_argument("--write-map", help="where --dry-run writes the mapping CSV")
    sp.add_argument("--sheet", default="A3", choices=[*SHEETS, "none"], help="paper-space layout (default A3)")
    sp.add_argument("--scale", type=int, help="sheet scale, e.g. 100 for 1:100 (default: fit)")
    sp.add_argument("--title", help="title block text")
    sp.add_argument("--preview", help="also render the result to this PNG")
    sp.set_defaults(fn=cmd_recreate)

    sp = sub.add_parser("trace", help="find lines and wall areas in a PNG/JPEG plan")
    sp.add_argument("image")
    sp.add_argument("-o", "--output", help="trace JSON (default: <image>-trace.json)")
    sp.add_argument("--overlay", help="overlay PNG (default: <image>-overlay.png)")
    sp.add_argument("--min-len", type=int, help="shortest line to keep, px")
    sp.add_argument("--wall-px", type=int, help="minimum wall thickness in px (default: auto)")
    sp.add_argument("--no-hatch-walls", action="store_true", help="don't look for hatched (poche) walls")
    sp.set_defaults(fn=cmd_trace)

    sp = sub.add_parser("build", help="plan JSON -> new DXF on standard layers")
    sp.add_argument("spec")
    sp.add_argument("-o", "--output")
    sp.add_argument("--sheet", default="A3", choices=[*SHEETS, "none"])
    sp.add_argument("--scale", type=int)
    sp.add_argument("--preview", help="also render the result to this PNG")
    sp.set_defaults(fn=cmd_build)

    sp = sub.add_parser("preview", help="render a DXF to PNG")
    sp.add_argument("file")
    sp.add_argument("-o", "--output")
    sp.add_argument("--dpi", type=int, default=200)
    sp.set_defaults(fn=cmd_preview)

    args = p.parse_args(argv)
    return args.fn(args) or 0


if __name__ == "__main__":
    sys.exit(main())
