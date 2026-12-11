"""Build redacted evidence while preserving source-local coordinates."""

import re
from collections.abc import Iterable
from dataclasses import dataclass
from uuid import NAMESPACE_URL, UUID, uuid5

from ingestion.parser import ParsedDocument

SEGMENT_VERSION = "1"

_PRIVATE_LABEL = re.compile(
    r"^\s*(?:name|full name|e-?mail|phone|mobile|address|date of birth|birthdate|dob|"
    r"gender|sex|nationality|religion|marital status|photo|"
    r"이름|성명|연락처|전화번호|휴대전화|휴대폰|이메일|주소|생년월일|출생일|성별|국적|종교|혼인|사진)"
    r"\s*[:：]",
    re.IGNORECASE,
)
_PRIVATE_INLINE = re.compile(
    r"[\w.+-]+@[\w.-]+\.[\w-]+|"
    r"https?://[^\s<>]+|"
    r"(?<!\d)(?:\+\d{1,3}[ .-]?)?(?:\(\d{2,4}\)|\d{2,4})[ .-]\d{3,4}[ .-]\d{4}(?!\d)|"
    r"(?<!\d)01[016789]\d{7,8}(?!\d)|"
    r"(?<!\d)\d{6}-[1-8]\d{6}(?!\d)",
    re.IGNORECASE,
)
_HEADERS = {
    "career": "TIMELINE",
    "employment": "TIMELINE",
    "experience": "TIMELINE",
    "work experience": "TIMELINE",
    "professional experience": "TIMELINE",
    "경력": "TIMELINE",
    "경력 사항": "TIMELINE",
    "경력사항": "TIMELINE",
    "projects": "BULLET",
    "프로젝트": "BULLET",
    "skills": "SKILL",
    "기술": "SKILL",
    "기술 스택": "SKILL",
    "education": "EDU",
    "학력": "EDU",
}
_DATE_PAIR = re.compile(
    r"(?:19|20)\d{2}.*(?:[~–—〜]|\s-\s|\bto\b).*"
    r"(?:(?:19|20)\d{2}|present|current|현재)",
    re.IGNORECASE,
)
_NONSPACE = re.compile(r"\S+")


@dataclass(frozen=True, slots=True)
class EvidenceSegment:
    id: UUID
    local_id: str
    profile_version_id: str
    source_record_id: str
    grant_version: int
    kind: str
    page: int | None
    block: int
    raw_start: int
    raw_end: int
    canonical_text: str
    section_id: str
    seq_no: int
    source_map: tuple[tuple[int, int], ...]


def _redact_and_map(
    line: str,
    offset: int,
    inline_patterns: tuple[re.Pattern[str], ...],
) -> tuple[str, tuple[tuple[int, int], ...]]:
    if _PRIVATE_LABEL.match(line):
        return "", ()

    matches = sorted(
        match.span() for pattern in inline_patterns for match in pattern.finditer(line)
    )
    redactions: list[tuple[int, int]] = []
    for start, end in matches:
        if redactions and start < redactions[-1][1]:
            previous = redactions.pop()
            redactions.append((previous[0], max(previous[1], end)))
        else:
            redactions.append((start, end))

    pieces = []
    positions: list[tuple[int, int]] = []
    cursor = 0
    for start, end in [*redactions, (len(line), len(line))]:
        for index in range(cursor, start):
            pieces.append(line[index])
            positions.append((offset + index, offset + index + 1))
        if start != end:
            marker = "[redacted]"
            pieces.extend(marker)
            positions.extend([(offset + start, offset + end)] * len(marker))
        cursor = end

    text = "".join(pieces)
    canonical = []
    map_entries: list[tuple[int, int]] = []
    last_end = None
    for match in _NONSPACE.finditer(text):
        if last_end is not None:
            canonical.append(" ")
            map_entries.append((positions[last_end][0], positions[match.start() - 1][1]))
        canonical.append(match.group())
        map_entries.extend(positions[match.start() : match.end()])
        last_end = match.end()

    value = "".join(canonical)
    return (value, tuple(map_entries)) if value.strip() != "[redacted]" else ("", ())


def segment_evidence(
    document: ParsedDocument,
    profile_version_id: str,
    *,
    approved_names: Iterable[str] = (),
    starting_seq: int = 1,
) -> tuple[EvidenceSegment, ...]:
    """Offsets address extracted Unicode text in the specified source block."""
    if starting_seq < 1 or not profile_version_id:
        raise ValueError("INVALID_EVIDENCE_SCOPE")

    patterns = [_PRIVATE_INLINE]
    for name in approved_names:
        if name.strip():
            patterns.append(re.compile(rf"(?<!\w){re.escape(name.strip())}(?!\w)", re.IGNORECASE))
    inline_patterns = tuple(patterns)
    segments = []
    section = f"{document.source_record_id}:s0"
    current_kind = "OTHER"
    for block in document.blocks:
        offset = 0
        for raw in block.text.splitlines(keepends=True):
            value, mapping = _redact_and_map(raw, offset, inline_patterns)
            offset += len(raw)
            if not value:
                continue
            seq = starting_seq + len(segments)
            header_kind = _HEADERS.get(value.strip("# :：").casefold())
            if header_kind is not None:
                section = f"{document.source_record_id}:s{seq}"
                current_kind = header_kind
            if _DATE_PAIR.search(value):
                kind = "TIMELINE"
            elif value.startswith(("-", "•", "*")):
                kind = "BULLET"
            else:
                kind = current_kind
            local_id = f"e{seq}"
            segments.append(
                EvidenceSegment(
                    uuid5(NAMESPACE_URL, f"vc-talent-engine:{profile_version_id}:{local_id}"),
                    local_id,
                    profile_version_id,
                    document.source_record_id,
                    document.grant_version,
                    kind,
                    block.page,
                    block.number,
                    mapping[0][0],
                    mapping[-1][1],
                    value,
                    section,
                    seq,
                    mapping,
                )
            )
    return tuple(segments)
