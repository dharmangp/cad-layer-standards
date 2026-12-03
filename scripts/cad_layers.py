#!/usr/bin/env python3
"""CAD layer standard toolkit.

Subcommands:
  list   print the standard (optionally filtered by --group)
  lisp   write an AutoLISP file defining the CREATELAYERS command
  scr    write an AutoCAD script (.scr) that creates the layers
  dxf    write a DXF template containing the layers (needs ezdxf)
  audit  compare a drawing's layers against the standard (needs ezdxf)
  map    suggest a standard layer for each non-standard layer (writes a CSV)
  fix    change a drawing to match the standard (layers, objects, overrides)

DWG files are read and written through ODA File Converter when installed.

Only the standard library is needed for list/lisp/scr.
"""
from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

CSV_PATH = Path(__file__).resolve().parent.parent / "references" / "layers.csv"
GROUPS = ["floor-plan", "furniture", "electrical", "plumbing", "section", "elevation", "rcp", "general"]
# Lineweights AutoCAD accepts, in 1/100 mm. The standard's 0.10 mm (hatch) is not
# one of them, so CAD output snaps to the nearest valid value (0.10 -> 0.09).
VALID_LW = [0, 5, 9, 13, 15, 18, 20, 25, 30, 35, 40, 50, 53, 60, 70, 80, 90, 100,
            106, 120, 140, 158, 200, 211]


def cad_lw(mm: float) -> int:
    """Nearest valid AutoCAD lineweight in 1/100 mm."""
    return min(VALID_LW, key=lambda v: abs(v - mm * 100))


def load_layers(groups: list[str] | None = None) -> list[dict]:
    with CSV_PATH.open(newline="", encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    for r in rows:
        r["aci"] = int(r["aci"])
        r["lineweight_mm"] = float(r["lineweight_mm"])
    if groups:
        rows = [r for r in rows if r["group"] in groups]
    return rows


def used_linetypes(layers: list[dict]) -> list[str]:
    return sorted({r["linetype"].upper() for r in layers} - {"CONTINUOUS"})


# Linetype definitions from AutoCAD's acad.lin (inches). acadiso.lin is the same
# pattern x 25.4 for metric drawings. ezdxf's built-in set has no HIDDEN, so the
# standard's linetypes are defined here instead of relying on it.
LINETYPES = {
    "HIDDEN":  ("Hidden __ __ __ __ __ __ __ __ __", [0.25, -0.125]),
    "CENTER":  ("Center ____ _ ____ _ ____ _ ____", [1.25, -0.25, 0.25, -0.25]),
    "DASHED":  ("Dashed __ __ __ __ __ __ __ __", [0.5, -0.25]),
    "DASHDOT": ("Dash dot __ . __ . __ . __ . __", [0.5, -0.25, 0.0, -0.25]),
    "PHANTOM": ("Phantom ______  __  __  ______", [1.25, -0.25, 0.25, -0.25, 0.25, -0.25]),
}


def ensure_linetypes(doc, names, replace: bool = False) -> list[str]:
    """Define any of `names` missing from the drawing; returns the ones added.

    Uses acadiso.lin sizes when $MEASUREMENT is metric (1), acad.lin otherwise,
    which is what AutoCAD itself picks. replace=True redefines existing ones
    (only safe in a new drawing, where nothing uses them yet).
    """
    scale = 25.4 if doc.header.get("$MEASUREMENT", 1) == 1 else 1.0
    added = []
    for name in sorted({n.upper() for n in names} - {"CONTINUOUS", "BYLAYER", "BYBLOCK"}):
        if name in doc.linetypes:
            if not replace:
                continue
            doc.linetypes.remove(name)
        if name not in LINETYPES:
            sys.exit(f"No definition for linetype {name}; add it to LINETYPES in cad_layers.py")
        desc, elems = LINETYPES[name]
        elems = [e * scale for e in elems]
        doc.linetypes.add(name, pattern=[sum(abs(e) for e in elems)] + elems, description=desc)
        added.append(name)
    return added


def write_out(text: str, out: str | None) -> None:
    if out:
        Path(out).write_text(text, encoding="utf-8", newline="\r\n" if out.lower().endswith((".scr", ".lsp")) else None)
        print(f"Wrote {out}")
    else:
        sys.stdout.write(text)


# ---------------------------------------------------------------- list
def cmd_list(args) -> None:
    layers = load_layers(args.group)
    w = max(len(r["layer"]) for r in layers)
    current = None
    for r in layers:
        if r["group"] != current:
            current = r["group"]
            print(f"\n[{current}]")
        print(f"  {r['layer']:<{w}}  {r['color_name']:<10} ACI {r['aci']:<3} "
              f"{r['linetype']:<10} {r['lineweight_mm']:.2f} mm  {r['description']}")


# ---------------------------------------------------------------- lisp
def lisp_linetype_loader(lts: list[str]) -> str:
    if not lts:
        return ""
    names = " ".join(f'"{lt}"' for lt in lts)
    return (
        "  (setq linfile (if (= (getvar \"MEASUREMENT\") 1) \"acadiso.lin\" \"acad.lin\"))\n"
        f"  (foreach lt '({names})\n"
        "    (if (not (tblsearch \"LTYPE\" lt))\n"
        "      (command \"_.-LINETYPE\" \"_L\" lt linfile \"\")))\n"
    )


def cmd_lisp(args) -> None:
    layers = load_layers(args.group)
    calls = "\n".join(
        f'  (cls:mk "{r["layer"]}" {r["aci"]} "{r["linetype"]}" "{cad_lw(r["lineweight_mm"]) / 100:.2f}")' for r in layers
    )
    text = f""";; CAD Layer Standard - generated by cad-layer-standards/scripts/cad_layers.py
;; Usage: APPLOAD this file, then type CREATELAYERS
(defun cls:mk (name aci lt lw)
  (command "_.-LAYER" "_M" name "_C" (itoa aci) name "_LT" lt name "_LW" lw name "")
)
(defun c:CREATELAYERS ( / oldecho oldlayer linfile)
  (setq oldecho (getvar "CMDECHO") oldlayer (getvar "CLAYER"))
  (setvar "CMDECHO" 0)
{lisp_linetype_loader(used_linetypes(layers))}{calls}
  (setvar "CLAYER" oldlayer)
  (setvar "CMDECHO" oldecho)
  (princ "\\n{len(layers)} standard layers created/updated.")
  (princ)
)
(princ "\\nType CREATELAYERS to build the layer standard.")
(princ)
"""
    write_out(text, args.output)


# ---------------------------------------------------------------- scr
def cmd_scr(args) -> None:
    layers = load_layers(args.group)
    lines = ["; CAD Layer Standard - run with the SCRIPT command", "(setvar \"CMDECHO\" 0)",
             "(setq cls_old (getvar \"CLAYER\"))"]
    for lt in used_linetypes(layers):
        lines.append(
            f'(if (not (tblsearch "LTYPE" "{lt}")) (command "_.-LINETYPE" "_L" "{lt}" '
            f'(if (= (getvar "MEASUREMENT") 1) "acadiso.lin" "acad.lin") ""))'
        )
    for r in layers:
        n = r["layer"]
        lines.append(f"_.-LAYER _M {n} _C {r['aci']} {n} _LT {r['linetype']} {n} _LW {cad_lw(r['lineweight_mm']) / 100:.2f} {n}")
        lines.append("")  # blank line ends -LAYER
    lines += ["(setvar \"CLAYER\" cls_old)", "(setvar \"CMDECHO\" 1)", ""]
    write_out("\n".join(lines), args.output)


# ---------------------------------------------------------------- dxf / audit
def need_ezdxf():
    try:
        import ezdxf  # noqa: F401
        return ezdxf
    except ImportError:
        sys.exit("This command needs ezdxf:  pip install ezdxf")


def cmd_dxf(args) -> None:
    ezdxf = need_ezdxf()
    if not args.output:
        sys.exit("dxf needs -o/--output")
    layers = load_layers(args.group)
    doc = ezdxf.new("R2018", setup=True, units=4)  # 4 = millimetres
    doc.header["$MEASUREMENT"] = 1  # metric, so linetypes use acadiso.lin sizes
    # ezdxf's own CENTER etc. are 1/10 of acadiso.lin size; use AutoCAD's
    ensure_linetypes(doc, used_linetypes(layers), replace=True)
    for r in layers:
        doc.layers.add(
            r["layer"],
            color=r["aci"],
            linetype="Continuous" if r["linetype"].upper() == "CONTINUOUS" else r["linetype"].upper(),
            lineweight=cad_lw(r["lineweight_mm"]),
        )
    doc.saveas(args.output)
    print(f"Wrote {args.output} with {len(layers)} layers")


def read_cad(path: str):
    """Open a DXF, or a DWG through ODA File Converter."""
    ezdxf = need_ezdxf()
    if not Path(path).exists():
        sys.exit(f"File not found: {path}")
    if path.lower().endswith(".dwg"):
        from ezdxf.addons import odafc
        if not odafc.is_installed():
            sys.exit("DWG files need the free ODA File Converter "
                     "(https://www.opendesign.com/guestfiles/oda_file_converter), "
                     "or save the drawing as DXF from AutoCAD first.")
        return odafc.readfile(path)
    return ezdxf.readfile(path)


def save_cad(doc, path: str) -> None:
    if path.lower().endswith(".dwg"):
        from ezdxf.addons import odafc
        odafc.export_dwg(doc, path, replace=True)
    else:
        doc.saveas(path)


# Keyword rules for suggesting where a non-standard layer belongs. Checked in
# order, so specific rules come first. A rule matches when every keyword is the
# start of some word in the layer name (words split on anything non-alphanumeric).
MAP_RULES = [
    (("DOOR", "SWING"), "A-DOOR-SWING"), (("DOOR", "ARC"), "A-DOOR-SWING"),
    (("CEIL", "LIGHT"), "E-CEILING-LIGHT"), (("DOWNLIGHT",), "E-DOWNLIGHT"), (("PENDANT",), "E-PENDANT"),
    (("RCP", "LIGHT"), "RCP-LIGHT"), (("RCP", "DIM"), "RCP-DIM"), (("RCP", "DROP"), "RCP-DROP"),
    (("RCP", "HVAC"), "RCP-IAC"), (("RCP", "AC"), "RCP-IAC"), (("RCP",), "RCP-CEILING"), (("FALSE", "CEIL"), "RCP-CEILING"),
    (("CEIL",), "RCP-CEILING"), (("BULKHEAD",), "RCP-DROP"), (("DIFFUSER",), "RCP-IAC"),
    (("ELEV", "WALL"), "EL-WALL"), (("ELEV", "DIM"), "EL-DIM"), (("ELEV", "TEXT"), "EL-TEXT"),
    (("ELEV", "HATCH"), "EL-HATCH"), (("ELEV", "DOOR"), "EL-DOOR"), (("ELEV", "WIN"), "EL-DOOR"), (("CABINET",), "EL-CABINET"), (("PANEL",), "EL-PANEL"),
    (("SEC", "WALL"), "S-WALL-CUT"), (("SLAB",), "S-SLAB"), (("SEC", "HATCH"), "S-HATCH"),
    (("SEC", "DIM"), "S-DIM"), (("SEC", "DOOR"), "S-DOOR"), (("SEC", "FURN"), "S-FURNITURE"), (("SEC", "TEXT"), "S-TEXT"), (("SECTION", "MARK"), "A-SECTION-MARK"),
    (("WALL", "CUT"), "A-WALL-CUT"), (("WALL",), "A-WALL"), (("COLUMN",), "A-COLUMN"), (("COL",), "A-COLUMN"),
    (("BEAM",), "A-BEAM"), (("DOOR",), "A-DOOR"), (("GLASS",), "A-GLASS"), (("GLAZ",), "A-GLASS"),
    (("WINDOW",), "A-WINDOW"), (("WIN",), "A-WINDOW"),
    (("BED",), "F-BED"), (("SOFA",), "F-SOFA"), (("DINING",), "F-DINING"), (("WARDROBE",), "F-WARDROBE"),
    (("KITCHEN",), "F-KITCHEN"), (("TV",), "F-TV-UNIT"), (("STORAGE",), "F-STORAGE"),
    (("LOOSE",), "F-LOOSE-FURN"), (("FURN",), "A-FURNITURE"),
    (("COLD",), "P-COLD-WATER"), (("HOT",), "P-HOT-WATER"), (("DRAIN",), "P-DRAINAGE"),
    (("SOIL",), "P-SOIL-PIPE"), (("SANITARY",), "P-FIXTURES"), (("PLUMB",), "P-FIXTURES"),
    (("FIXTURE",), "A-FIXTURES"), (("WC",), "A-FIXTURES"), (("TOILET",), "A-FIXTURES"), (("BASIN",), "A-FIXTURES"),
    (("SINK",), "A-FIXTURES"), (("SHOWER",), "A-FIXTURES"), (("BATH",), "A-FIXTURES"), (("SANI",), "A-FIXTURES"),
    (("CHAIR",), "F-LOOSE-FURN"), (("TABLE",), "F-LOOSE-FURN"), (("BENCH",), "F-LOOSE-FURN"),
    (("CUPBOARD",), "F-STORAGE"), (("SHELF",), "F-STORAGE"), (("SHELV",), "F-STORAGE"), (("COUCH",), "F-SOFA"),
    (("SWITCH",), "E-SWITCH"), (("SOCKET",), "E-SOCKET"), (("FAN",), "E-FAN"), (("AC",), "E-AC-POINT"),
    (("WIRING",), "E-WIRING"), (("WIRE",), "E-WIRING"), (("ELEC", "TEXT"), "E-TEXT"), (("LIGHT",), "E-LIGHT"),
    (("HATCH",), "A-HATCH"), (("PATTERN",), "A-HATCH"), (("DIM",), "A-DIMENSIONS"),
    (("GRID",), "A-GRID"), (("AXIS",), "A-AXIS"), (("LEVEL",), "A-LEVEL"), (("LVL",), "A-LEVEL"),
    (("NORTH",), "A-NORTH-ARROW"), (("REVISION",), "A-REVISION"), (("REV",), "A-REVISION"),
    (("TITLE",), "A-TITLEBLOCK"), (("CENTER",), "A-CENTERLINE"), (("CENTRE",), "A-CENTERLINE"),
    (("CL",), "A-CENTERLINE"), (("HIDDEN",), "A-HIDDEN"), (("EXIST",), "A-HIDDEN"),
    (("TEXT",), "A-TEXT"), (("TXT",), "A-TEXT"), (("NOTE",), "A-TEXT"), (("ANNO",), "A-TEXT"),
]


def suggest_layer(name: str) -> tuple[str, str]:
    import re
    words = [w for w in re.split(r"[^A-Z0-9]+", name.upper()) if w]
    for keys, target in MAP_RULES:
        if all(any(w.startswith(k) for w in words) for k in keys):
            return target, "name contains " + " + ".join(keys)
    return "", "no rule matched - choose manually or leave blank to keep"


def layer_usage(doc) -> dict[str, int]:
    from collections import Counter
    from ezdxf.entities import DXFGraphic
    return Counter(e.dxf.layer.upper() for e in doc.entitydb.values()
                   if isinstance(e, DXFGraphic) and e.is_alive and e.dxf.hasattr("layer"))


IGNORE_LAYERS = {"0", "DEFPOINTS"}


def cmd_map(args) -> None:
    doc = read_cad(args.file)
    std = {r["layer"].upper() for r in load_layers()}
    usage = layer_usage(doc)
    rows = []
    for lay in doc.layers:
        n = lay.dxf.name
        if n.upper() in std or n.upper() in IGNORE_LAYERS:
            continue
        target, reason = suggest_layer(n)
        rows.append({"source_layer": n, "target_layer": target, "entities": usage.get(n.upper(), 0), "reason": reason})
    out = args.output or str(Path(args.file).with_suffix("")) + "-layermap.csv"
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["source_layer", "target_layer", "entities", "reason"])
        w.writeheader()
        w.writerows(rows)
    print(f"Wrote {out}: {len(rows)} non-standard layers, "
          f"{sum(1 for r in rows if r['target_layer'])} with a suggested target.")
    for r in rows:
        print(f"  {r['source_layer']:<30} -> {r['target_layer'] or '(keep)':<16} {r['entities']:>6} entities  {r['reason']}")


def read_map(path: str, std: dict) -> list[tuple[str, str]]:
    pairs = []
    with open(path, newline="", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            src, dst = (row.get("source_layer") or "").strip(), (row.get("target_layer") or "").strip()
            if not src or not dst:
                continue
            if dst.upper() not in std:
                sys.exit(f"Map error: target '{dst}' for '{src}' is not a standard layer")
            pairs.append((src, std[dst.upper()]["layer"]))
    return pairs


def apply_standard(layer, r) -> list[str]:
    changes = []
    if abs(layer.dxf.color) != r["aci"]:
        changes.append(f"colour {abs(layer.dxf.color)}->{r['aci']}")
        layer.color = r["aci"]  # keeps on/off state
    if layer.dxf.hasattr("true_color"):
        layer.dxf.discard("true_color")
        changes.append("true colour removed")
    want_lt = "Continuous" if r["linetype"].upper() == "CONTINUOUS" else r["linetype"].upper()
    if layer.dxf.linetype.upper() != want_lt.upper():
        changes.append(f"linetype {layer.dxf.linetype}->{want_lt}")
        layer.dxf.linetype = want_lt
    want_lw = cad_lw(r["lineweight_mm"])
    if layer.dxf.lineweight != want_lw:
        have = "default" if layer.dxf.lineweight < 0 else f"{layer.dxf.lineweight / 100:.2f}"
        changes.append(f"lineweight {have}->{want_lw / 100:.2f}")
        layer.dxf.lineweight = want_lw
    return changes


def cmd_fix(args) -> int:
    import shutil
    from ezdxf.entities import DXFGraphic
    src = args.file
    doc = read_cad(src)
    std_all = {r["layer"].upper(): r for r in load_layers()}
    std = {r["layer"].upper(): r for r in load_layers(args.group)}
    log: list[str] = []

    # 1. linetypes the standard needs
    added_lt = ensure_linetypes(doc, used_linetypes(load_layers()))
    if added_lt:
        log.append("Defined linetypes: " + ", ".join(added_lt))

    def ensure_layer(r):
        lay = doc.layers.get(r["layer"]) if doc.layers.has_entry(r["layer"]) else None
        if lay is None:
            lay = doc.layers.add(r["layer"])
            apply_standard(lay, r)
            log.append(f"Created layer {r['layer']}")
        return lay

    # 2. move entities from non-standard layers to standard ones
    pairs: list[tuple[str, str]] = []
    if args.map:
        pairs = read_map(args.map, std_all)
    elif args.auto_map:
        for lay in list(doc.layers):
            n = lay.dxf.name
            if n.upper() in std_all or n.upper() in IGNORE_LAYERS:
                continue
            target, _ = suggest_layer(n)
            if target:
                pairs.append((n, target))
    if pairs:
        by_src = {}
        for e in doc.entitydb.values():
            if isinstance(e, DXFGraphic) and e.is_alive and e.dxf.hasattr("layer"):
                by_src.setdefault(e.dxf.layer.upper(), []).append(e)
        current = doc.header.get("$CLAYER", "0").upper()
        for old, new in pairs:
            if old.upper() == new.upper():
                continue
            if not doc.layers.has_entry(old):
                log.append(f"Skipped {old}: layer not in drawing")
                continue
            ensure_layer(std_all[new.upper()])
            moved = by_src.get(old.upper(), [])
            for e in moved:
                e.dxf.layer = new
            if current == old.upper():
                doc.header["$CLAYER"] = new
            if old.upper() not in IGNORE_LAYERS:
                doc.layers.remove(old)
            log.append(f"Moved {len(moved)} entities {old} -> {new}; removed layer {old}")

    # 3. correct properties of standard layers already in the drawing
    for lay in doc.layers:
        r = std.get(lay.dxf.name.upper())
        if r is None:
            continue
        if lay.dxf.name != r["layer"]:
            log.append(f"Note: {lay.dxf.name} differs from {r['layer']} only by case (left as is)")
        changes = apply_standard(lay, r)
        if changes:
            log.append(f"Fixed {lay.dxf.name}: " + "; ".join(changes))

    # 4. optionally add the rest of the standard
    if args.add_missing:
        for r in std.values():
            if not doc.layers.has_entry(r["layer"]):
                ensure_layer(r)

    # 5. optionally reset per-object overrides to ByLayer
    if args.bylayer:
        n = 0
        for e in doc.entitydb.values():
            if not (isinstance(e, DXFGraphic) and e.is_alive and e.dxf.hasattr("layer")):
                continue
            if e.dxf.layer.upper() not in std_all:
                continue
            touched = False
            if e.dxf.get("color", 256) != 256:
                e.dxf.color = 256; touched = True
            if e.dxf.hasattr("true_color"):
                e.dxf.discard("true_color"); touched = True
            if e.dxf.get("linetype", "BYLAYER").upper() != "BYLAYER":
                e.dxf.linetype = "BYLAYER"; touched = True
            if e.dxf.get("lineweight", -1) != -1:
                e.dxf.lineweight = -1; touched = True
            n += touched
        log.append(f"Reset colour/linetype/lineweight to ByLayer on {n} objects")

    print(f"Fix of {src}:")
    for line in log or ["Nothing to change - already matches the standard."]:
        print("  - " + line)

    if args.dry_run:
        print("\nDry run: nothing saved.")
        return 0
    if args.in_place:
        out = src
        backup = src + ".bak"
        shutil.copy2(src, backup)
        print(f"\nBackup: {backup}")
    else:
        p = Path(src)
        out = args.output or str(p.with_name(p.stem + "-standard" + p.suffix))
    save_cad(doc, out)
    print(f"Saved: {out}")
    return 0


def cmd_audit(args) -> int:
    doc = read_cad(args.file)
    std = {r["layer"].upper(): r for r in load_layers(args.group)}
    found = {lay.dxf.name.upper(): lay for lay in doc.layers}
    ignore = {"0", "DEFPOINTS"}

    missing = [n for n in std if n not in found]
    mismatched = []
    for name, r in std.items():
        lay = found.get(name)
        if lay is None:
            continue
        issues = []
        aci = abs(lay.dxf.color)  # negative = layer off
        if aci != r["aci"]:
            issues.append(f"colour {aci} (want {r['aci']})")
        lt = lay.dxf.linetype.upper()
        if lt != r["linetype"].upper():
            issues.append(f"linetype {lay.dxf.linetype} (want {r['linetype']})")
        elif lt != "CONTINUOUS" and lt not in doc.linetypes:
            issues.append(f"linetype {lay.dxf.linetype} is not defined in the drawing")
        lw = lay.dxf.lineweight
        want = cad_lw(r["lineweight_mm"])
        if lw != want:
            have = "default" if lw < 0 else f"{lw / 100:.2f}"
            issues.append(f"lineweight {have} (want {want / 100:.2f})")
        if issues:
            mismatched.append((lay.dxf.name, issues))
    extra = sorted(lay.dxf.name for n, lay in found.items() if n not in std and n not in ignore)

    print(f"Audit of {args.file}: {len(found)} layers, standard has {len(std)}")
    print(f"\nMissing standard layers ({len(missing)}):")
    for n in missing:
        print(f"  - {std[n]['layer']}")
    print(f"\nMismatched properties ({len(mismatched)}):")
    for n, issues in mismatched:
        print(f"  - {n}: " + "; ".join(issues))
    print(f"\nNon-standard layers ({len(extra)}):")
    for n in extra:
        print(f"  - {n}")
    ok = not mismatched and not extra
    print("\nResult: " + ("compliant" if ok and not missing else "compliant (some layers unused)" if ok else "needs attention"))
    return 0 if ok else 1


ORANGE_ACI = 30  # the reference shows orange swatches but gives no index; ACI 30 is AutoCAD orange
GROUP_FROM_CATEGORY = {"floor plan": "floor-plan", "furniture": "furniture", "electrical": "electrical",
                       "plumbing": "plumbing", "section": "section", "elevation": "elevation",
                       "rcp": "rcp", "other": "general"}


def cmd_import_xlsx(args) -> None:
    """Rebuild references/layers.csv from the Excel reference (sheet 'Layer Reference')."""
    try:
        import openpyxl
    except ImportError:
        sys.exit("import-xlsx needs openpyxl:  pip install openpyxl")
    old = {r["layer"]: r for r in load_layers()} if CSV_PATH.exists() else {}
    ws = openpyxl.load_workbook(args.file, data_only=True).worksheets[0]
    rows, header_seen = [], False
    for vals in ws.iter_rows(values_only=True):
        vals = [v for v in vals if v is not None]
        if not header_seen:
            header_seen = len(vals) >= 6 and str(vals[0]).strip().lower() == "layer category"
            continue
        if len(vals) < 6:
            if rows:
                break  # end of the layer table
            continue
        category, layer, colour, ref, linetype, lw = vals[:6]
        cat = str(category).lower()
        group = next((g for k, g in GROUP_FROM_CATEGORY.items() if k in cat), "general")
        try:
            aci = int(ref)
        except (TypeError, ValueError):
            if str(colour).strip().lower() != "orange":
                sys.exit(f"{layer}: colour ref '{ref}' is not a number")
            aci = ORANGE_ACI
        lt = str(linetype).strip()
        lt = "Continuous" if lt.lower() == "continuous" else lt.upper().replace(" ", "")
        name = str(layer).strip().upper()
        rows.append({"group": group, "layer": name, "color_name": str(colour).strip(), "aci": aci,
                     "linetype": lt, "lineweight_mm": f"{float(lw):.2f}",
                     "description": old.get(name, {}).get("description", "")})
    if not rows:
        sys.exit("No layer table found (expected a header row starting with 'Layer Category').")
    with CSV_PATH.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["group", "layer", "color_name", "aci", "linetype", "lineweight_mm", "description"])
        w.writeheader()
        w.writerows(rows)
    new = {r["layer"] for r in rows}
    print(f"Wrote {CSV_PATH} with {len(rows)} layers from {args.file}")
    for n in sorted(set(old) - new):
        print(f"  removed: {n}")
    for n in sorted(new - set(old)):
        print(f"  added:   {n}")
    for r in rows:
        o = old.get(r["layer"])
        if o and (o["aci"] != r["aci"] or o["linetype"] != r["linetype"]
                  or abs(o["lineweight_mm"] - float(r["lineweight_mm"])) > 1e-6):
            print(f"  changed: {r['layer']}: ACI {o['aci']}->{r['aci']}, {o['linetype']}->{r['linetype']}, "
                  f"{o['lineweight_mm']:.2f}->{r['lineweight_mm']}")


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)

    def add(name, fn, output=True):
        sp = sub.add_parser(name)
        sp.add_argument("--group", action="append", choices=GROUPS, help="limit to a drawing group (repeatable)")
        if output:
            sp.add_argument("-o", "--output", help="output file (default: stdout)")
        sp.set_defaults(fn=fn)
        return sp

    add("list", cmd_list, output=False)
    add("lisp", cmd_lisp)
    add("scr", cmd_scr)
    add("dxf", cmd_dxf)
    add("audit", cmd_audit, output=False).add_argument("file", help="DXF (or DWG with ODA) to audit")

    sp = add("map", cmd_map)
    sp.add_argument("file", help="DXF (or DWG with ODA) to analyse")
    sp.set_defaults(fn=cmd_map)

    sp = add("fix", cmd_fix)
    sp.add_argument("file", help="DXF (or DWG with ODA) to bring to the standard")
    how = sp.add_mutually_exclusive_group()
    how.add_argument("--map", help="CSV from the map command (source_layer,target_layer); blank target = keep")
    how.add_argument("--auto-map", action="store_true", help="move entities using suggested targets without review")
    sp.add_argument("--add-missing", action="store_true", help="also create standard layers not in the drawing")
    sp.add_argument("--bylayer", action="store_true", help="reset object colour/linetype/lineweight overrides to ByLayer")
    sp.add_argument("--in-place", action="store_true", help="overwrite the input (a .bak copy is kept)")
    sp.add_argument("--dry-run", action="store_true", help="show the changes without saving")

    sp = sub.add_parser("import-xlsx", help="rebuild references/layers.csv from the Excel reference")
    sp.add_argument("file", help="Excel file, e.g. 'CAD Layer Colour Reference.xlsx'")
    sp.set_defaults(fn=cmd_import_xlsx)

    args = p.parse_args(argv)
    rc = args.fn(args)
    return rc or 0


if __name__ == "__main__":
    sys.exit(main())
