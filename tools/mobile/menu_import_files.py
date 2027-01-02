"""R87: the files the restaurant app's menu import flows choose (apps/partner/.maestro/r87/menu-import.yaml).

    python tools/mobile/menu_import_files.py <us|in> <folder>

Writes r87-<market>.csv (two new dishes), r87-<market>.xlsx (the same, one price changed) and r87-<market>-bad.csv
(two rows with errors). Dish names carry a tag of the time, so each try starts from dishes the menu doesn't have.
"""
import csv
import os
import sys
import time
import zipfile
from xml.sax.saxutils import escape

HEADER = ["category", "dish", "description", "price", "calories", "veg", "vegan", "spice", "allergens", "available",
          "prep_minutes", "option_group", "option_required", "option_min", "option_max", "option_name", "option_price"]


def rows(market: str, tag: str) -> list[list[str]]:
    big = market == "in"
    cat, lemon, curd = f"Imported {tag}", f"Lemon Rice {tag}", f"Curd Rice {tag}"
    return [
        HEADER,
        [cat, lemon, "Rice with lemon and peanuts", "180" if big else "9", "410", "yes", "yes", "1", "peanuts", "yes",
         "10", "", "", "", "", "", ""],
        [cat, curd, "Cool curd rice", "160" if big else "8", "380", "yes", "no", "0", "milk", "yes", "10", "Size", "yes",
         "1", "1", "Regular", "0"],
        [cat, curd, "", "", "", "", "", "", "", "", "", "Size", "yes", "1", "1", "Large", "40" if big else "2"],
    ]


def write_csv(path: str, data: list[list[str]]) -> None:
    with open(path, "w", newline="", encoding="utf-8") as f:
        csv.writer(f).writerows(data)


def write_xlsx(path: str, data: list[list[str]]) -> None:
    """The smallest .xlsx the server reads (stdlib only: the runner has no openpyxl)."""
    sheet = "".join(
        "<row>" + "".join(f'<c t="inlineStr"><is><t>{escape(v)}</t></is></c>' for v in row) + "</row>" for row in data)
    ns = "http://schemas.openxmlformats.org"
    kind = "application/vnd.openxmlformats-officedocument.spreadsheetml"
    parts = {
        "[Content_Types].xml": f'<Types xmlns="{ns}/package/2006/content-types">'
        f'<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        f'<Override PartName="/xl/workbook.xml" ContentType="{kind}.sheet.main+xml"/>'
        f'<Override PartName="/xl/worksheets/sheet1.xml" ContentType="{kind}.worksheet+xml"/></Types>',
        "_rels/.rels": f'<Relationships xmlns="{ns}/package/2006/relationships"><Relationship Id="rId1" '
        f'Type="{ns}/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>',
        "xl/workbook.xml": f'<workbook xmlns="{ns}/spreadsheetml/2006/main" xmlns:r="{ns}/officeDocument/2006/relationships">'
        '<sheets><sheet name="Menu" sheetId="1" r:id="rId1"/></sheets></workbook>',
        "xl/_rels/workbook.xml.rels": f'<Relationships xmlns="{ns}/package/2006/relationships"><Relationship Id="rId1" '
        f'Type="{ns}/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/></Relationships>',
        "xl/worksheets/sheet1.xml": f'<worksheet xmlns="{ns}/spreadsheetml/2006/main"><sheetData>{sheet}</sheetData></worksheet>',
    }
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, body in parts.items():
            z.writestr(name, body)


def main() -> None:
    market, folder = sys.argv[1], sys.argv[2]
    tag = str(int(time.time()) % 100000)
    os.makedirs(folder, exist_ok=True)
    good = rows(market, tag)
    write_csv(os.path.join(folder, f"r87-{market}.csv"), good)
    changed = [r[:] for r in good]
    changed[1][3] = "190" if market == "in" else "10"
    write_xlsx(os.path.join(folder, f"r87-{market}.xlsx"), changed)
    bad = [HEADER, good[1][:], good[2][:11] + [""] * 6]
    bad[1][1], bad[1][3] = f"Tamarind Rice {tag}", "abc"
    bad[2][1], bad[2][7] = f"Tomato Rice {tag}", "9"
    write_csv(os.path.join(folder, f"r87-{market}-bad.csv"), bad)


if __name__ == "__main__":
    main()
