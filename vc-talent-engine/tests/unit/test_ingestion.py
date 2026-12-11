from datetime import UTC, datetime, timedelta
from hashlib import sha256
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

import pytest

from ingestion.grant_gate import ProcessingGrant
from ingestion.parser import ParseError, RecordMapping, _isolated_command, parse_document
from ingestion.segment import segment_evidence

NOW = datetime(2026, 12, 11, tzinfo=UTC)


def grant(*, end=NOW + timedelta(days=1), revoked_at=None, operations=frozenset({"parse"})):
    return ProcessingGrant(
        "src-1",
        "matching",
        operations,
        "approved-test",
        "reviewer-1",
        NOW - timedelta(days=1),
        end,
        NOW + timedelta(days=1),
        1,
        revoked_at,
    )


def parse(path, *, authorization=None, mapping=None):
    return parse_document(
        path,
        source_record_id="src-1",
        grant=authorization,
        purpose="matching",
        now=NOW,
        mapping=mapping,
    )


@pytest.fixture
def sandbox():
    try:
        _isolated_command()
    except ParseError as exc:
        pytest.skip(str(exc))


def test_grant_is_checked_before_path_or_parser_access(monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail("unauthorized parser or filesystem access")

    monkeypatch.setattr("ingestion.parser.os.open", unexpected)
    monkeypatch.setattr("ingestion.parser._isolated_command", unexpected)
    for auth in (None, grant(end=NOW), grant(revoked_at=NOW), grant(operations=frozenset())):
        with pytest.raises(PermissionError, match="GRANT_REQUIRED"):
            parse(Path("does-not-exist.pdf"), authorization=auth)


def test_bom_quoted_csv_preserves_evidence_offsets_and_drops_contacts(tmp_path, sandbox):
    path = tmp_path / "record.csv"
    data = 'source,note,date,url\r\nX,"경력\r\n   운영   자동화, 배포\r\n이메일: example@example.test",2026-01-01,https://example.test\r\n'
    path.write_bytes(data.encode("utf-8-sig"))
    doc = parse(
        path,
        authorization=grant(),
        mapping=RecordMapping("source", "X", ("note",), ("date",), ("url",)),
    )
    assert doc.content_hash == sha256(path.read_bytes()).hexdigest()
    heading, experience = segment_evidence(doc, "v1")
    assert heading.section_id == experience.section_id
    assert experience.source_record_id == "src-1"
    assert experience.canonical_text == "운영 자동화, 배포"
    assert doc.blocks[0].text[experience.raw_start : experience.raw_end] == "운영   자동화, 배포"
    space = experience.source_map[2]
    assert doc.blocks[0].text[slice(*space)] == "   "


def test_input_from_another_source_identity_is_rejected(tmp_path, sandbox):
    path = tmp_path / "record.json"
    path.write_text('[{"id":"X","summary":"Career"},{"id":"Y","summary":"Career"}]')
    with pytest.raises(ParseError, match="SOURCE_IDENTITY_MISMATCH"):
        parse(path, authorization=grant(), mapping=RecordMapping("id", "X", ("summary",)))


def test_duplicate_json_fields_and_source_symlink_are_rejected(tmp_path, sandbox):
    path = tmp_path / "record.json"
    path.write_text('{"id":"X","id":"Y","summary":"Career"}')
    mapping = RecordMapping("id", "X", ("summary",))
    with pytest.raises(ParseError, match="DUPLICATE_FIELD"):
        parse(path, authorization=grant(), mapping=mapping)
    link = tmp_path / "link.json"
    link.symlink_to(path)
    with pytest.raises(ParseError, match="FILE_READ_FAILED"):
        parse(link, authorization=grant(), mapping=mapping)


def test_pdf_retains_page_context_and_flags_sparse_page(tmp_path, sandbox):
    import pymupdf

    path = tmp_path / "record.pdf"
    with pymupdf.open() as pdf:
        page = pdf.new_page()
        page.insert_text((72, 80), "Production Kubernetes rollout and monitoring")
        pdf.new_page()
        pdf.save(path)

    doc = parse(path, authorization=grant())
    assert "PDF_LOW_TEXT" in doc.quality_flags
    assert [(block.page, block.number) for block in doc.blocks] == [(1, 0)]


def test_docx_tables_and_active_content(tmp_path, sandbox):
    from docx import Document
    from docx.opc.constants import RELATIONSHIP_TYPE

    path = tmp_path / "record.docx"
    doc = Document()
    doc.add_paragraph("Projects")
    doc.add_table(rows=1, cols=2).rows[0].cells[1].text = "Release automation"
    doc.sections[0].header.paragraphs[0].text = "Synthetic header"
    doc.part.relate_to(
        "https://example.test/synthetic",
        RELATIONSHIP_TYPE.HYPERLINK,
        is_external=True,
    )
    doc.save(path)
    result = parse(path, authorization=grant())
    assert set(result.quality_flags) >= {"DOCX_HEADER_FOOTER", "DOCX_EXTERNAL_REFERENCE"}
    assert ["Projects", " | Release automation"] == [block.text for block in result.blocks]

    with ZipFile(path, "a", compression=ZIP_DEFLATED) as archive:
        archive.writestr("word/vbaProject.bin", b"synthetic non-executable bytes")
    with pytest.raises(ParseError, match="DOCX_ACTIVE_CONTENT"):
        parse(path, authorization=grant())


def test_oversize_file_and_archive_are_rejected(tmp_path, sandbox):
    path = tmp_path / "record.docx"
    with (
        ZipFile(path, "w", compression=ZIP_DEFLATED) as archive,
        archive.open("word/document.xml", "w") as entry,
    ):
        zero_block = bytes(1024**2)
        for _ in range(101):
            entry.write(zero_block)
    with pytest.raises(ParseError, match="ARCHIVE_LIMIT"):
        parse(path, authorization=grant())
    with path.open("wb") as target:
        target.truncate(20 * 1024**2 + 1)
    with pytest.raises(ParseError, match="FILE_LIMIT"):
        parse(path, authorization=grant())


def test_sandbox_denies_unapproved_files_and_network(tmp_path, sandbox):
    import socket

    from ingestion.parser import _run_isolated

    canary = tmp_path / "synthetic-canary.txt"
    canary.write_text("SYNTHETIC")
    forbidden_write = tmp_path / "synthetic-unauthorized-write.txt"
    probe = """
import errno
import pathlib
import socket
import sys

def denied(operation):
    try:
        operation()
    except OSError as exc:
        if exc.errno in {errno.EACCES, errno.EPERM, errno.ENOENT, errno.EROFS,
                         errno.ECONNREFUSED, errno.ENETUNREACH}:
            return
        raise
    raise RuntimeError("sandbox permission was not denied")

denied(lambda: pathlib.Path(sys.argv[1]).read_bytes())
denied(lambda: pathlib.Path(sys.argv[2]).write_text("SYNTHETIC"))
denied(lambda: socket.create_connection(("127.0.0.1", int(sys.argv[3])), timeout=0.5))
print("PASS")
"""
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        port = listener.getsockname()[1]
        command = [
            *_isolated_command()[:-1],
            "-c",
            probe,
            str(canary),
            str(forbidden_write),
            str(port),
        ]
        assert _run_isolated(command, b"").strip() == b"PASS"
    assert not forbidden_write.exists()
