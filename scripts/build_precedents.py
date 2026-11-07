"""Extrait de la bibliotheque MAESTRI les echanges utilisables par le critere "Precedents reels".

Source : Evans, Benedetti, Holgado (2017), "Library of Industrial Symbiosis case studies and linked exchanges",
Apollo - University of Cambridge Repository, DOI 10.17863/CAM.12608, licence CC BY-SA 4.0.
Les donnees sont reprises telles quelles (seuls les codes sont normalises) ; aucune ligne n'est inventee.

Usage : python scripts/build_precedents.py [maestri_library.xlsx] [sortie.csv]
"""
import csv
import re
import sys
from pathlib import Path

import openpyxl

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "data" / "sources" / "maestri_library.xlsx"
OUT = ROOT / "addons" / "ecosymbio_ai" / "data" / "precedents.csv"
MISSING = {"", "nd", "na", "n/a", "none", "tbc", "-"}
FIELDS = ["exchange_ref", "case_ref", "case_label", "country", "donor_nace", "receiver_nace", "waste",
          "ewc", "hazardous", "final_use", "status"]


def clean(value):
    text = "" if value is None else str(value).strip()
    return "" if text.lower() in MISSING else text


def nace(value):
    """Code NACE Rev.2 sans point : 2 a 4 chiffres ('3511', '01'). Tout autre format est ecarte."""
    text = clean(value).replace(".", "")
    if re.fullmatch(r"\d{2,4}", text):
        return text
    return ""


def ewc_codes(value):
    """Un ou plusieurs codes EWC a 6 chiffres ('200108/200125') ; les valeurs mal formees sont ecartees."""
    return [c for c in re.findall(r"\d{6}", clean(value).replace(" ", ""))]


def load_cases(wb):
    cases = {}
    for row in wb["Library of Case Studies"].iter_rows(min_row=18, values_only=True):
        if not row[1]:
            continue
        authors, year = clean(row[4]), clean(row[5])
        cases[str(row[1]).strip()] = (f"{authors} ({year})".strip() if authors else f"cas {row[1]}", clean(row[8]))
    return cases


def main(src=SRC, out=OUT):
    wb = openpyxl.load_workbook(src, read_only=True, data_only=True)
    cases = load_cases(wb)
    rows, skipped = [], 0
    for r in wb["Exchanges Database"].iter_rows(min_row=22, values_only=True):
        ref = clean(r[1])
        if not ref:
            continue
        case = ref.split(",")[0].strip()
        label, country = cases.get(case, (f"cas {case}", ""))
        codes = ewc_codes(r[9])
        donor, recv = nace(r[4]), nace(r[7])
        if not (codes and donor and recv):
            skipped += 1
        rows.append({
            "exchange_ref": ref.replace(" ", ""), "case_ref": case, "case_label": label, "country": country,
            "donor_nace": donor, "receiver_nace": recv, "waste": clean(r[8]), "ewc": "/".join(codes),
            "hazardous": "1" if clean(r[12]).lower() == "yes" else "0", "final_use": clean(r[18]),
            "status": clean(r[21]),
        })
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    full = sum(1 for r in rows if r["ewc"] and r["donor_nace"] and r["receiver_nace"])
    print(f"{len(rows)} echanges, {len({r['case_ref'] for r in rows})} cas, "
          f"{full} avec EWC + NACE donneur + NACE receveur ({skipped} incomplets conserves).")


if __name__ == "__main__":
    main(*(Path(a) for a in sys.argv[1:3]))
