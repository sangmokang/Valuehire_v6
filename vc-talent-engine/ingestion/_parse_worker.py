"""Parser subprocess. Receives only a bounded source document on stdin."""

import csv
import io
import json
import re
import resource
import sys
from datetime import date
from pathlib import PurePosixPath
from urllib.parse import urlsplit
from zipfile import ZipFile

MAX_FILE = 20 * 1024**2
MAX_UNPACKED = 100 * 1024**2
MAX_TEXT = 4 * 1024**2
MAX_ROWS = 1000
MAX_FIELD = 64 * 1024
MAX_PAGES = 100
MAX_ZIP_ENTRIES = 1000
MAX_BLOCKS = 10_000


class Rejected(ValueError):
    """Worker error code."""


def _unique_fields(pairs):
    fields = {}
    for key, value in pairs:
        if key in fields:
            raise Rejected("DUPLICATE_FIELD")
        fields[key] = value
    return fields


def _record_blocks(kind, data, mapping):
    decoded = data.decode("utf-8-sig")
    if "\x00" in decoded:
        raise Rejected("INVALID_TEXT")

    if kind == ".csv":
        csv.field_size_limit(MAX_FIELD)
        reader = csv.DictReader(io.StringIO(decoded, newline=""), strict=True)
        if not reader.fieldnames or len(reader.fieldnames) != len(set(reader.fieldnames)):
            raise Rejected("INVALID_HEADER")
        rows = reader
    else:
        value = json.loads(decoded, object_pairs_hook=_unique_fields)
        rows = value if isinstance(value, list) else [value]

    identity = mapping["identity_field"]
    text_fields = mapping["text_fields"]
    date_fields = mapping["date_fields"]
    url_fields = mapping["url_fields"]
    mapped_fields = [identity, *text_fields, *date_fields, *url_fields]
    if not text_fields or any(not field for field in mapped_fields):
        raise Rejected("SOURCE_MAPPING_INVALID")
    if len(mapped_fields) != len(set(mapped_fields)) or not mapping["identity_value"]:
        raise Rejected("SOURCE_MAPPING_INVALID")

    blocks = []
    for row_number, row in enumerate(rows, 1):
        if row_number > MAX_ROWS:
            raise Rejected("ROW_LIMIT")
        if not isinstance(row, dict) or any(
            key is None or not isinstance(value, str) or "\x00" in value or len(value) > MAX_FIELD
            for key, value in row.items()
        ):
            raise Rejected("INVALID_FIELD")
        if any(field not in row for field in mapped_fields):
            raise Rejected("SOURCE_MAPPING_INVALID")
        if row[identity] != mapping["identity_value"]:
            raise Rejected("SOURCE_IDENTITY_MISMATCH")
        for field in date_fields:
            if row[field]:
                date.fromisoformat(row[field])
        for field in url_fields:
            url = row[field]
            if not url:
                continue
            parts = urlsplit(url)
            if (
                parts.scheme not in {"http", "https"}
                or not parts.hostname
                or parts.username
                or parts.password
                or any(character.isspace() for character in url)
            ):
                raise Rejected("INVALID_URL")
        for field in text_fields:
            if row[field].strip():
                blocks.append([None, len(blocks) + 1, row[field]])
                if len(blocks) > MAX_BLOCKS:
                    raise Rejected("BLOCK_LIMIT")
    return blocks, []


def _looks_columnar(page_width, coordinates):
    midpoint = page_width / 2
    left = [block for block in coordinates if block[2] <= midpoint]
    right = [block for block in coordinates if block[0] >= midpoint]
    return any(
        max(first[1], second[1]) < min(first[3], second[3]) for first in left for second in right
    )


def _pdf_blocks(data):
    import pymupdf

    blocks = []
    flags = set()
    with pymupdf.open(stream=data, filetype="pdf") as document:
        if document.needs_pass or (document.metadata or {}).get("encryption"):
            raise Rejected("PDF_ENCRYPTED")
        if document.page_count > MAX_PAGES:
            raise Rejected("PAGE_LIMIT")

        for page_number, page in enumerate(document, 1):
            # TEXTFLAGS_BLOCKS excludes image decoding. Sort by document coordinates.
            page_blocks = [
                block
                for block in page.get_text(
                    "blocks",
                    flags=pymupdf.TEXTFLAGS_BLOCKS & ~pymupdf.TEXT_PRESERVE_IMAGES,
                    sort=True,
                )
                if block[6] == 0 and block[4].strip()
            ]
            if len(blocks) + len(page_blocks) > MAX_BLOCKS:
                raise Rejected("BLOCK_LIMIT")
            if sum(len(block[4].strip()) for block in page_blocks) < 25:
                flags.add("PDF_LOW_TEXT")
            if _looks_columnar(page.rect.width, page_blocks):
                flags.add("PDF_COLUMNS")
            for block in page_blocks:
                blocks.append([page_number, block[5], block[4]])
    return blocks, sorted(flags)


def _inspect_docx(data):
    flags = set()
    with ZipFile(io.BytesIO(data)) as archive:
        entries = archive.infolist()
        if (
            len(entries) > MAX_ZIP_ENTRIES
            or sum(entry.file_size for entry in entries) > MAX_UNPACKED
        ):
            raise Rejected("ARCHIVE_LIMIT")
        names = set()
        for entry in entries:
            name = entry.filename
            path = PurePosixPath(name)
            if (
                path.is_absolute()
                or ".." in path.parts
                or "\\" in name
                or entry.flag_bits & 1
                or name in names
            ):
                raise Rejected("INVALID_ARCHIVE")
            names.add(name)
            lower_name = name.lower()
            if any(part in lower_name for part in ("vbaproject", "activex/", "embeddings/")):
                raise Rejected("DOCX_ACTIVE_CONTENT")
            if re.fullmatch(r"word/(?:header|footer)\d+\.xml", lower_name):
                flags.add("DOCX_HEADER_FOOTER")
            if name.endswith(".rels"):
                # Relationship entries are metadata. They are never fetched.
                from lxml import etree

                root = etree.fromstring(
                    archive.read(entry),
                    parser=etree.XMLParser(resolve_entities=False, no_network=True, load_dtd=False),
                )
                if any(node.get("TargetMode", "").lower() == "external" for node in root):
                    flags.add("DOCX_EXTERNAL_REFERENCE")
    return flags


def _docx_blocks(data):
    flags = _inspect_docx(data)
    from docx import Document
    from docx.table import Table
    from docx.text.paragraph import Paragraph

    document = Document(io.BytesIO(data))
    if document.element.xpath(".//w:txbxContent"):
        flags.add("DOCX_TEXTBOX")
    if document.element.xpath(
        ".//w:altChunk | .//w:sdt | .//w:footnoteReference | .//w:endnoteReference"
    ):
        flags.add("DOCX_ADDITIONAL_CONTENT")

    blocks = []
    for item in document.iter_inner_content():
        if isinstance(item, Paragraph):
            text = item.text
        elif isinstance(item, Table):
            if item._element.xpath(".//w:tbl"):
                flags.add("DOCX_NESTED_TABLE")
            text = "\n".join(" | ".join(cell.text for cell in row.cells) for row in item.rows)
        else:
            raise Rejected("DOCX_UNSUPPORTED_ELEMENT")
        if text.strip():
            blocks.append([None, len(blocks) + 1, text])
            if len(blocks) > MAX_BLOCKS:
                raise Rejected("BLOCK_LIMIT")
    return blocks, sorted(flags)


def _run():
    resource.setrlimit(resource.RLIMIT_CPU, (25, 25))
    if sys.platform == "linux":
        resource.setrlimit(resource.RLIMIT_AS, (1024**3, 1024**3))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    header = json.loads(sys.stdin.buffer.readline(16 * 1024 + 1))
    data = sys.stdin.buffer.read(MAX_FILE + 1)
    if len(data) > MAX_FILE:
        raise Rejected("FILE_LIMIT")
    kind = header["kind"]
    if kind == ".pdf":
        blocks, flags = _pdf_blocks(data)
    elif kind == ".docx":
        blocks, flags = _docx_blocks(data)
    elif kind in {".csv", ".json"}:
        blocks, flags = _record_blocks(kind, data, header["mapping"])
    else:
        raise Rejected("UNSUPPORTED_FORMAT")
    if sum(len(block[2]) for block in blocks) > MAX_TEXT:
        raise Rejected("TEXT_LIMIT")
    for _, _, text in blocks:
        if "\x00" in text or any(0xD800 <= ord(char) <= 0xDFFF for char in text):
            raise Rejected("INVALID_TEXT")
    if not blocks:
        flags = sorted(set(flags) | {"EMPTY_DOCUMENT"})
    return {"blocks": blocks, "flags": flags}


if __name__ == "__main__":
    try:
        response = _run()
    except Rejected as exc:
        response = {"error": str(exc)}
    except Exception:  # noqa: BLE001 - Never emit native-parser details across this boundary.
        response = {"error": "MALFORMED_DOCUMENT"}
    print(json.dumps(response, ensure_ascii=True))
