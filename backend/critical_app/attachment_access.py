"""Reviewed public GeM download shapes and passive Word document extraction."""

from io import BytesIO
from pathlib import PurePosixPath
import re
from urllib.parse import urlsplit
from zipfile import ZipFile

from defusedxml.ElementTree import fromstring

from critical_app.document_extract import (
    MAX_COLUMNS, MAX_ROWS, MAX_TEXT, allocation_table, extract_sections, geometry_delivery,
    normalized_cell, purchase_table,
)


DOWNLOAD = re.compile(
    r"fileDownloadPath=SLA_UPLOAD_PATH/20[0-9]{2}/(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)/"
    r"(GEM_[0-9]{4}_B_[1-9][0-9]{0,17})/(?:CLM[0-9]{4}|CL10360)/"
    r"[A-Za-z0-9_-][A-Za-z0-9._@-]{0,228}\.(pdf|docx)"
)
WORD = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
DOCUMENT_XML_LIMIT = 4 * 1024 * 1024


def reviewed_buyer_file(value):
    url = urlsplit(value)
    if (url.scheme, url.netloc, url.path) != ("https", "fulfilment.gem.gov.in", "/contract/slafds") or url.fragment:
        return None
    match = DOWNLOAD.fullmatch(url.query)
    return (match[1].replace("_", "/"), match[2]) if match else None


def docx_findings(blob):
    with ZipFile(BytesIO(blob)) as archive:
        entries = archive.infolist()
        names = [entry.filename for entry in entries]
        if len(names) > 500 or len(set(names)) != len(names) or any(
            "\\" in name or PurePosixPath(name).is_absolute() or ".." in PurePosixPath(name).parts
            for name in names
        ):
            raise ValueError("The Word archive has an unexpected layout.")
        if any(name.casefold().endswith("vbaproject.bin") for name in names):
            raise ValueError("The Word document contains a macro project.")
        main = archive.getinfo("word/document.xml")
        if main.file_size > DOCUMENT_XML_LIMIT or main.flag_bits & 1:
            raise ValueError("The Word document body is encrypted or exceeds the extraction limit.")
        with archive.open(main) as entry:
            contents = entry.read(DOCUMENT_XML_LIMIT + 1)
        if len(contents) > DOCUMENT_XML_LIMIT:
            raise ValueError("The Word document text exceeds the extraction limit.")
    root = fromstring(contents)
    if root.tag != WORD + "document":
        raise ValueError("The file does not have a recognized Word document body.")
    paragraphs = ["".join(part.text or "" for part in paragraph.iter(WORD + "t"))
                  for paragraph in root.iter(WORD + "p")]
    value = "\n".join(paragraphs)
    notes = ["Text review was capped at the extraction limit."] if len(value) > MAX_TEXT else []
    if not value.strip():
        notes.append("No readable notice text in the Word document body.")
    fields, destinations = [], []
    if len(value) <= MAX_TEXT:
        for number, table in enumerate(root.iter(WORD + "tbl"), 1):
            if number > 100 or len(table.findall(WORD + "tr")) > MAX_ROWS:
                notes.append("Word table review was capped at the extraction limit.")
                break
            rows = []
            for tr in table.findall(WORD + "tr"):
                cells = tr.findall(WORD + "tc")
                if len(cells) > MAX_COLUMNS:
                    notes.append("Word table review was capped at the column limit.")
                    rows = []
                    break
                rows.append([normalized_cell(" ".join(
                    "".join(part.text or "" for part in paragraph.iter(WORD + "t"))
                    for paragraph in cell.findall(WORD + "p"))) for cell in cells])
            where = f"Word table {number}"
            fields.extend(purchase_table(rows, where))
            fields.extend(allocation_table(rows, where))
            destinations.extend(geometry_delivery(rows, where))
    return extract_sections([("Word document body", value[:MAX_TEXT])], notes,
                            layout_fields={"Word document body": fields}, layout_destinations=destinations)
