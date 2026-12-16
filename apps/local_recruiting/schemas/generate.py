from pathlib import Path
import json


def obj(**props):
    return dict(
        type="object",
        properties=props,
        required=list(props),
        additionalProperties=False,
    )


def arr(items):
    return dict(type="array", items=items)


def number(n=100, m=0):
    return dict(type="number", minimum=m, maximum=n)


string = dict(type="string", minLength=1)
optional = dict(type=["string", "null"])
duration = dict(type=["integer", "null"], minimum=0)
score = obj(
    mandatory=number(36),
    preferred=number(14),
    education=number(20),
    career=number(20),
    level_compensation=number(10),
    adjustment=number(5, -5),
)
req = obj(
    id=string,
    status=dict(enum=["CONFIRMED", "PARTIAL", "UNKNOWN", "NOT_MET"]),
    evidence=arr(string),
)
schema = obj(
    candidate_id=string,
    position_id=string,
    jd_version=string,
    model_version=string,
    rubric_version=string,
    mandatory_requirements=arr(req),
    preferred_requirements=arr(req),
    verified_evidence=arr(
        obj(
            id=string, quote=string, offset=dict(type="integer", minimum=0), kind=string
        )
    ),
    unknown_information=arr(string),
    relevant_experience_months=duration,
    total_experience_months=duration,
    technical_proficiency=arr(
        obj(evidence=string, level=dict(type="integer", minimum=0, maximum=5))
    ),
    score_breakdown=score,
    confirmed_score=number(),
    pending_score=number(),
    maximum_possible_score=number(),
    talent_density=obj(
        score=dict(type=["number", "null"], minimum=0, maximum=100),
        source=optional,
        version=optional,
        calculated_at=optional,
    ),
    risks=arr(string),
    verification_questions=arr(string),
    alternative_positions=arr(string),
    review_status=dict(enum=["MANDATORY_GAP", "PENDING", "PRIORITY", "REVIEW"]),
    duplicate_check=string,
    human_review_required=dict(const=True),
)
schema["$schema"] = "https://json-schema.org/draft/2020-12/schema"
Path(__file__).with_name("evaluation.json").write_text(json.dumps(schema, indent=2))
