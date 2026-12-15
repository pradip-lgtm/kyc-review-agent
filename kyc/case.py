"""The case recommendation the agent must submit. It is a recommendation only:
a human reviewer approves or overrides it (see review.py)."""
from dataclasses import dataclass, field

TYPOLOGIES = ["structuring", "rapid_movement", "watchlist_match",
              "profile_mismatch", "high_risk_geo"]

SUBMIT_TOOL = {
    "name": "submit_case",
    "description": (
        "Submit your recommendation for this customer. Call exactly once, at the end. "
        "Cite only transaction ids (or watchlist ids) you actually saw in tool results, "
        "and only the ones that support each red flag."),
    "input_schema": {
        "type": "object",
        "properties": {
            "recommendation": {"type": "string", "enum": ["clear", "escalate"]},
            "typologies": {
                "type": "object",
                "description": "Red flag name -> list of supporting ids. Empty if clear.",
                "additionalProperties": {"type": "array", "items": {"type": "string"}}},
            "rationale": {"type": "string",
                          "description": "Two to five sentences a human reviewer can check."},
            "confidence": {"type": "number", "minimum": 0, "maximum": 1},
        },
        "required": ["recommendation", "typologies", "rationale", "confidence"],
    },
}


@dataclass
class Case:
    customer_id: str
    recommendation: str
    typologies: dict = field(default_factory=dict)
    rationale: str = ""
    confidence: float = 0.0
    tool_calls: int = 0
    error: str = ""

    @classmethod
    def from_submit(cls, customer_id, args, tool_calls=0):
        typ = args.get("typologies") or {}
        if not isinstance(typ, dict):
            typ = {}
        return cls(customer_id=customer_id,
                   recommendation=args.get("recommendation", "escalate"),
                   typologies={str(k): [str(i) for i in (v or [])] for k, v in typ.items()},
                   rationale=str(args.get("rationale", "")),
                   confidence=float(args.get("confidence", 0) or 0),
                   tool_calls=tool_calls)

    @classmethod
    def failed(cls, customer_id, why, tool_calls=0):
        # If the agent fails, the safe default is to send the case to a human.
        return cls(customer_id=customer_id, recommendation="escalate",
                   rationale=f"Agent did not finish: {why}. Needs manual review.",
                   tool_calls=tool_calls, error=why)
