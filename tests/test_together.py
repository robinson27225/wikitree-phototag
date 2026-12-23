import numpy as np
from PIL import Image

from phototag import cluster, db as dbm, export, together


def album(db, tmp_path, rel, faces=1):
    path = tmp_path / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (400, 300), "gray").save(path)
    pid = db.execute("INSERT INTO photos(path,rel,width,height) VALUES(?,?,400,300)", (str(path), rel)).lastrowid
    for i in range(faces):
        db.execute("INSERT INTO faces(photo_id,x,y,w,h,score,emb) VALUES(?,?,.1,.1,.1,.9,?)", (pid, .7 - .3 * i, dbm.emb_to_blob(np.ones(128))))
    db.commit()
    return pid


def test_faces_are_listed_left_to_right_and_can_be_renamed_and_cleared(roster, tmp_path):
    db = dbm.connect(tmp_path / "d")
    pid = album(db, tmp_path, "Ancestors/Leona_CarlSr 001.jpg", faces=2)
    info = together.photo_info(db, roster, pid)
    assert [round(f["x"], 1) for f in info["faces"]] == [0.4, 0.7]
    assert info["file_words"] == ["Leona", "Carl Sr"]
    face = info["faces"][0]["id"]
    assert together.name_face(db, roster, face, "Nope-1") == "unknown WikiTree id"
    assert together.name_face(db, roster, face, "Robinson-1") is None
    assert together.name_face(db, roster, face, "local:  Aunt   Mae ") is None
    assert db.execute("SELECT person_id FROM faces WHERE id=?", (face,)).fetchone()[0] == "local:Aunt Mae"
    together.name_face(db, roster, face, None)
    assert db.execute("SELECT person_id, label_src FROM faces WHERE id=?", (face,)).fetchone()[:] == (None, None)


def test_notes_date_the_photo_appear_in_the_download_and_mark_it_done(roster, tmp_path):
    db = dbm.connect(tmp_path / "d")
    pid = album(db, tmp_path, "picnic.jpg")
    assert together.photo_list(db, "*", "new") == [pid] and together.photo_list(db, "", "people") == [pid]
    together.save_note(db, pid, {"note": "Picnic at the lake", "date_text": "summer 1964", "place": "Aberdeen", "helper": "Mum", "done": True})
    assert db.execute("SELECT year, year_src FROM photos").fetchone()[:] == (1964, "family")
    assert together.photo_list(db, "*", "new") == []
    out = together.notes_csv(db, roster)
    assert "Picnic at the lake" in out and "(not named)" in out and "Mum" in out
    together.save_note(db, pid, {"note": "Picnic", "date_text": ""})
    assert db.execute("SELECT year FROM photos").fetchone()[0] is None


def test_a_hand_drawn_box_without_a_face_print_never_breaks_grouping_and_blocks_export(roster, tmp_path):
    db = dbm.connect(tmp_path / "d")
    pid = album(db, tmp_path, "group.jpg")
    db.execute("UPDATE faces SET person_id='Robinson-1', label_src='user'")
    db.execute("INSERT INTO faces(photo_id,x,y,w,h,score) VALUES(?,0,0,.1,.1,1)", (pid,))     # boxed by hand, no embedding
    db.commit()
    assert cluster.cluster(db) == 0
    assert cluster.focus(db, roster, "Robinson-1")["faces"] == []
    assert together.photo_info(db, roster, pid)["faces"][0]["suggestions"] == []
    assert export.export(db, roster, tmp_path / "out", tmp_path)["exported_photos"] == 0      # unnamed: stays private


def test_backups_are_dated_copies(tmp_path):
    db = dbm.connect(tmp_path)
    album(db, tmp_path, "a.jpg")
    assert together.backup(db, tmp_path).stat().st_size > 0


def test_voice_clips_are_saved_listed_and_only_set_aside_when_removed(roster, tmp_path):
    from phototag import recordings
    db = dbm.connect(tmp_path)
    pid = album(db, tmp_path, "a.jpg")
    assert recordings.save(tmp_path, pid, "video/mp4", b"x") is None
    one = recordings.save(tmp_path, pid, "audio/webm;codecs=opus", b"hello")
    two = recordings.save(tmp_path, pid, "audio/mp4", b"there")
    assert recordings.names(tmp_path, pid) == sorted([one, two])
    assert recordings.path(tmp_path, pid, "../../phototag.db") is None
    assert one in together.notes_csv(db, roster, tmp_path)          # a photo with only a recording still appears
    assert recordings.remove(tmp_path, pid, one)
    assert recordings.names(tmp_path, pid) == [two]
    assert (tmp_path / "recordings" / "removed" / f"photo-{pid}-{one}").read_bytes() == b"hello"


def test_adding_a_missing_relative_by_id_stays_private_unless_they_have_died(tmp_path, roster):
    from phototag import addperson
    from phototag.cc7 import Roster
    fam = tmp_path / "family.csv"
    assert addperson.add(roster, fam, "Smith-9", fetch=lambda i: {}) is None                      # private, no name typed
    p = addperson.add(roster, fam, "Smith-9", "Aunt Jane Smith", fetch=lambda i: {})
    assert p.name == "Aunt Jane Smith" and not roster.is_deceased("Smith-9")
    d = addperson.add(roster, fam, "Jones-5", fetch=lambda i: {"Name": "Jones-5", "FirstName": "Amy", "LastNameAtBirth": "Jones",
                                                             "IsLiving": 0, "BirthDate": "1900-01-00", "DeathDate": "1970-00-00"})
    assert roster.is_deceased("Jones-5") and d.lifespan == "1900–1970"
    again = Roster.from_csv(tmp_path / "cc7.csv")                                                 # remembered next time
    assert again.is_deceased("Jones-5") and not again.is_deceased("Smith-9")
