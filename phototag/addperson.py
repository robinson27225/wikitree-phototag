"""Bring one more relative into the list by WikiTree id, and remember them in family.csv."""
from __future__ import annotations

import csv
import json
import re
import urllib.parse
import urllib.request
from pathlib import Path

from .cc7 import Person, Roster

ID = re.compile(r"^[A-Za-zÀ-ɏ_'’\-]+-\d+$")
COLUMNS = ["WikiTree ID", "Given Name(s)", "Last name at birth", "Current last name", "Nickname", "Living",
           "Birth date", "Degree", "Death date"]


def lookup(wikitree_id: str) -> dict:
    """The public profile, or {} when it is private or cannot be reached. Only the id is sent."""
    q = urllib.parse.urlencode({"action": "getPeople", "keys": wikitree_id, "appId": "PhotoTag",
                                "fields": "Name,FirstName,MiddleName,LastNameAtBirth,LastNameCurrent,BirthDate,DeathDate,IsLiving"})
    try:
        data = json.load(urllib.request.urlopen(f"https://api.wikitree.com/api.php?{q}", timeout=20))
        data = data[0] if isinstance(data, list) else data
        return next((p for p in (data.get("people") or {}).values() if p.get("Name", "").lower() == wikitree_id.lower()), {})
    except (OSError, ValueError, AttributeError):
        return {}


def add(roster: Roster, family_csv: Path, wikitree_id: str, typed_name: str = "", fetch=lookup) -> Person | None:
    """Returns the person, or None when the profile hides the name and none was typed."""
    found = fetch(wikitree_id)
    date = lambda v: "" if not v or v.startswith("0000") else v.replace("-00", "")
    given = " ".join(v for v in (found.get("FirstName"), found.get("MiddleName")) if v)
    last = found.get("LastNameAtBirth") or wikitree_id.rsplit("-", 1)[0]
    if not given:
        words = typed_name.split()
        if not words:
            return None
        given = " ".join(words[:-1]) or words[0]
    died = date(found.get("DeathDate")) if found.get("IsLiving") == 0 else ""
    row = {"WikiTree ID": found.get("Name") or wikitree_id, "Given Name(s)": given, "Last name at birth": last,
           "Current last name": found.get("LastNameCurrent") or last, "Nickname": "", "Living": "no" if died else "yes",
           "Birth date": date(found.get("BirthDate")), "Degree": "3", "Death date": died}
    rows = []
    if family_csv.exists():
        with open(family_csv, newline="", encoding="utf-8-sig") as fh:
            rows = [r for r in csv.DictReader(fh) if r.get("WikiTree ID") != row["WikiTree ID"]]
    with open(family_csv, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, COLUMNS, extrasaction="ignore", restval="")
        w.writeheader()
        w.writerows(rows + [row])
    person = Person(id=row["WikiTree ID"], given=given, birth_last=last, current_last=row["Current last name"],
                    birth_date=row["Birth date"], death_date=died, birth_place="", degree=3, living=not died)
    roster.add(person)
    return person
