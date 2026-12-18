"""Proof sheets for downloaded furniture models (Poly Haven glTF) per style group.

Two halves in one file:
* run with the project Python: orchestrates Blender, builds manifest.json and the
  PNG contact sheets with Pillow.
      .venv/Scripts/python.exe tools/asset_sheet.py
  options: --grid  (default local/yonetmen-1217/mobilya/grid.json)
           --skip-render  (reuse tiles and measurements already on disk)
* run inside Blender (headless) by the orchestrator:
      blender --background --factory-startup --python tools/asset_sheet.py -- <mode> <job.json>
  mode "tiles": import every model, measure it, render one tile per model.
  mode "row":   build one living-room row per group at true scale and render it.

Models are only imported with Blender's own glTF importer; nothing from the
downloads is executed. Writes only under local/.
"""

import json
import math
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "local" / "assets"
OUT = ROOT / "local" / "yonetmen-1217" / "mobilya"
BLENDER = Path(os.getenv("PLANFILM_BLENDER", "blender"))
LIVING = ["sofa", "loveseat", "armchair", "ottoman", "coffee_table", "side_table", "tv_unit",
          "display_cabinet", "console_table", "wall_mirror", "bookcase", "ceiling_light_living",
          "plant_floor", "decor_vase", "wall_art"]
ROOM_TR = {"salon": "Salon", "yemek": "Yemek", "mutfak": "Mutfak", "yatak": "Yatak odası",
           "cocuk": "Çocuk / genç", "giris": "Giriş", "banyo": "Banyo", "balkon": "Balkon",
           "misafir": "Misafir"}


# --------------------------------------------------------------------------- Blender side

def _bl_setup_scene(bpy, size=(400, 400), samples=24):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    engines = [e.identifier for e in bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items]
    sc.render.engine = "BLENDER_EEVEE_NEXT" if "BLENDER_EEVEE_NEXT" in engines else "BLENDER_EEVEE"
    try:
        sc.eevee.taa_render_samples = samples
    except AttributeError:
        pass
    sc.render.resolution_x, sc.render.resolution_y = size
    sc.render.film_transparent = False
    sc.view_settings.view_transform = "AgX" if "AgX" in [i.identifier for i in sc.view_settings.bl_rna.properties["view_transform"].enum_items] else "Filmic"
    world = bpy.data.worlds.new("w")
    world.use_nodes = True
    bg = world.node_tree.nodes["Background"]
    bg.inputs[0].default_value = (0.82, 0.84, 0.88, 1)
    bg.inputs[1].default_value = 0.35
    sc.world = world
    return sc


def _bl_floor(bpy, size=60):
    bpy.ops.mesh.primitive_plane_add(size=size, location=(0, 0, 0))
    floor = bpy.context.active_object
    mat = bpy.data.materials.new("floor")
    mat.use_nodes = True
    p = mat.node_tree.nodes["Principled BSDF"]
    p.inputs["Base Color"].default_value = (0.55, 0.54, 0.52, 1)
    p.inputs["Roughness"].default_value = 0.85
    floor.data.materials.append(mat)
    return floor


def _bl_lights(bpy, center, radius):
    cx, cy, cz = center
    bpy.ops.object.light_add(type="AREA", location=(cx - radius * 1.2, cy - radius * 2.0, cz + radius * 2.2))
    key = bpy.context.active_object
    key.data.energy = 260 * max(radius, 0.4) ** 2
    key.data.size = max(radius * 3, 1.5)
    _bl_aim(key, center)
    bpy.ops.object.light_add(type="AREA", location=(cx + radius * 2.2, cy - radius * 0.5, cz + radius * 1.4))
    fill = bpy.context.active_object
    fill.data.energy = 90 * max(radius, 0.4) ** 2
    fill.data.size = max(radius * 3, 1.5)
    _bl_aim(fill, center)


def _bl_aim(obj, target):
    from mathutils import Vector
    d = Vector(target) - obj.location
    obj.rotation_euler = d.to_track_quat("-Z", "Y").to_euler()


def _bl_import(bpy, gltf_path):
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(gltf_path))
    objs = [o for o in bpy.data.objects if o not in before]
    for o in objs:  # some models ship door/drawer animations; they would override placement
        o["had_animation"] = bool(o.animation_data and o.animation_data.action)
        o.animation_data_clear()
    return objs


def _bl_bbox(objs):
    from mathutils import Vector
    lo = Vector((1e9, 1e9, 1e9))
    hi = Vector((-1e9, -1e9, -1e9))
    found = False
    for o in objs:
        if o.type != "MESH":
            continue
        for c in o.bound_box:
            w = o.matrix_world @ Vector(c)
            lo = Vector(map(min, lo, w))
            hi = Vector(map(max, hi, w))
            found = True
    return (lo, hi) if found else (None, None)


def _bl_measure(bpy, objs):
    bpy.context.view_layer.update()
    lo, hi = _bl_bbox(objs)
    meshes = [o for o in objs if o.type == "MESH"]
    tris = 0
    mats, images, missing = set(), set(), []
    for o in meshes:
        tris += sum(len(p.vertices) - 2 for p in o.data.polygons)
        for slot in o.material_slots:
            if slot.material:
                mats.add(slot.material.name)
                if slot.material.node_tree:
                    for n in slot.material.node_tree.nodes:
                        if n.type == "TEX_IMAGE" and n.image:
                            images.add(n.image.name)
                            if n.image.size[0] == 0:
                                missing.append(n.image.name)
    roots = [o for o in objs if o.parent is None]
    scale = [list(o.scale) for o in roots]
    return {
        "bbox_min": [round(v, 4) for v in lo], "bbox_max": [round(v, 4) for v in hi],
        "size_m": [round(h - l, 4) for l, h in zip(lo, hi)],
        "meshes": len(meshes), "triangles": tris, "materials": len(mats),
        "images": len(images), "images_missing": sorted(set(missing)),
        "root_objects": [o.name for o in roots], "root_scale": scale,
        "animated_objects": [o.name for o in objs if o.get("had_animation")],
        "armatures": len([o for o in objs if o.type == "ARMATURE"]),
        "root_location": [[round(v, 4) for v in o.location] for o in roots],
    }


def _bl_camera(bpy, center, radius, aspect=1.0, elev=0.42, azim=-0.62, lens=50):
    bpy.ops.object.camera_add()
    cam = bpy.context.active_object
    cam.data.lens = lens
    fov = 2 * math.atan(18 / lens)  # sensor 36 mm
    if aspect < 1:
        fov *= aspect
    dist = radius / math.sin(fov / 2) * 1.08
    cx, cy, cz = center
    cam.location = (cx + dist * math.cos(elev) * math.sin(-azim),
                    cy - dist * math.cos(elev) * math.cos(azim),
                    cz + dist * math.sin(elev))
    _bl_aim(cam, center)
    bpy.context.scene.camera = cam
    cam.data.clip_end = dist * 10
    return cam


def bl_tiles(job):
    import bpy
    results = {}
    for item in job["models"]:
        aid, gltf, out = item["id"], item["gltf"], item["tile"]
        rec = {"id": aid, "loads": False}
        try:
            _bl_setup_scene(bpy, size=(360, 360))
            objs = _bl_import(bpy, gltf)
            rec.update(_bl_measure(bpy, objs))
            rec["loads"] = rec["meshes"] > 0
            if item.get("fix"):  # picture shows the corrected model; numbers above stay raw
                _bl_apply_fix(bpy, objs, item["fix"])
                flo, fhi = _bl_bbox(objs)
                rec["fixed_size_m"] = [round(h - l, 4) for l, h in zip(flo, fhi)]
                lo, hi = list(flo), list(fhi)
            else:
                lo, hi = rec["bbox_min"], rec["bbox_max"]
            # sit the model on the floor for the picture only (measurements above are raw)
            for o in objs:
                if o.parent is None:
                    o.location.z -= lo[2]
            bpy.context.view_layer.update()
            size = rec.get("fixed_size_m") or rec["size_m"]
            center = ((lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, size[2] / 2)
            radius = max(0.5 * math.sqrt(size[0] ** 2 + size[1] ** 2 + size[2] ** 2), 0.05)
            _bl_floor(bpy, size=max(radius * 40, 10))
            _bl_lights(bpy, center, radius)
            _bl_camera(bpy, center, radius)
            bpy.context.scene.render.filepath = out
            bpy.ops.render.render(write_still=True)
        except Exception as exc:  # noqa: BLE001
            rec["error"] = repr(exc)
        results[aid] = rec
        print("TILE", aid, rec.get("size_m"), rec.get("error", ""), flush=True)
    Path(job["result"]).write_text(json.dumps(results, indent=1), encoding="utf-8")


def _bl_apply_fix(bpy, objs, fix):
    """Loader-style correction about the world origin: uniform scale, then yaw."""
    if not fix:
        return
    from mathutils import Matrix
    m = Matrix.Rotation(math.radians(fix.get("yaw_deg", 0)), 4, "Z") @ Matrix.Scale(fix.get("scale", 1), 4)
    for o in objs:
        if o.parent is None:
            o.matrix_world = m @ o.matrix_world
    bpy.context.view_layer.update()


def bl_row(job):
    import bpy
    _bl_setup_scene(bpy, size=(2400, 640), samples=48)
    x = 0.0
    placed = []
    gap = 0.35
    for item in job["items"]:
        objs = _bl_import(bpy, item["gltf"])
        bpy.context.view_layer.update()
        _bl_apply_fix(bpy, objs, item.get("fix"))
        lo, hi = _bl_bbox(objs)
        if lo is None:
            continue
        w = hi.x - lo.x
        hang = item["kind"].startswith("ceiling_light")
        dz = (2.7 - hi.z) if hang else -lo.z
        for o in objs:
            if o.parent is None:
                o.location.x += x - lo.x
                o.location.y += -lo.y - (hi.y - lo.y) / 2
                o.location.z += dz
        placed.append((item["kind"], x, x + w))
        x += w + gap
    total = max(x - gap, 1.0)
    center = (total / 2, 0, 1.35)
    _bl_floor(bpy, size=total * 8 + 20)
    _bl_lights(bpy, (total / 2, 0, 1.0), max(total / 3, 1.6))
    cam = _bl_camera(bpy, center, 3.0, aspect=1.0, elev=0.12, azim=0.0, lens=35)
    cam.data.type = "ORTHO"
    cam.data.ortho_scale = max(total * 1.04, 2.9 * 2400 / 640)
    bpy.context.scene.render.filepath = job["out"]
    bpy.ops.render.render(write_still=True)
    Path(job["out"] + ".json").write_text(json.dumps(placed), encoding="utf-8")


# --------------------------------------------------------------------------- orchestrator side

def run_blender(mode, job, log):
    jp = OUT / "work" / f"job-{mode}-{job.get('tag', 'x')}.json"
    jp.write_text(json.dumps(job), encoding="utf-8")
    with open(log, "w", encoding="utf-8") as fh:
        subprocess.run([str(BLENDER), "--background", "--factory-startup", "--python",
                        str(Path(__file__).resolve()), "--", mode, str(jp)],
                       stdout=fh, stderr=subprocess.STDOUT, check=False, timeout=7200)


def load_fetch(aid):
    f = ASSETS / "polyhaven" / aid / "fetch.json"
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else None


def sanity(rec, fetch):
    """Compare measured metres with the API's millimetre dimensions."""
    notes = []
    api = (fetch or {}).get("api_dimensions_mm")
    size = rec.get("size_m")
    if not size:
        return {"scale_ok": False, "up_ok": False, "notes": ["did not load"]}
    scale_ok = up_ok = None
    if api:
        api_m = [a / 1000 for a in api]
        ratio = [s / a if a else 1 for s, a in zip(size, api_m)]
        scale_ok = all(0.85 < r < 1.15 for r in ratio)
        up_ok = abs(size[2] - api_m[2]) <= 0.15 * max(api_m[2], 0.05)
        if not scale_ok:
            swapped = sorted(size) and all(0.85 < s / a < 1.15 for s, a in zip(sorted(size), sorted(api_m)) if a)
            notes.append("axes differ from API (rotated?)" if swapped else
                         f"size differs from API by x{sum(ratio)/3:.2f}")
    if max(size) > 6 or max(size) < 0.03:
        notes.append("implausible size")
        scale_ok = False
    lo = rec["bbox_min"]
    hi = rec["bbox_max"]
    cx, cy = (lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2
    origin = "floor centre"
    if abs(lo[2]) > 0.02:
        origin = f"bottom at z={lo[2]:+.3f} m"
        notes.append("origin not at floor")
    if abs(cx) > 0.05 * max(size[0], 0.2) or abs(cy) > 0.05 * max(size[1], 0.2):
        origin += f", footprint centre offset ({cx:+.3f}, {cy:+.3f}) m"
    if any(abs(s - 1) > 1e-3 for sc in rec.get("root_scale", []) for s in sc):
        notes.append(f"root scale {rec['root_scale']}")
    if rec.get("images_missing"):
        notes.append("missing textures: " + ", ".join(rec["images_missing"]))
    return {"scale_ok": scale_ok, "up_ok": up_ok, "origin": origin, "notes": notes}


def font(size):
    from PIL import ImageFont
    for name in ("arial.ttf", "segoeui.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            continue
    return ImageFont.load_default()


def dims_text(size):
    return f"{size[0]:.2f} x {size[1]:.2f} x {size[2]:.2f} m" if size else "?"


def group_sheet(gid, group, checklist, cells, measures, tiles_dir, path):
    from PIL import Image, ImageDraw
    tw, th, cols = 250, 300, 10
    f_t, f_s, f_b, f_h = font(15), font(12), font(30), font(26)
    rows_needed = 0
    rooms = []
    for room, kind, label, label_tr in checklist:
        if not rooms or rooms[-1][0] != room:
            rooms.append((room, []))
        rooms[-1][1].append((kind, label, label_tr))
    for room, kinds in rooms:
        rows_needed += math.ceil(len(kinds) / cols)
    head = 90
    W = cols * tw
    H = head + len(rooms) * 34 + rows_needed * th + 20
    im = Image.new("RGB", (W, H), (245, 244, 240))
    d = ImageDraw.Draw(im)
    counts = {"model": 0, "code": 0, "gap": 0}
    for c in cells.values():
        counts[c[0]] += 1
    n = len(cells)
    d.text((16, 12), f"{group['name_tr']}  ({group['name']})", fill=(20, 20, 20), font=f_h)
    d.text((16, 50), f"{group['look']}   |   model {counts['model']}/{n}  code {counts['code']}/{n}  gap {counts['gap']}/{n}",
           fill=(70, 70, 70), font=f_t)
    y = head
    colors = {"code": (214, 224, 236), "gap": (240, 210, 206)}
    for room, kinds in rooms:
        d.text((10, y + 6), ROOM_TR.get(room, room), fill=(30, 30, 30), font=font(20))
        y += 34
        for i, (kind, label, label_tr) in enumerate(kinds):
            x0 = (i % cols) * tw
            y0 = y + (i // cols) * th
            decision, ids, note = cells[kind]
            box = (x0 + 4, y0 + 4, x0 + tw - 4, y0 + th - 70)
            if decision == "model" and ids:
                bw = (box[2] - box[0]) // len(ids)
                for k, aid in enumerate(ids):
                    t = tiles_dir / f"{aid}.png"
                    if t.exists():
                        img = Image.open(t).convert("RGB")
                        img.thumbnail((bw, box[3] - box[1]))
                        im.paste(img, (box[0] + k * bw + (bw - img.width) // 2, box[1]))
                    else:
                        d.rectangle((box[0] + k * bw, box[1], box[0] + (k + 1) * bw, box[3]), fill=(200, 60, 60))
            else:
                d.rectangle(box, fill=colors[decision])
                txt = decision.upper()
                tw_ = d.textlength(txt, font=f_b)
                d.text(((box[0] + box[2] - tw_) / 2, (box[1] + box[3]) / 2 - 18), txt,
                       fill=(90, 110, 140) if decision == "code" else (170, 70, 60), font=f_b)
            ty = y0 + th - 66
            d.text((x0 + 6, ty), label_tr[:30], fill=(15, 15, 15), font=f_t)
            if decision == "model":
                d.text((x0 + 6, ty + 18), ", ".join(ids)[:36], fill=(60, 60, 60), font=f_s)
                m = measures.get(ids[0], {})
                fixed = " (fixed)" if m.get("fixed_size_m") else ""
                d.text((x0 + 6, ty + 34), dims_text(m.get("fixed_size_m") or m.get("size_m")) + fixed,
                       fill=(60, 60, 60), font=f_s)
            else:
                d.text((x0 + 6, ty + 18), label[:36], fill=(90, 90, 90), font=f_s)
                d.text((x0 + 6, ty + 34), note[:36], fill=(110, 110, 110), font=f_s)
        y += math.ceil(len(kinds) / cols) * th
    im.save(path)


def combined_sheet(groups, rows, cells_all, path):
    from PIL import Image, ImageDraw
    f_h, f_s = font(28), font(15)
    tiles = []
    for gid, row_png in rows:
        img = Image.open(row_png).convert("RGB")
        tiles.append((gid, img))
    w = max(t[1].width for t in tiles)
    h = sum(t[1].height + 100 for t in tiles)
    im = Image.new("RGB", (w, h), (245, 244, 240))
    d = ImageDraw.Draw(im)
    y = 0
    for gid, img in tiles:
        g = groups[gid]
        cells = cells_all[gid]
        missing = [k for k in LIVING if cells[k][0] != "model"]
        d.text((14, y + 10), f"{g['name_tr']}  ({g['name']})", fill=(20, 20, 20), font=f_h)
        d.text((14, y + 50), "not shown (code or gap): " + ", ".join(f"{k} [{cells[k][0]}]" for k in missing),
               fill=(90, 90, 90), font=f_s)
        d.text((14, y + 72), "true relative scale; ceiling lights hung at 2.7 m", fill=(120, 120, 120), font=f_s)
        im.paste(img, (0, y + 100))
        y += img.height + 100
    im.save(path)


def orchestrate(args):
    grid = json.loads(Path(args.grid).read_text(encoding="utf-8"))
    groups, checklist, cells_all = grid["groups"], grid["checklist"], grid["cells"]
    fixes = grid.get("fixes", {})
    work = OUT / "work"
    tiles_dir = work / "tiles"
    tiles_dir.mkdir(parents=True, exist_ok=True)
    ids = sorted({a for c in cells_all.values() for v in c.values() for a in v[1]})
    fetches = {a: load_fetch(a) for a in ids}
    absent = [a for a, f in fetches.items() if f is None]
    if absent:
        print("not downloaded:", absent)
    meas_path = work / "measure.json"
    if not args.skip_render:
        models = [{"id": a, "gltf": str(ASSETS / "polyhaven" / a / f["gltf"]), "tile": str(tiles_dir / f"{a}.png"),
                   "fix": fixes.get(a)}
                  for a, f in fetches.items() if f]
        run_blender("tiles", {"tag": "all", "models": models, "result": str(meas_path)}, work / "tiles.log")
        for gid in groups:
            items = []
            for kind in LIVING:
                d, aids, _ = cells_all[gid][kind]
                if d == "model":
                    for a in aids:
                        if fetches.get(a):
                            items.append({"kind": kind, "id": a, "fix": fixes.get(a),
                                          "gltf": str(ASSETS / "polyhaven" / a / fetches[a]["gltf"])})
            run_blender("row", {"tag": gid, "items": items, "out": str(work / f"row-{gid}.png")},
                        work / f"row-{gid}.log")
    measures = json.loads(meas_path.read_text(encoding="utf-8"))
    for gid, g in groups.items():
        group_sheet(gid, g, checklist, cells_all[gid], measures, tiles_dir, OUT / f"ozet-{gid}.png")
    combined_sheet(groups, [(gid, work / f"row-{gid}.png") for gid in groups], cells_all, OUT / "ozet.png")
    # ---- manifest
    mats = {}
    for g in groups.values():
        for role, key in g["materials"].items():
            rec = json.loads((ASSETS / key / "fetch.json").read_text(encoding="utf-8")) if (ASSETS / key / "fetch.json").exists() else None
            mats[key] = rec
    manifest = {
        "generated_by": "tools/asset_sheet.py", "asset_root": "local/assets",
        "licences": {"polyhaven": "CC0-1.0 https://polyhaven.com/license",
                     "ambientcg": "CC0-1.0 https://docs.ambientcg.com/license/"},
        "groups": groups,
        "checklist": [{"room": r, "kind": k, "label": l, "label_tr": t} for r, k, l, t in checklist],
        "cells": {}, "models": {}, "materials": {},
    }
    for gid, cells in cells_all.items():
        manifest["cells"][gid] = {k: {"decision": d, "assets": a, "note": n} for k, (d, a, n) in cells.items()}
    total_bytes = 0
    for a, f in fetches.items():
        if not f:
            manifest["models"][a] = {"downloaded": False}
            continue
        m = measures.get(a, {})
        size = sum(x["size"] for x in f["files"].values())
        total_bytes += size
        manifest["models"][a] = {
            "source": "polyhaven", "licence": f["licence"], "page": f["page"], "name": f["name"],
            "resolution": f["resolution"], "gltf": f"polyhaven/{a}/{f['gltf']}",
            "authors": f.get("authors"), "polycount_api": f.get("polycount"),
            "bytes": size, "files": {f"polyhaven/{a}/{k}": {"size": v["size"], "sha256": v["sha256"]} for k, v in f["files"].items()},
            "measured": {k: m.get(k) for k in ("loads", "size_m", "bbox_min", "bbox_max", "triangles", "meshes",
                                                 "materials", "images", "images_missing", "root_objects",
                                                 "root_scale", "animated_objects", "armatures", "error")},
            "api_dimensions_mm": f.get("api_dimensions_mm"),
            "sanity": sanity(m, f),
            "loader_fix": fixes.get(a),
            "fixed_size_m": m.get("fixed_size_m"),
            "used_in": sorted({f"{gid}:{k}" for gid, c in cells_all.items() for k, v in c.items() if a in v[1]}),
        }
    for key, rec in mats.items():
        if not rec:
            manifest["materials"][key] = {"downloaded": False}
            continue
        size = sum(x["size"] for x in rec["files"].values())
        total_bytes += size
        manifest["materials"][key] = {
            "source": rec["source"], "licence": rec["licence"], "page": rec["page"], "resolution": rec["resolution"],
            "tile_size_m": rec.get("tile_size_m"), "maps": {r: f"{key}/{n}" for r, n in rec["maps"].items()},
            "bytes": size, "files": {f"{key}/{k}": {"size": v["size"], "sha256": v["sha256"]} for k, v in rec["files"].items()},
            "used_in": sorted({f"{gid}:{role}" for gid, g in groups.items() for role, k in g["materials"].items() if k == key}),
        }
    manifest["totals"] = {"bytes_models_and_materials": total_bytes}
    (OUT / "manifest.json").write_text(json.dumps(manifest, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print("wrote", OUT / "manifest.json")


def main():
    if "--" in sys.argv:  # inside Blender
        mode, job = sys.argv[sys.argv.index("--") + 1:][:2]
        job = json.loads(Path(job).read_text(encoding="utf-8"))
        {"tiles": bl_tiles, "row": bl_row}[mode](job)
        return 0
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--grid", default=str(OUT / "grid.json"))
    ap.add_argument("--skip-render", action="store_true")
    orchestrate(ap.parse_args())
    return 0


if __name__ == "__main__":
    sys.exit(main())
