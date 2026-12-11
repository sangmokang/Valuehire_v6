"""Select bounded evidence with section context and explicit clipping."""

from collections import defaultdict
from collections.abc import Callable

from evaluation.evidence import MAX_SEGMENTS, EvidenceSegment, EvidenceSelection
from retrieval.hybrid import tokens


def select_segments(
    profile_version_id: str,
    segments: tuple[EvidenceSegment, ...],
    aliases_by_requirement: dict[str, frozenset[str]],
    semantic_ids_by_requirement: dict[str, tuple[str, ...]],
    fits_request: Callable[[EvidenceSelection], bool],
) -> EvidenceSelection:
    """Budget checks must count the rendered chat request, schema and reserved output."""
    by_section = defaultdict(list)
    for segment in sorted(segments, key=lambda item: (item.section_id, item.sequence)):
        by_section[segment.section_id].append(segment)

    by_id = {segment.id: segment for segment in segments}
    contexts = {}
    for siblings in by_section.values():
        for index, segment in enumerate(siblings):
            contexts[segment.id] = frozenset(
                [siblings[0].id, *(item.id for item in siblings[max(0, index - 1) : index + 2])]
            )

    selected: frozenset[str] = frozenset()
    incomplete = set(aliases_by_requirement) | set(semantic_ids_by_requirement)
    empty = EvidenceSelection(profile_version_id, segments, selected, frozenset(incomplete))
    if not fits_request(empty):
        raise ValueError("REQUIREMENTS_EXCEED_CONTEXT")
    for requirement in sorted(incomplete):
        aliases = aliases_by_requirement.get(requirement, frozenset())
        ids = [
            item.id for item in segments if item.kind == "TIMELINE" or aliases & tokens(item.text)
        ]
        ids.extend(semantic_ids_by_requirement.get(requirement, ()))
        if any(item not in by_id for item in ids):
            raise ValueError("INVALID_SELECTION_EVIDENCE")
        clipped = False
        for item in dict.fromkeys(ids):
            proposed = selected | contexts[item]
            if len(proposed) <= MAX_SEGMENTS and fits_request(
                EvidenceSelection(profile_version_id, segments, proposed, frozenset(incomplete))
            ):
                selected = proposed
            else:
                clipped = True
        if not clipped:
            incomplete.discard(requirement)
    result = EvidenceSelection(profile_version_id, segments, selected, frozenset(incomplete))
    if not fits_request(result):
        raise ValueError("SELECTION_EXCEEDS_CONTEXT")
    return result
