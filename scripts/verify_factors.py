"""Verifie que chaque facteur d'emission de emission_factors.xml correspond a la cellule citee du fichier source.

Usage : python scripts/verify_factors.py [chemin_du_xlsx]
Sans argument, utilise data/sources/ghg-conversion-factors-2026-full-set.xlsx.
Code de sortie 0 si tout correspond, 1 sinon.
"""
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import openpyxl

ROOT = Path(__file__).resolve().parent.parent
XML = ROOT / "addons" / "ecosymbio_ai" / "data" / "emission_factors.xml"
DEFAULT = ROOT / "data" / "sources" / "ghg-conversion-factors-2026-full-set.xlsx"


def main():
    xlsx = Path(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT
    wb = openpyxl.load_workbook(xlsx, read_only=True, data_only=True)
    ok = True
    for rec in ET.parse(XML).getroot().iter("record"):
        if rec.get("model") != "ecosymbio.emission.factor":
            continue
        fields = {f.get("name"): (f.text or "") for f in rec.findall("field")}
        match = re.search(r"feuille « (.+?) », cellule ([A-Z]+)(\d+)", fields["source"])
        if not match:
            print("SANS CELLULE :", rec.get("id"))
            ok = False
            continue
        sheet, col, row = match.group(1), match.group(2), int(match.group(3))
        value = float(wb[sheet][f"{col}{row}"].value)
        if sheet == "Material use":
            value /= 1000.0  # la source est en kg CO2e par tonne
        typical = float(fields["typical"])
        good = abs(value - typical) <= 1e-9 + 1e-9 * abs(value)
        label = wb[sheet][f"B{row}"].value or wb[sheet][f"A{row}"].value
        print("%-26s %-5s %-36s source=%-11.8g module=%-11.8g %s" % (
            rec.get("id"), f"{col}{row}", str(label)[:36], value, typical, "OK" if good else "ECART"))
        ok &= good
    print("\nTOUS LES FACTEURS CORRESPONDENT A LA SOURCE" if ok else "\nECARTS DETECTES")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
