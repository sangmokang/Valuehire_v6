"""Invented profiles and job requirements for local functional checks."""

from evaluation.evidence import EvidenceSegment
from evaluation.rules import Rubric

JOB_TEXT = (
    "Runs Kubernetes in production. Operates Linux. Has a relevant technical qualification. "
    "Has verified work history. Confirm compensation with the reviewer."
)
PROFILE_TEXT = (
    "Owned production Kubernetes operations for a synthetic service. "
    "Maintained Linux hosts for the same synthetic service."
)


def rubric() -> Rubric:
    requirements = [
        ("r1", "Runs Kubernetes in production.", "MANDATORY", 36, "EVIDENCE"),
        ("r2", "Operates Linux.", "PREFERRED", 14, "EVIDENCE"),
        ("r3", "Has a relevant technical qualification.", "EDUCATION", 20, "HUMAN"),
        ("r4", "Has verified work history.", "CAREER", 20, "HUMAN"),
        ("r5", "Confirm compensation with the reviewer.", "CONDITIONS", 10, "HUMAN"),
    ]
    from json import dumps

    result = Rubric.model_validate_json(
        dumps(
            {
                "threshold": 50,
                "roots": [
                    {
                        "id": ident,
                        "source_quote": quote,
                        "category": category,
                        "points": points,
                        "mode": mode,
                        "mandatory": category == "MANDATORY",
                    }
                    for ident, quote, category, points, mode in requirements
                ],
            }
        )
    )
    result.validate_source(JOB_TEXT)
    return result


def evidence(version: str) -> tuple[EvidenceSegment, ...]:
    return (
        EvidenceSegment(
            "e1",
            version,
            "employment",
            1,
            "Owned production Kubernetes operations for a synthetic service.",
        ),
        EvidenceSegment(
            "e2",
            version,
            "employment",
            2,
            "Maintained Linux hosts for the same synthetic service.",
        ),
    )
