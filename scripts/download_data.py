"""Step 1 · Download the MITMA, INE and BOE source files into data/raw.

    python scripts/download_data.py [start] [end] [--allow-missing-days]

Files already on disk are skipped, so the step can be repeated.
"""

import csv
import shutil
import urllib.error
import urllib.request
from html.parser import HTMLParser
from urllib.parse import quote

from common import (BOE_HOLIDAYS, DATASETS, INE_ADRH, INE_DIRCE, INE_PROVINCES, LEVELS, RAW, SHAPE_EXTENSIONS,
                    ZONE_MAPPING, days, mobility_file, window_arguments, zone_names_file, zone_shape_file)


MITMA = "https://movilidad-opendata.mitma.es/"
INE = "https://www.ine.es/jaxiT3/files/t/es/csv_bdsc/"
BOE = "https://www.boe.es/diario_boe/xml.php?id=BOE-A-2022-16755"
INE_PROVINCES_PAGE = "https://www.ine.es/daco/daco42/codmun/cod_ccaa_provincia.htm"


def download(path, url=None, allow_missing=False):
    """Download one file to data/raw/<path>. MITMA files take their URL from the path."""
    target = RAW / path
    if target.exists():
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    url = url or MITMA + quote(path.removeprefix("mitma/"))
    try:
        response = urllib.request.urlopen(url, timeout=120)
    except urllib.error.HTTPError as error:
        # MITMA did not publish some days of 2023 (e.g. 26 October).
        if allow_missing and error.code in (404, 410):
            print("MISSING", path, error.code)
            return
        raise SystemExit(f"HTTP {error.code} downloading {path}")
    # Write to a .part file and rename it only when complete, so an interrupted
    # download is not mistaken for a finished one next time.
    # response.length counts down while reading, so keep the announced size first.
    partial = target.with_name(target.name + ".part")
    expected = response.length
    with response, partial.open("wb") as output:
        shutil.copyfileobj(response, output)
        if expected is not None and output.tell() != expected:
            raise SystemExit(f"Incomplete download for {path}")
    partial.replace(target)
    print("ok", path)


class ProvinceTable(HTMLParser):
    """Collect the rows (CODAUTO, community, CPRO, province) of the INE HTML table."""

    def __init__(self):
        super().__init__()
        self.rows, self.row, self.cell = [], None, None

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self.row = []
        elif tag in ("td", "th") and self.row is not None:
            self.cell = []

    def handle_data(self, data):
        if self.cell is not None:
            self.cell.append(data)

    def handle_endtag(self, tag):
        if tag in ("td", "th") and self.cell is not None:
            self.row.append(" ".join("".join(self.cell).split()))
            self.cell = None
        elif tag == "tr" and self.row is not None:
            if len(self.row) == 4 and self.row[0].isdigit() and self.row[2].isdigit():
                self.rows.append(self.row)
            self.row = None


def download_provinces():
    """The province → community list is only an HTML page, so it is saved as a CSV."""
    target = RAW / INE_PROVINCES
    if target.exists():
        return
    with urllib.request.urlopen(INE_PROVINCES_PAGE, timeout=120) as response:
        html = response.read().decode(response.headers.get_content_charset() or "iso-8859-15")
    table = ProvinceTable()
    table.feed(html)
    rows = table.rows
    if len(rows) != 52 or len({row[0] for row in rows}) != 19:
        raise SystemExit("The INE page did not contain 52 provinces in 19 communities and cities")
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", encoding="utf-8", newline="") as output:
        writer = csv.writer(output, delimiter=";", lineterminator="\n")
        writer.writerow(("CODAUTO", "Comunidad Autónoma", "CPRO", "Provincia"))
        writer.writerows(rows)
    print("ok", INE_PROVINCES)


def main():
    args = window_arguments(__doc__, ("--allow-missing-days", "Continue when a daily file returns HTTP 404 or 410"))

    # MITMA zoning: INE <-> MITMA relation, names, polygons and centroids at the three levels.
    download(ZONE_MAPPING)
    download("mitma/LEEME_Especificaciones_indicadores_OpenDataMovilidad.xlsx", allow_missing=True)  # column dictionary
    for level in LEVELS:
        download(zone_names_file(level))
        for extension in SHAPE_EXTENSIONS:
            download(zone_shape_file(level, extension))
            download(zone_shape_file(level, extension, centroid=True))

    # 2023 holidays (BOE) and INE tables (all published years).
    download(BOE_HOLIDAYS, BOE)
    for table, path in INE_ADRH.items():
        download(path, f"{INE}{table}.csv")
    download(INE_DIRCE, f"{INE}4721.csv")
    download_provinces()

    # Daily trips and overnight stays, district files only.
    for day in days(args.start, args.end):
        for dataset in DATASETS:
            download(mobility_file(dataset, day), allow_missing=args.allow_missing_days)


if __name__ == "__main__":
    main()
