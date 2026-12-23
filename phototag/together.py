"""'Look together': go through the album one photo at a time, say who is who, and write down the stories."""
from __future__ import annotations

import csv
import io
import re
import sqlite3
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageOps

from . import cluster as clustering
from . import dates, models, recordings
from .cc7 import Roster
from .db import IGNORE, LOCAL, OTHER, blob_to_emb, emb_to_blob

_SKIP_WORDS = {"img", "scan", "copy", "family", "photo", "and", "with", "the", "kids", "dsc", "edited"}


def folders(db: sqlite3.Connection) -> list[dict]:
    counts: dict[str, int] = {}
    for r in db.execute("SELECT rel FROM photos WHERE dup_of IS NULL AND error IS NULL"):
        top = r["rel"].split("/", 1)[0] if "/" in r["rel"] else ""
        counts[top] = counts.get(top, 0) + 1
    return [{"name": k, "photos": v} for k, v in sorted(counts.items())]


def photo_list(db: sqlite3.Connection, folder: str | None = None, show: str = "people") -> list[int]:
    """Photo ids in album order. show: people | unnamed | new (no notes or 'done' yet) | all."""
    sql = "SELECT p.id, p.rel FROM photos p WHERE p.dup_of IS NULL AND p.error IS NULL AND p.width IS NOT NULL"
    if show == "people":
        sql += " AND EXISTS(SELECT 1 FROM faces f WHERE f.photo_id=p.id AND COALESCE(f.person_id,'') != '!ignore')"
    elif show == "unnamed":
        sql += " AND EXISTS(SELECT 1 FROM faces f WHERE f.photo_id=p.id AND f.person_id IS NULL)"
    elif show == "new":
        sql += (" AND EXISTS(SELECT 1 FROM faces f WHERE f.photo_id=p.id)"
                " AND NOT EXISTS(SELECT 1 FROM photo_notes n WHERE n.photo_id=p.id AND n.reviewed_at IS NOT NULL)")
    rows = db.execute(sql).fetchall()
    if folder is not None and folder != "*":
        rows = [r for r in rows if (r["rel"].split("/", 1)[0] if "/" in r["rel"] else "") == folder]
    # ancestors first, then the numbered family folders, then the loose photos
    def key(r):
        rel = r["rel"]
        group = 0 if rel.startswith("Ancestors/") else 1 if "/" in rel else 2
        return (group, rel.lower())
    return [r["id"] for r in sorted(rows, key=key)]


def file_words(rel: str) -> list[str]:
    """Names written into a file name ('JohnSr_Mae_Ida 003.jpg' -> John Sr, Mae, Ida)."""
    stem = re.sub(r"[\s_-]*\d+(\s*copy\s*\d*)?$", "", Path(rel).stem, flags=re.I)
    out: list[str] = []
    for w in re.sub(r"[_\-]+", " ", stem).split():
        w = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", w)          # 'JohnSr' -> 'John Sr', 'AnnaMae' -> 'Anna Mae'
        if len(w) >= 3 and w.replace(" ", "").isalpha() and w.lower() not in _SKIP_WORDS and w not in out:
            out.append(w)
    return out


def recent_people(db: sqlite3.Connection, limit: int = 14) -> list[str]:
    return [r[0] for r in db.execute(
        "SELECT person_id FROM faces WHERE person_id IS NOT NULL AND person_id NOT IN (?, ?) "
        "GROUP BY person_id ORDER BY MAX(COALESCE(labeled_at,'')) DESC, COUNT(*) DESC LIMIT ?", (IGNORE, OTHER, limit))]


def photo_info(db: sqlite3.Connection, roster: Roster, photo_id: int) -> dict | None:
    p = db.execute("SELECT * FROM photos WHERE id=?", (photo_id,)).fetchone()
    if not p:
        return None
    rows = db.execute("SELECT * FROM faces WHERE photo_id=? AND COALESCE(person_id,'') != ? ORDER BY x", (photo_id, IGNORE)).fetchall()
    ex = clustering.exemplars(db)
    window = dates.photo_windows(db, roster).get(photo_id)
    faces = []
    for f in rows:
        suggestions = []
        if f["person_id"] is None and f["emb"] is not None and ex:
            found = clustering.suggest(blob_to_emb(f["emb"]), ex, roster, [window])
            suggestions = [s for s in found if s["score"] >= 0.36 and s["plausible"]]
        faces.append({"id": f["id"], "x": f["x"], "y": f["y"], "w": f["w"], "h": f["h"],
                      "person_id": f["person_id"], "suggestions": suggestions})
    n = db.execute("SELECT * FROM photo_notes WHERE photo_id=?", (photo_id,)).fetchone()
    return {"id": p["id"], "rel": p["rel"], "year": p["year"], "year_src": p["year_src"],
            "caption": p["text_hint"] or "", "faces": faces, "file_words": file_words(p["rel"]),
            "note": {k: (n[k] or "") if n else "" for k in ("note", "date_text", "place", "helper")},
            "done": bool(n and n["reviewed_at"])}


def save_note(db: sqlite3.Connection, photo_id: int, body: dict) -> None:
    fields = {k: str(body.get(k, "")).strip()[:4000] for k in ("note", "date_text", "place", "helper")}
    db.execute("INSERT OR IGNORE INTO photo_notes(photo_id) VALUES(?)", (photo_id,))
    db.execute("UPDATE photo_notes SET note=?, date_text=?, place=?, helper=?, updated_at=datetime('now') WHERE photo_id=?",
               (*fields.values(), photo_id))
    if body.get("done"):
        db.execute("UPDATE photo_notes SET reviewed_at=datetime('now') WHERE photo_id=?", (photo_id,))
    years = set(re.findall(r"(?<!\d)(1[89]\d\d|20[0-2]\d)(?!\d)", fields["date_text"]))
    if len(years) == 1:      # what the family remembers beats a guess and dates the photo
        db.execute("UPDATE photos SET year=?, year_src='family' WHERE id=?", (int(years.pop()), photo_id))
    elif not fields["date_text"]:
        db.execute("UPDATE photos SET year=NULL, year_src=NULL WHERE id=? AND year_src='family'", (photo_id,))
    db.commit()


def name_face(db: sqlite3.Connection, roster: Roster, face_id: int, person_id: str | None) -> str | None:
    """Set, change, or clear the name on one face. Returns an error message, or None."""
    if person_id:
        if person_id.startswith(LOCAL):
            person_id = LOCAL + " ".join(person_id[len(LOCAL):].split())[:80]
            if person_id == LOCAL:
                return "name required"
        elif person_id not in (IGNORE, OTHER) and not roster.get(person_id):
            return "unknown WikiTree id"
    db.execute("UPDATE faces SET person_id=?, label_src=?, labeled_at=datetime('now') WHERE id=?",
               (person_id or None, "user" if person_id else None, face_id))
    db.commit()
    return None


def add_face(db: sqlite3.Connection, data_dir: Path, models_dir: Path, photo_id: int, box: list[float]) -> int | None:
    """Box a face the detector missed. An embedding is computed when the detector can find it inside the box."""
    p = db.execute("SELECT path FROM photos WHERE id=?", (photo_id,)).fetchone()
    if not p:
        return None
    x, y, w, h = (min(1.0, max(0.0, float(v))) for v in box)
    w, h = min(w, 1 - x), min(h, 1 - y)
    if w < 0.008 or h < 0.008:
        return None
    img = ImageOps.exif_transpose(Image.open(p["path"])).convert("RGB")
    W, H = img.size
    crop = img.crop((int((x - w * .3) * W), int((y - h * .3) * H), int((x + w * 1.3) * W), int((y + h * 1.3) * H)))
    emb = None
    try:
        side = max(crop.size)
        scale = 320 / side if side else 1
        small = crop.resize((max(1, round(crop.width * scale)), max(1, round(crop.height * scale))))
        bgr = cv2.cvtColor(np.asarray(small), cv2.COLOR_RGB2BGR)
        detector, recognizer = models.load(models_dir)
        detector.setScoreThreshold(0.4)
        detector.setInputSize((bgr.shape[1], bgr.shape[0]))
        _, found = detector.detect(bgr)
        if found is not None:
            row = max(found, key=lambda r: r[2] * r[3])
            v = recognizer.feature(recognizer.alignCrop(bgr, row))[0]
            emb = emb_to_blob(v / (np.linalg.norm(v) or 1.0))
    except (cv2.error, SystemExit):
        pass
    cur = db.execute("INSERT INTO faces(photo_id,x,y,w,h,score,emb) VALUES(?,?,?,?,?,?,?)", (photo_id, x, y, w, h, 1.0, emb))
    thumbs = data_dir / "thumbs"
    thumbs.mkdir(parents=True, exist_ok=True)
    crop.resize((128, 128)).save(thumbs / f"{cur.lastrowid}.jpg", "JPEG", quality=85)
    db.commit()
    return cur.lastrowid


def notes_csv(db: sqlite3.Connection, roster: Roster, data_dir: Path | None = None) -> str:
    """Every photo that has a note, date, or place, with who is in it (left to right)."""
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["photo", "people, left to right", "date", "place", "notes and stories", "identified with", "voice recordings"])
    noted = {r["photo_id"]: dict(r) for r in db.execute(
        "SELECT * FROM photo_notes WHERE COALESCE(note,'')!='' OR COALESCE(date_text,'')!='' OR COALESCE(place,'')!=''")}
    spoken = {}
    if data_dir and (data_dir / "recordings").exists():
        for d in (data_dir / "recordings").glob("photo-*"):
            clips = recordings.names(data_dir, int(d.name.split("-")[1]))
            if clips:
                spoken[int(d.name.split("-")[1])] = clips
    rows = []
    for pid in set(noted) | set(spoken):
        p = db.execute("SELECT rel FROM photos WHERE id=?", (pid,)).fetchone()
        if p:
            rows.append({"note": "", "date_text": "", "place": "", "helper": ""} | noted.get(pid, {}) | {"photo_id": pid, "rel": p["rel"]})
    for n in sorted(rows, key=lambda r: r["rel"]):
        names = []
        for f in db.execute("SELECT person_id FROM faces WHERE photo_id=? AND COALESCE(person_id,'')!=? ORDER BY x", (n["photo_id"], IGNORE)):
            pid = f["person_id"]
            if not pid:
                names.append("(not named)")
            elif pid == OTHER:
                names.append("(not family)")
            elif pid.startswith(LOCAL):
                names.append(pid[len(LOCAL):])
            elif roster.get(pid):
                names.append(f"{roster.get(pid).name} [{pid}]")
        clips = "; ".join(f"recordings/photo-{n['photo_id']}/{c}" for c in spoken.get(n["photo_id"], []))
        w.writerow([n["rel"], "; ".join(names), n["date_text"], n["place"], n["note"], n["helper"], clips])
    return buf.getvalue()


def backup(db: sqlite3.Connection, data_dir: Path, keep: int = 20) -> Path:
    """A dated copy of every name and note. Cheap insurance against a tidied-up folder or a slip."""
    folder = data_dir / "backups"
    folder.mkdir(parents=True, exist_ok=True)
    dest = folder / f"phototag-{datetime.now():%Y%m%d-%H%M%S}.db"
    out = sqlite3.connect(dest)
    with out:
        db.backup(out)
    out.close()
    for old in sorted(folder.glob("phototag-*.db"))[:-keep]:
        old.unlink()
    return dest
