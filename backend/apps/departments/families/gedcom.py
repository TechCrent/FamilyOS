"""GEDCOM 5.5.1 export and import for D02 (§3.5, §3.12).

Export is permission-aware: only this family's people the viewer can see,
and details a person keeps private (living people's birth dates, for one)
are left out. Import reads a file into a preview first: every individual is
checked against people already recorded, and nothing is created until a
member manager applies it, choosing for each possible duplicate whether it
is the same person. Imported claims arrive as "reported", never verified.
"""

from __future__ import annotations

import datetime
import re

from django.db import transaction
from django.utils import timezone

from apps.platform.common.exceptions import PermissionDeniedError, ValidationPlatformError
from apps.platform.identity.models import Person

from . import services as s
from .models import FamilyMembership, FamilyRelationship, GedcomImport

MONTHS = ["JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"]
MAX_BYTES = 5 * 1024 * 1024
MAX_PEOPLE = 5000


# How a couple who aren't married go into the file, so they don't come back as husband and wife.
STATS = {"partner": "Not married", "former_partner": "Not married", "parents": "Not recorded"}


def _gdate(d: datetime.date | None, precision: str = "exact") -> str:
    if not d:
        return ""
    if precision == "year":
        return str(d.year)
    if precision in ("estimated", "range"):
        return f"ABT {d.year}"
    return f"{d.day} {MONTHS[d.month - 1]} {d.year}"


def export(account, fg) -> str:
    s.require_member(account, fg)
    tree = s.tree(account, fg)
    recorded = [r for r in tree["relationships"] if not r["derived"]]  # an export carries only what was recorded
    ids = {p["id"] for p in tree["people"]}
    people = {str(p.id): p for p in Person.objects.filter(id__in=ids)}
    xref = {pid: f"@I{n}@" for n, pid in enumerate(sorted(ids), start=1)}
    lines = ["0 HEAD", "1 SOUR FamilyOS", "1 GEDC", "2 VERS 5.5.1", "2 FORM LINEAGE-LINKED", "1 CHAR UTF-8",
             f"1 DATE {_gdate(timezone.localdate())}"]
    families: dict = {}
    child_of: dict = {}
    for r in recorded:
        if r["type"] in ("spouse", "former_spouse", "partner", "former_partner"):
            key = tuple(sorted((r["from"], r["to"])))
            families.setdefault(key, {"children": set(), "type": r["type"]})
    parents_of: dict = {}
    for r in recorded:
        if r["type"] in ("biological_parent", "adoptive_parent", "step_parent"):
            parents_of.setdefault(r["to"], []).append((r["from"], r["type"]))
    for child, ps in parents_of.items():
        bio = [p for p, t in ps if t == "biological_parent"] or [p for p, _ in ps]
        key = tuple(sorted(bio[:2])) if len(bio) >= 2 else (bio[0],)
        fam = families.setdefault(key, {"children": set(), "type": "parents" if len(key) == 2 else "single"})
        fam["children"].add(child)
    fxref = {k: f"@F{n}@" for n, k in enumerate(families, start=1)}
    for key, fam in families.items():
        for c in fam["children"]:
            child_of.setdefault(c, []).append(fxref[key])
    spouse_in: dict = {}
    for key in families:
        for pid in key:
            spouse_in.setdefault(pid, []).append(fxref[key])
    for pid in sorted(ids):
        p = people[pid]
        lines.append(f"0 {xref[pid]} INDI")
        given, _, surname = p.legal_name.rpartition(" ")
        lines.append(f"1 NAME {given or surname} /{surname if given else ''}/")
        if p.preferred_name and p.preferred_name != p.legal_name:
            lines.append(f"2 NICK {p.preferred_name}")
        if s.field_visible(account, p, "gender") and p.gender:
            g = p.gender.lower()
            lines.append("1 SEX " + ("F" if g in ("female", "f", "woman") else "M" if g in ("male", "m", "man") else "U"))
        born = p.date_of_birth if s.field_visible(account, p, "date_of_birth") else None
        place = p.place_of_birth if s.field_visible(account, p, "place_of_birth") else ""
        if born or place:
            lines.append("1 BIRT")
            if born:
                lines.append(f"2 DATE {_gdate(born, p.birth_date_precision)}")
            if place:
                lines.append(f"2 PLAC {place}")
        if p.is_deceased:
            lines.append("1 DEAT Y" if not p.date_of_death else "1 DEAT")
            if p.date_of_death:
                lines.append(f"2 DATE {_gdate(p.date_of_death, p.death_date_precision)}")
        if s.field_visible(account, p, "occupation") and p.occupation:
            lines.append(f"1 OCCU {p.occupation}")
        for f in child_of.get(pid, []):
            lines.append(f"1 FAMC {f}")
        for f in spouse_in.get(pid, []):
            lines.append(f"1 FAMS {f}")
    for key, fam in families.items():
        lines.append(f"0 {fxref[key]} FAM")
        for n, pid in enumerate(key):
            lines.append(f"1 {'HUSB' if n == 0 else 'WIFE'} {xref[pid]}")
        for c in sorted(fam["children"]):
            lines.append(f"1 CHIL {xref[c]}")
        if fam["type"] in STATS:  # programs that don't know this line leave it out
            lines.append(f"1 _STAT {STATS[fam['type']]}")
        if fam["type"] in ("former_spouse", "former_partner"):
            lines.append("1 DIV Y")
    lines.append("0 TRLR")
    s._audit(account, fg, "gedcom.exported", f"GEDCOM exported ({len(ids)} people)", "FamilyGroup", fg.id)
    return "\n".join(lines) + "\n"


_DATE = re.compile(r"^(?:(ABT|EST|CAL|BEF|AFT)\s+)?(?:(\d{1,2})\s+)?(?:([A-Z]{3})\s+)?(\d{3,4})$")


def _parse_date(text: str):
    """Return (date, precision) from a GEDCOM date, or (None, 'unknown')."""
    m = _DATE.match((text or "").strip().upper())
    if not m:
        return None, "unknown"
    qual, day, mon, year = m.groups()
    month = MONTHS.index(mon) + 1 if mon in MONTHS else 1
    try:
        d = datetime.date(int(year), month, int(day) if day else 1)
    except ValueError:
        return None, "unknown"
    if qual:
        return d, "estimated"
    return d, "exact" if day and mon else "month" if mon else "year"


def parse(text: str) -> tuple[dict, list]:
    people: dict = {}
    fams: dict = {}
    errors: list = []
    cur = None
    sub = None
    for n, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip().lstrip("﻿")
        if not line:
            continue
        parts = line.split(" ", 2)
        if not parts[0].isdigit():
            errors.append(f"Line {n}: not a GEDCOM line.")
            continue
        level = int(parts[0])
        if level == 0:
            sub = None
            if len(parts) >= 3 and parts[1].startswith("@") and parts[2].startswith("INDI"):
                cur = people.setdefault(parts[1], {"xref": parts[1], "name": "", "sex": "", "birth": "", "birth_place": "",
                                                   "death": "", "deceased": False, "occupation": ""})
            elif len(parts) >= 3 and parts[1].startswith("@") and parts[2].startswith("FAM"):
                cur = fams.setdefault(parts[1], {"xref": parts[1], "husb": None, "wife": None, "chil": [], "div": False, "stat": ""})
            else:
                cur = None
            continue
        if cur is None:
            continue
        tag = parts[1] if len(parts) > 1 else ""
        val = parts[2] if len(parts) > 2 else ""
        if "name" in cur:
            if level == 1:
                sub = tag
                if tag == "NAME" and not cur["name"]:
                    cur["name"] = re.sub(r"\s+", " ", val.replace("/", " ")).strip()
                elif tag == "SEX":
                    cur["sex"] = {"F": "female", "M": "male"}.get(val.strip().upper(), "")
                elif tag == "DEAT":
                    cur["deceased"] = True
                elif tag == "OCCU":
                    cur["occupation"] = val[:255]
            elif level == 2 and sub == "BIRT":
                if tag == "DATE":
                    cur["birth"] = val
                elif tag == "PLAC":
                    cur["birth_place"] = val[:255]
            elif level == 2 and sub == "DEAT" and tag == "DATE":
                cur["death"] = val
        else:
            if level == 1 and tag in ("HUSB", "WIFE"):
                cur[tag.lower()] = val.strip()
            elif level == 1 and tag == "CHIL":
                cur["chil"].append(val.strip())
            elif level == 1 and tag == "DIV":
                cur["div"] = True
            elif level == 1 and tag == "_STAT":
                cur["stat"] = val.strip().lower()
    for x, p in list(people.items()):
        if not p["name"]:
            errors.append(f"{x}: no name; skipped.")
            people.pop(x)
    for f in fams.values():
        for ref in [f["husb"], f["wife"], *f["chil"]]:
            if ref and ref not in people:
                errors.append(f"{f['xref']}: refers to unknown person {ref}.")
    return {"people": people, "families": fams}, errors


def preview(*, account, fg, file_name, content: bytes) -> GedcomImport:
    if not s.can_manage(account, fg):
        raise PermissionDeniedError("Importing family data needs a member manager.")
    if len(content) > MAX_BYTES:
        raise ValidationPlatformError("The file is larger than 5 MB.")
    try:
        text = content.decode("utf-8")
    except UnicodeDecodeError:
        text = content.decode("latin-1")
    if "0 HEAD" not in text[:2000]:
        raise ValidationPlatformError("This doesn't look like a GEDCOM file.")
    parsed, errors = parse(text)
    if not parsed["people"]:
        raise ValidationPlatformError("No people were found in the file.")
    if len(parsed["people"]) > MAX_PEOPLE:
        raise ValidationPlatformError(f"The file has more than {MAX_PEOPLE} people.")
    for p in parsed["people"].values():
        d, _ = _parse_date(p["birth"])
        dupes = s.possible_duplicates(fg, legal_name=p["name"], date_of_birth=d)
        p["candidates"] = [{"id": str(c.id), "name": c.display_name,
                            "born": c.date_of_birth.year if c.date_of_birth else None} for c in dupes[:5]]
    imp = GedcomImport.objects.create(family_group=fg, file_name=(file_name or "")[:255], parsed=parsed, errors=errors,
                                      uploaded_by=account)
    return imp


def preview_payload(imp: GedcomImport) -> dict:
    people = imp.parsed.get("people", {})
    return {"id": str(imp.id), "file_name": imp.file_name, "status": imp.status, "errors": imp.errors[:200],
            "people": [{"xref": x, "name": p["name"], "born": p["birth"], "died": p["death"], "deceased": p["deceased"],
                        "candidates": p.get("candidates", [])} for x, p in list(people.items())[:2000]],
            "families": len(imp.parsed.get("families", {})), "result": imp.result}


@transaction.atomic
def apply(*, account, fg, imp: GedcomImport, matches: dict) -> GedcomImport:
    """matches: {xref: existing person id | "new"}. People with candidates must
    have a choice; everyone else is created."""
    if not s.can_manage(account, fg):
        raise PermissionDeniedError("Importing family data needs a member manager.")
    imp = GedcomImport.objects.select_for_update().get(id=imp.id)
    if not imp.is_open:
        raise ValidationPlatformError("This import was already applied, discarded or has expired.")
    people = imp.parsed["people"]
    allowed = s.family_person_ids(fg, include_pending=True)
    by_xref: dict = {}
    created = linked = 0
    for x, p in people.items():
        choice = (matches or {}).get(x)
        if p.get("candidates") and not choice:
            raise ValidationPlatformError(f"Say whether {p['name']} is someone already recorded.")
        if choice and choice != "new":
            if not s._is_uuid(choice) or s._uuid(choice) not in allowed:
                raise ValidationPlatformError(f"{p['name']}: pick one of this family's people.")
            by_xref[x] = Person.objects.get(id=choice)
            linked += 1
            continue
        born, bp = _parse_date(p["birth"])
        died, dp = _parse_date(p["death"])
        person = Person.objects.create(legal_name=p["name"][:255], date_of_birth=born, birth_date_precision=bp if born else "unknown",
                                       date_of_death=died, death_date_precision=dp if died else "unknown",
                                       is_deceased=p["deceased"] or bool(died), gender=p["sex"], place_of_birth=p["birth_place"],
                                       occupation=p["occupation"])
        # Everyone imported waits for review; a death is recorded when a second person approves it.
        m = FamilyMembership.objects.create(family_group=fg, person=person, requested_by=account, needs_confirmation=True,
                                            status=FamilyMembership.MembershipStatus.PENDING,
                                            notes=f"Imported from {imp.file_name or 'GEDCOM'}")
        s._event(m, account, "imported", to_status=m.status, reason=f"GEDCOM import {imp.id}")
        by_xref[x] = person
        created += 1
    rels = 0
    source = f"GEDCOM import: {imp.file_name or imp.id}"

    def add(a, b, rtype):
        nonlocal rels
        if not a or not b or a.id == b.id:
            return
        sym = rtype in s.SYMMETRIC
        q = FamilyRelationship.objects.filter(family_group=fg, relationship_type=rtype, is_archived=False, superseded_by__isnull=True)
        if q.filter(from_person=a, to_person=b).exists() or (sym and q.filter(from_person=b, to_person=a).exists()):
            return
        if rtype in s.kinship.COUPLES and FamilyRelationship.objects.filter(
                family_group=fg, relationship_type__in=s.kinship.COUPLES, is_archived=False, superseded_by__isnull=True,
                from_person__in=[a, b], to_person__in=[a, b]).exclude(verification_status="rejected").exists():
            return  # how this couple stands is already recorded here, which wins over the file
        r = FamilyRelationship.objects.create(family_group=fg, from_person=a, to_person=b, relationship_type=rtype,
                                              source_notes=source, recorded_by=account)
        s._history("relationship", r, account, "", "reported", source)
        rels += 1

    for f in imp.parsed.get("families", {}).values():
        h, w = by_xref.get(f["husb"]), by_xref.get(f["wife"])
        stat = f.get("stat") or ""
        if stat != STATS["parents"].lower():
            unmarried = stat == STATS["partner"].lower()
            add(h, w, ("former_" if f["div"] else "") + ("partner" if unmarried else "spouse"))
        for c in f["chil"]:
            child = by_xref.get(c)
            add(h, child, "biological_parent")
            add(w, child, "biological_parent")
    imp.status, imp.applied_at = GedcomImport.Status.APPLIED, timezone.now()
    imp.result = {"created": created, "linked": linked, "relationships": rels}
    imp.save()
    from .confirmations import ask_family_about_many

    ask_family_about_many(fg, account, created)
    s._audit(account, fg, "gedcom.imported", f"GEDCOM import applied: {created} new, {linked} matched, {rels} relationships",
             "GedcomImport", imp.id)
    return imp
