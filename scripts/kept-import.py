#!/usr/bin/env python3
"""Convert a Kept CSV export into a label-maker list, skipping bits already imported.

    python3 scripts/kept-import.py [CSV]            # new bits only -> stdout file + clipboard
    python3 scripts/kept-import.py --all            # re-emit every bit ever imported/in the CSV
    python3 scripts/kept-import.py --codes A,B      # re-emit specific codes (from record or CSV)
    python3 scripts/kept-import.py --dry-run        # show what would happen, record nothing

The converted bits are recorded in data/kept-imported.json (git-ignored: it is your inventory),
so they can be printed again. Paste the output into the app's "Import" box (it replaces the list).
Stdlib only. The app's own code is untouched.
"""
import argparse, csv, json, re, shutil, subprocess, sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RECORD = ROOT / "data" / "kept-imported.json"
OUT = ROOT / "data" / "kept-import.json"
DEFAULT_CSV = Path.home() / "Downloads" / "router-bit-drawer-all-fields.csv"
DEFAULT_PREFIX = "https://kept.local.bricklabs.co.in/t/"

# Kept "Bit Type" -> (app type id, key kind). Add rows here when a new type shows up.
TYPEMAP = {
    "Chamfer": ("CHM", "ang"), "Compression": ("CMP", "dia"), "Cove": ("COV", "rad"),
    "Dovetail": ("DT", "ang"), "Spiral flush trim · comp.": ("SFTC", "dia"),
    "Flush trim": ("FT", "dia"), "Other": ("OTH", "dia"), "Rabbeting": ("RAB", "dia"),
    "Ogee": ("OG", "rad"), "Roundover": ("RO", "rad"), "Slot cutter": ("SLT", "dia"),
    "Straight": ("STR", "dia"), "Spiral upcut": ("SPU", "dia"),
    "Edge Profile": ("EDG", "dia"), "Joinery": ("JNT", "dia"),
}

def inch(v):
    v = v.strip()
    return v + '"' if v and re.fullmatch(r"[\d\-/ ]+", v) else v

def convert(r, prefix, warn):
    g = lambda k: (r.get(k) or "").strip()
    code = g("Code")
    if g("Bit Type") not in TYPEMAP:
        warn.append(f"{code}: unknown Bit Type {g('Bit Type')!r} — skipped (add it to TYPEMAP)")
        return None
    t, kind = TYPEMAP[g("Bit Type")]
    key, dia = g("Key Size"), g("Diameter")
    if kind == "dia":                       # the app shows Ø key = cutter diameter
        if key != dia:
            warn.append(f"{code} {g('Name')}: Kept key {key} != Ø {dia}; label shows Ø{dia}")
        key = dia
    if t == "CHM" and "°" not in key:       # chamfer key must be an angle
        a = re.search(r"(\d+)\s*(°|deg)", g("Name") + " " + g("Notes"), re.I)
        warn.append(f"{code}: chamfer key {key!r} is not an angle -> {a.group(1) + '°' if a else '?'}")
        if a:
            key = a.group(1) + "°"
    return dict(id=code, type=t, sh=g("Shank"), kind=kind, key=inch(key), dia=inch(dia),
                cl=inch(g("Cut Length")), ol=inch(g("Overall Length")), brand=g("Brand"),
                model=g("Model") or g("Serial"), qr=prefix + code, qrManual=True)

def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("csv", nargs="?", default=str(DEFAULT_CSV))
    ap.add_argument("--prefix", default=DEFAULT_PREFIX, help="Kept link prefix (default %(default)s)")
    ap.add_argument("--all", action="store_true", help="emit everything, not just new bits")
    ap.add_argument("--codes", help="comma-separated codes to emit again")
    ap.add_argument("--dry-run", action="store_true", help="don't write the record or the output file")
    ap.add_argument("--no-clip", action="store_true", help="don't copy to the clipboard")
    a = ap.parse_args()

    record = json.loads(RECORD.read_text()) if RECORD.exists() else {}
    warn, converted = [], {}
    with open(a.csv, encoding="utf-8-sig", newline="") as f:
        for r in csv.DictReader(f):
            if (r.get("Code") or "").strip():
                b = convert(r, a.prefix, warn)
                if b:
                    converted[b["id"]] = b

    wanted = {c.strip() for c in a.codes.split(",")} if a.codes else None
    out, new, changed = [], [], []
    for code, b in converted.items():
        old = record.get(code)
        if old is None:
            new.append(code)
        elif old["bit"] != b:
            changed.append(code)
        if wanted is not None:
            if code in wanted:
                out.append(b)
        elif a.all or old is None:
            out.append(b)
    if a.all:   # also include previously recorded bits that vanished from the CSV
        out += [v["bit"] for c, v in record.items() if c not in converted]
    if wanted:
        missing = wanted - {b["id"] for b in out} - set(record)
        for c in sorted(wanted & set(record) - {b["id"] for b in out}):
            out.append(record[c]["bit"])      # in the record but no longer in the CSV
        if missing:
            warn.append("not found anywhere: " + ", ".join(sorted(missing)))

    print(f"{len(converted)} bits in CSV · {len(new)} new · {len(record)} already recorded · {len(out)} to print")
    if changed:
        print("changed in Kept since last import (NOT re-emitted unless --all/--codes; record keeps the old version):\n  "
              + ", ".join(changed))
    for w in warn:
        print("  ! " + w)
    if not out:
        print("Nothing to print.")
        return
    if a.dry_run:
        print("dry run: " + ", ".join(b["id"] for b in out))
        return

    OUT.parent.mkdir(exist_ok=True)
    payload = json.dumps(out, ensure_ascii=False, separators=(",", ":"))
    OUT.write_text(payload)
    today = date.today().isoformat()
    for b in out:
        record[b["id"]] = {"bit": converted.get(b["id"], b), "imported": record.get(b["id"], {}).get("imported", today),
                           "last_emitted": today}
    RECORD.write_text(json.dumps(record, ensure_ascii=False, indent=1, sort_keys=True))
    print(f"wrote {OUT.relative_to(ROOT)} and updated {RECORD.relative_to(ROOT)}")
    if not a.no_clip and shutil.which("pbcopy"):
        subprocess.run(["pbcopy"], input=payload.encode())
        print("copied to clipboard — paste into the app's Import box")

if __name__ == "__main__":
    main()
