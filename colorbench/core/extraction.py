# rev 1.0
"""
colorbench/core/extraction.py

Qt migration step 4m. Palette extraction from an image, without Flask or Qt.

  Run     cluster the image's pixels in Lab space (k-means, near-duplicates merged, noise dropped),
          predict a recipe and find the nearest library color for each cluster, and stage them as
          extraction_swatches rows of one project. Nothing real is created yet. A project keeps one
          unreviewed batch; running again needs confirm_replace, and never touches colors already added.
  Commit  per swatch, in its own transaction: a library color of the project's brand within
          TIGHT_MATCH_THRESHOLD (dE00) is linked as it is; otherwise a new Extracted color is created
          (named "{prefix} – {suggested name} – {suffix}", batch-deduplicated, then library-deduplicated),
          put in the Palette if there is room, given a freshly predicted recipe, and linked to the project.
  Delete  unreviewed swatches only.
Every refusal raises ExtractionError with the message to show.
"""

import json
import sqlite3
from datetime import datetime
from pathlib import Path

import numpy as np
from PIL import Image
from scipy.cluster.vq import kmeans2

from color_guess import hex_to_family, hex_to_lab, lab_to_hex, lab_to_lch, rgb_array_to_lab
from mix_naming import generate_color_name
from solver import delta_e as compute_delta_e
from colorbench.core import colors as core_colors
from colorbench.core import images, prediction
from colorbench.core.library import effective_medium

K_MIN, K_MAX, K_DEFAULT = 5, 20, 10
ALLOWED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".tif", ".tiff"}
MAX_DIMENSION = 200             # clustering works on a copy downsampled to this many pixels a side
MERGE_THRESHOLD = 2.5           # dE00 under which two clusters count as the same color
NOISE_FLOOR = 0.005             # coverage a surviving cluster must have (anti-aliasing is not a color)
TIGHT_MATCH_THRESHOLD = 1.5     # dE00 under which a swatch links an existing color instead of creating one
KMEANS_RETRY_ATTEMPTS = 5       # seeds tried when k-means leaves a cluster empty
TOPUP_MAX_ATTEMPTS = 5          # extra raw clusters asked for when merging leaves fewer than requested
NO_COLORS = "couldn't find any real colors in that image -- try a different photo"


class ExtractionError(ValueError):
    pass


class NeedsConfirmation(Exception):
    """The project already has an unreviewed batch; running again replaces it."""

    def __init__(self, unreviewed_count, kept_count):
        super().__init__("replace the unreviewed extraction?")
        self.unreviewed_count = unreviewed_count
        self.kept_count = kept_count


def clamp_k(value, default=K_DEFAULT):
    """The number of colors asked for, within K_MIN-K_MAX (unreadable means the default)."""
    try:
        k = int(value)
    except (TypeError, ValueError):
        k = default
    return max(K_MIN, min(K_MAX, k))


# ----- clustering -----------------------------------------------------------------------------------
def nearest_library_color(conn, lab, brand=None):
    """The library color closest (dE00) to this Lab, optionally within one brand:
    {number, name, brand, medium, hex, delta_e}, or None when there is nothing to compare."""
    hex_value = lab_to_hex(*lab)
    if brand:
        rows = conn.execute("SELECT number, name, brand, medium, hex_value FROM colors WHERE brand = ?", (brand,)).fetchall()
    else:
        rows = conn.execute("SELECT number, name, brand, medium, hex_value FROM colors").fetchall()
    best, best_de = None, None
    for r in rows:
        de = compute_delta_e(hex_value, r["hex_value"])
        if best_de is None or de < best_de:
            best_de, best = de, r
    if best is None:
        return None
    return {"number": best["number"], "name": best["name"], "brand": best["brand"],
            "medium": effective_medium(best["medium"]), "hex": best["hex_value"], "delta_e": round(best_de, 2)}


def merge_near_duplicate_clusters(clusters):
    """Merge the closest pair (dE00 under MERGE_THRESHOLD) again and again: coverage adds up and the
    Lab is the coverage-weighted average."""
    clusters = list(clusters)
    while len(clusters) > 1:
        best_pair, best_de = None, None
        for i in range(len(clusters)):
            for j in range(i + 1, len(clusters)):
                de = compute_delta_e(lab_to_hex(*clusters[i]["lab"]), lab_to_hex(*clusters[j]["lab"]))
                if best_de is None or de < best_de:
                    best_de, best_pair = de, (i, j)
        if best_de is None or best_de >= MERGE_THRESHOLD:
            break
        i, j = best_pair
        a, b = clusters[i], clusters[j]
        total = a["coverage"] + b["coverage"]
        merged_lab = tuple((a["lab"][n] * a["coverage"] + b["lab"][n] * b["coverage"]) / total for n in range(3))
        clusters = [c for idx, c in enumerate(clusters) if idx not in (i, j)] + [{"lab": merged_lab, "coverage": total}]
    return clusters


def cluster_image_pixels(img, k):
    """K-means in Lab space on a downsampled copy of the (sRGB) image, near-duplicates merged and noise
    dropped, topped up toward k when merging left fewer and the image can support more.
    Returns [{"lab": (L, a, b), "coverage": fraction}]. Raises ValueError for an image with no pixels."""
    img = img.copy()
    img.thumbnail((MAX_DIMENSION, MAX_DIMENSION))
    if img.width == 0 or img.height == 0:
        raise ValueError("that image has no pixels to read")
    pixels = np.asarray(img).reshape(-1, 3)
    lab_pixels = rgb_array_to_lab(pixels)
    total_pixels = lab_pixels.shape[0]
    distinct = np.unique(lab_pixels, axis=0).shape[0]       # the real ceiling on raw clusters
    requested_k = max(1, min(k, distinct))

    def raw_clusters_for(kk):
        kk = max(1, min(kk, distinct))
        result = []
        for attempt_seed in range(KMEANS_RETRY_ATTEMPTS):
            centroids, labels = kmeans2(lab_pixels, kk, minit="++", seed=attempt_seed)
            attempt = []
            for i in range(kk):
                mask = labels == i
                count = int(mask.sum())
                if count == 0:
                    continue
                attempt.append({"lab": tuple(float(v) for v in lab_pixels[mask].mean(axis=0)),
                                "coverage": count / total_pixels})
            result = attempt
            if len(result) >= kk:
                break
        return result

    def merged_clusters_for(kk):
        return [c for c in merge_near_duplicate_clusters(raw_clusters_for(kk)) if c["coverage"] >= NOISE_FLOOR]

    clusters = merged_clusters_for(requested_k)
    topup_k = requested_k
    for _ in range(TOPUP_MAX_ATTEMPTS):
        if len(clusters) >= requested_k or topup_k >= distinct:
            break
        topup_k += 1
        candidate = merged_clusters_for(topup_k)
        if len(candidate) <= len(clusters):
            break
        clusters = candidate
    return clusters


def read_image(stream):
    """Open an image (a binary stream) as sRGB. Raises ExtractionError."""
    try:
        img = Image.open(stream)
        img.load()
        return images.to_srgb(img)
    except images.IMAGE_ERRORS as exc:
        raise ExtractionError(f"could not read that image -- {exc}")


# ----- staging --------------------------------------------------------------------------------------------
def suggested_name_for_lab(lab_l, lab_a, lab_b, family):
    L, C, h = lab_to_lch(lab_l, lab_a, lab_b)
    return generate_color_name(L, C, h, family)


def swatch_to_json(row):
    """One extraction_swatches row as the page shows it (a missing Lab falls back to the hex's)."""
    if row["lab_l"] is not None:
        lab_l, lab_a, lab_b = row["lab_l"], row["lab_a"], row["lab_b"]
    else:
        lab_l, lab_a, lab_b = hex_to_lab(row["hex_value"])
    return {"id": row["id"], "swatch_number": row["swatch_number"],
            "lab": {"L": row["lab_l"], "a": row["lab_a"], "b": row["lab_b"]},
            "hex": row["hex_value"], "family": row["family"],
            "suggested_name": suggested_name_for_lab(lab_l, lab_a, lab_b, row["family"]),
            "coverage": row["coverage_pct"],
            "nearest": json.loads(row["nearest_json"]) if row["nearest_json"] else None,
            "recipe": json.loads(row["recipe_json"]) if row["recipe_json"] else None,
            "added_to_library": bool(row["added_to_library"]),
            "library_color_number": row["library_color_number"]}


def run(conn, project_id, stream, filename, k, confirm_replace, ignore_custom, basic_only, photos_dir):
    """Stage a palette for a project from an image. `stream` is the open image file, `filename` its
    original name. Writes the staged rows and the project's source image (.extraction_source_<id><ext>)
    to `photos_dir`; the caller commits. Returns {project_id, project_name, source_image, swatches, kept_count}.
    Raises NeedsConfirmation or ExtractionError."""
    project = conn.execute("SELECT id, name, brand FROM projects WHERE id = ?", (project_id,)).fetchone() \
        if project_id is not None else None
    if project is None:
        raise ExtractionError("no project open and none chosen -- pick a project to save to")
    existing = conn.execute("SELECT added_to_library FROM extraction_swatches WHERE project_id = ?", (project_id,)).fetchall()
    unreviewed = sum(1 for r in existing if not r["added_to_library"])
    kept = sum(1 for r in existing if r["added_to_library"])
    if unreviewed and not confirm_replace:
        raise NeedsConfirmation(unreviewed, kept)
    if stream is None or not filename:
        raise ExtractionError("no image was attached")
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise ExtractionError("that doesn't look like an image file this app can read")
    k = clamp_k(k)
    img = read_image(stream)
    try:
        clusters = cluster_image_pixels(img, k)
    except ValueError as exc:
        raise ExtractionError(str(exc))
    if not clusters:
        raise ExtractionError(NO_COLORS)
    stream.seek(0)
    source_filename = f".extraction_source_{project_id}{ext}"
    (Path(photos_dir) / source_filename).write_bytes(stream.read())
    brand = project["brand"]
    conn.execute("DELETE FROM extraction_swatches WHERE project_id = ? AND added_to_library = 0", (project_id,))
    now = datetime.now().isoformat(timespec="seconds")
    swatches = []
    for i, c in enumerate(clusters, start=1):
        hex_value = lab_to_hex(*c["lab"])
        family = hex_to_family(hex_value)
        nearest = nearest_library_color(conn, c["lab"], brand=brand)
        pred = prediction.predict_recipe_for_hex(conn, hex_value, brand, ignore_custom, basic_only)
        recipe = pred["ingredients"] if pred["ok"] else None
        conn.execute(
            """INSERT INTO extraction_swatches
               (project_id, swatch_number, lab_l, lab_a, lab_b, hex_value, family, coverage_pct,
                nearest_json, recipe_json, added_to_library, library_color_number, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, NULL, ?)""",
            (project_id, i, c["lab"][0], c["lab"][1], c["lab"][2], hex_value, family, round(c["coverage"] * 100, 2),
             json.dumps(nearest) if nearest else None, json.dumps(recipe) if recipe else None, now))
        row = conn.execute("SELECT * FROM extraction_swatches WHERE id = last_insert_rowid()").fetchone()
        swatches.append(swatch_to_json(row))
    conn.execute("UPDATE projects SET extraction_source_image = ? WHERE id = ?", (source_filename, project_id))
    return {"project_id": project_id, "project_name": project["name"], "source_image": source_filename,
            "swatches": swatches, "kept_count": kept}


# ----- committing and deleting ------------------------------------------------------------------------------
def parse_ids(raw, require_valid=False):
    """The swatch ids sent as JSON text. Raises ExtractionError("no swatches selected") for anything but a
    non-empty list (and, with require_valid, a list with at least one integer). Unreadable items are skipped."""
    try:
        ids = json.loads(raw or "")
        if not isinstance(ids, list) or not ids:
            raise ValueError("empty")
    except ValueError:
        raise ExtractionError("no swatches selected")
    if require_valid:
        ids = [i for i in (_int(v) for v in ids) if i is not None]
        if not ids:
            raise ExtractionError("no swatches selected")
    return ids


def _int(value):
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def dedupe_batch_name(counts, name):
    """Within one commit, the second and later identical names get " (2)", " (3)"... (counts is mutated)."""
    count = counts.get(name, 0)
    counts[name] = count + 1
    return name if count == 0 else f"{name} ({count + 1})"


def create_extracted_color(conn, lab, brand, name_override=None):
    """A new library color from a cluster's Lab: family from its hex, flagged Extracted, the real Lab
    stored, a name already used in this brand getting " 2", " 3"..., and the Palette if there is room
    (an extracted color has no medium of its own, which counts as Acrylic).
    Returns (number, name, added_to_basic)."""
    hex_value = lab_to_hex(*lab)
    family = hex_to_family(hex_value)
    base_name = name_override if name_override else suggested_name_for_lab(*lab, family)
    name, suffix = base_name, 2
    while conn.execute("SELECT 1 FROM colors WHERE LOWER(TRIM(name)) = LOWER(TRIM(?)) AND LOWER(TRIM(brand)) = LOWER(TRIM(?))",
                       (name, brand)).fetchone():
        name = f"{base_name} {suffix}"
        suffix += 1
    row = {"name": name, "brand": brand, "family": family, "hex_value": hex_value,
           "is_custom_mix": 0, "is_extracted": 1, "in_brand_library": 1,
           "lab_l": lab[0], "lab_a": lab[1], "lab_b": lab[2]}
    number = core_colors.insert_color(conn, row)
    core_colors.log_activity(conn, "color_added", f"{name} ({brand})" if brand else name)
    return number, name, core_colors.add_to_basic_set_if_room(conn, number, None)


def link_to_project(conn, project_id, project_name, number, name):
    cur = conn.execute("INSERT OR IGNORE INTO project_colors (project_id, color_number, added_at) VALUES (?, ?, ?)",
                       (project_id, number, datetime.now().isoformat(timespec="seconds")))
    if cur.rowcount:
        core_colors.log_activity(conn, "color_added_to_project", f"{name} → {project_name}")


def attach_predicted_recipe(conn, number, target_hex, brand, ignore_custom, basic_only):
    """Solve a recipe for a color that now exists (without itself) and attach it to that color."""
    from colorbench.core import mixing
    pred = prediction.predict_recipe_for_hex(conn, target_hex, brand, ignore_custom, basic_only, exclude_number=number)
    if not pred["ok"]:
        return pred
    return mixing.save_recipe_card(conn, pred["ingredients"], pred["medium"], brand, target_hex=target_hex,
                                   save_to_project=False, target_color_number=number)


def commit_batch(connect, ids, ignore_custom, basic_only, prefix="", suffix="", progress=None):
    """Add the chosen staged swatches to the library and their project, each in its own transaction
    (one failing never undoes an earlier one). `connect()` returns a new open connection. A swatch that is
    missing or already added is skipped. `progress(done, total)` is called after each id.
    Returns {linked_existing, created_new, basic_set_skipped, cards_created, cards_skipped, results}."""
    prefix, suffix = (prefix or "").strip(), (suffix or "").strip()
    tally = {"linked_existing": 0, "created_new": 0, "basic_set_skipped": 0, "cards_created": 0, "cards_skipped": 0}
    results, counts = [], {}
    for done, raw in enumerate(ids, start=1):
        swatch_id = _int(raw)
        if swatch_id is None:
            continue
        conn = connect()
        try:
            row = conn.execute("SELECT es.*, p.name AS project_name, p.brand AS project_brand FROM extraction_swatches es "
                               "JOIN projects p ON p.id = es.project_id WHERE es.id = ?", (swatch_id,)).fetchone()
            if row is None or row["added_to_library"]:
                conn.rollback()
                continue
            lab = (row["lab_l"], row["lab_a"], row["lab_b"])
            brand = row["project_brand"]
            match = nearest_library_color(conn, lab, brand=brand)
            if match and match["delta_e"] < TIGHT_MATCH_THRESHOLD:
                number, name = match["number"], match["name"]
                tally["linked_existing"] += 1
            else:
                hex_value = lab_to_hex(*lab)
                suggested = suggested_name_for_lab(*lab, hex_to_family(hex_value))
                final_name = dedupe_batch_name(counts, " – ".join(p for p in (prefix, suggested, suffix) if p))
                number, name, added_to_basic = create_extracted_color(conn, lab, brand, name_override=final_name)
                tally["created_new"] += 1
                if not added_to_basic:
                    tally["basic_set_skipped"] += 1
                card = attach_predicted_recipe(conn, number, row["hex_value"], brand, ignore_custom, basic_only)
                tally["cards_created" if card.get("ok") else "cards_skipped"] += 1
            link_to_project(conn, row["project_id"], row["project_name"], number, name)
            conn.execute("UPDATE extraction_swatches SET added_to_library = 1, library_color_number = ? WHERE id = ?",
                         (number, swatch_id))
            conn.commit()
            results.append({"id": swatch_id, "ok": True, "library_color_number": number})
        except Exception:
            conn.rollback()
            import logging
            logging.getLogger("colorbench").exception("Could not commit extraction swatch %s", swatch_id)
            results.append({"id": swatch_id, "ok": False})
        finally:
            conn.close()
        if progress is not None:
            progress(done, len(ids))
    return {**tally, "results": results}


def delete_swatches(conn, ids):
    """Remove unreviewed staged swatches (added ones are skipped). Returns how many were removed."""
    ids = [i for i in (_int(v) for v in ids) if i is not None]
    if not ids:
        raise ExtractionError("no swatches selected")
    cur = conn.execute(f"DELETE FROM extraction_swatches WHERE added_to_library = 0 AND id IN ({','.join('?' * len(ids))})", ids)
    return cur.rowcount
