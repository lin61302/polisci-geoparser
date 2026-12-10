"""Public data structures. Offsets use Python Unicode character positions."""

from dataclasses import asdict, dataclass, field


@dataclass(frozen=True)
class Unit:
    iso3: str
    level: int
    name: str
    unit_id: str
    admin0: str
    admin1: str = ""
    admin2: str = ""
    admin1_id: str = ""
    boundary_source: str = ""
    boundary_version: str = ""

    def to_dict(self):
        return asdict(self)


@dataclass(frozen=True)
class Mention:
    text: str
    start: int | None = None
    end: int | None = None
    source: str = "manual"
    country_iso3: str = ""
    level: int | None = None
    admin1_hint: str = ""
    provider_id: str = ""

    def __post_init__(self):
        if not isinstance(self.text, str) or not self.text.strip():
            raise ValueError("Each mention needs nonempty text.")
        if self.level not in (None, 0, 1, 2):
            raise ValueError("Mention level must be 0, 1, 2, or null.")
        for value in (self.start, self.end):
            if value is not None and (type(value) is not int or value < 0):
                raise ValueError("Mention offsets must be nonnegative integers or null.")
        if (self.start is None) != (self.end is None):
            raise ValueError("Supply both mention offsets, or neither.")
        if self.start is not None and self.end <= self.start:
            raise ValueError("Mention end must be greater than start.")


@dataclass
class Match:
    mention: Mention
    status: str
    unit: Unit | None = None
    relation: str = "unresolved"
    trace: list[str] = field(default_factory=list)
    candidates: list[Unit] = field(default_factory=list)
    evidence_verified: bool = False

    def to_dict(self):
        return asdict(self)
