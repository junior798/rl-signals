"""Federal corporations register (Corporations Canada open data).

Builds a compact, pipe-delimited copy of the active CBCA register so Supabase can pull it
and match it against companies it already knows. Nothing here creates leads on its own:
the file only fills in incorporation dates and lets Supabase notice when a company it is
already tracking turns two years old.

Output: output/fedcorp.psv with one line per corporation:
    name_key|corporate_name|incorporated|province|city|corporation_number|business_number

The file is published as a GitHub release asset (tag "fedcorp") rather than committed,
because it changes daily and is about 15 MB.
"""
from __future__ import annotations

import io
import re
import sys
from pathlib import Path

import pandas as pd
import requests

URL = "https://d4bf66bykfyaf.cloudfront.net/corporations-active-cbca-en.csv"
SUFFIX = re.compile(r"\b(inc|incorporated|ltd|limited|ltee|corp|corporation|co|company|llc|lp|llp|enr|ulc)\b")
NUMBERED = re.compile(r"^\s*\d{4,}\s*(-\s*\d+\s*)?(canada|can)?\b", re.I)


def name_key(name: str) -> str:
    """Same rule as Supabase signal_name_key() so the two sides match exactly."""
    n = str(name or "").lower()
    n = re.sub(r"\([^)]*\)", " ", n)
    n = re.sub(r"^\s*the\s+", " ", n)
    n = SUFFIX.sub(" ", n)
    return re.sub(r"[^a-z0-9]", "", n)


def build(out_path: Path) -> int:
    r = requests.get(URL, timeout=600)
    r.raise_for_status()
    d = pd.read_csv(io.BytesIO(r.content), dtype=str, encoding="utf-8-sig")
    d = d[d["Country"].fillna("CA") == "CA"]
    d = d[~d["Province/territory"].fillna("").isin(["QC"])]
    name = d["Corporate name - form 1"].fillna("")
    d = d[~name.str.match(NUMBERED)]
    d = d.assign(k=d["Corporate name - form 1"].fillna("").map(name_key))
    d = d[d.k.str.len() >= 4]
    # a key that belongs to more than one corporation cannot be matched safely, so drop all of them
    d = d[~d.k.duplicated(keep=False)]
    inc = pd.to_datetime(d["Anniversary date"], errors="coerce").dt.strftime("%Y-%m-%d").fillna("")
    out = pd.DataFrame({
        "k": d.k,
        "name": d["Corporate name - form 1"].fillna("").str.replace("|", " ", regex=False).str.slice(0, 120),
        "inc": inc,
        "prov": d["Province/territory"].fillna(""),
        "city": d["City/town"].fillna("").str.replace("|", " ", regex=False).str.slice(0, 60),
        "corp_no": d["Corporation number"].fillna(""),
        "bn": d["Business number (BN)"].fillna(""),
    })
    out = out[out.inc != ""]
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out.to_csv(out_path, sep="|", index=False, header=False)
    return len(out)


if __name__ == "__main__":
    target = Path(sys.argv[1] if len(sys.argv) > 1 else "output/fedcorp.psv")
    n = build(target)
    print(f"fedcorp: {n} corporations written to {target}", flush=True)
