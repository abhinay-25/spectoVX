"""System spec: the one YAML format that describes any monitored system to the engine.

Nothing domain-specific lives in engine code. A domain is fully described by a SystemSpec:
its variables (and which ones an operator may change), its events, what "failure" means,
and optional machine-checkable domain knowledge.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

Role = Literal["exogenous", "controllable", "measured"]
Op = Literal[">", ">=", "<", "<="]
LinkType = str  # tigramite link mark, e.g. '-?>', 'o?o', '-->'

_ID_RE = re.compile(r"^[a-z][a-z0-9_]*$")
_TIME_STEP_RE = re.compile(r"^\d+(s|min|h)$")


class SpecError(ValueError):
    """Raised when a spec is invalid. The message names the field and how to fix it."""


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Variable(_Strict):
    id: str
    label: str
    unit: str = ""
    role: Role
    dtype: Literal["float", "int"] = "float"
    bounds: tuple[float, float] | None = None
    cost_per_unit: float | None = Field(default=None, ge=0)
    max_step_change: float | None = Field(default=None, gt=0)

    @field_validator("id")
    @classmethod
    def _id_format(cls, v: str) -> str:
        if not _ID_RE.match(v):
            raise ValueError(f"'{v}' is not a valid id. Use lowercase letters, digits and underscores, starting with a letter.")
        return v

    @model_validator(mode="after")
    def _controllable_rules(self) -> Variable:
        if self.role == "controllable":
            if self.bounds is None:
                raise ValueError(
                    f"variable '{self.id}' is controllable but has no bounds. Add bounds: [min, max]."
                )
            if self.cost_per_unit is None:
                raise ValueError(
                    f"variable '{self.id}' is controllable but has no cost_per_unit. "
                    "Add cost_per_unit: <cost of changing it by 1 unit>."
                )
            lo, hi = self.bounds
            if lo >= hi:
                raise ValueError(f"variable '{self.id}' has bounds [{lo}, {hi}]; min must be smaller than max.")
        else:
            for name in ("bounds", "cost_per_unit", "max_step_change"):
                if getattr(self, name) is not None:
                    raise ValueError(
                        f"variable '{self.id}' has {name} but role is '{self.role}'. "
                        f"Only controllable variables take {name}; remove it or set role: controllable."
                    )
        return self

    @property
    def range(self) -> float:
        assert self.bounds is not None
        return self.bounds[1] - self.bounds[0]


class Event(_Strict):
    id: str
    label: str
    effect_window: int = Field(default=10, ge=1, le=500)

    @field_validator("id")
    @classmethod
    def _id_format(cls, v: str) -> str:
        if not _ID_RE.match(v):
            raise ValueError(f"'{v}' is not a valid event id. Use lowercase letters, digits and underscores.")
        return v


class Condition(_Strict):
    var: str
    op: Op
    value: float

    def holds(self, x):  # works on scalars and numpy arrays
        return {">": x > self.value, ">=": x >= self.value, "<": x < self.value, "<=": x <= self.value}[self.op]


class Failure(_Strict):
    label: str
    any_of: list[Condition] = Field(min_length=1)
    horizon_steps: int = Field(default=15, ge=1, le=500)


class EdgeRule(_Strict):
    source: str
    target: str
    lag: int | None = Field(default=None, ge=0)


class Rules(_Strict):
    exogenous_have_no_parents: bool = True
    forbidden_edges: list[EdgeRule] = []
    required_edges: list[EdgeRule] = []
    max_lag: int = 6
    # Optional tiered background knowledge for SAME-STEP effects: a node may cause another node within the
    # same time step only if its tier is <= the other's. Lagged effects (feedback over time) are unrestricted.
    # Nodes not listed are unconstrained.
    tiers: list[list[str]] = []

    @field_validator("max_lag")
    @classmethod
    def _lag_range(cls, v: int) -> int:
        if not 1 <= v <= 30:
            raise ValueError(f"max_lag is {v}; it must be between 1 and 30.")
        return v


class SystemSpec(_Strict):
    id: str
    name: str
    description: str = ""
    time_step: str = "1min"
    variables: list[Variable] = Field(min_length=2)
    events: list[Event] = []
    failure: Failure
    rules: Rules = Rules()

    @field_validator("time_step")
    @classmethod
    def _ts(cls, v: str) -> str:
        if not _TIME_STEP_RE.match(v):
            raise ValueError(f"time_step '{v}' is not understood. Use forms like 30s, 1min, 5min, 1h.")
        return v

    @model_validator(mode="after")
    def _cross_checks(self) -> SystemSpec:
        ids = [v.id for v in self.variables] + [e.id for e in self.events]
        dupes = sorted({i for i in ids if ids.count(i) > 1})
        if dupes:
            raise ValueError(f"duplicate ids: {', '.join(dupes)}. Every variable and event needs a unique id.")
        var_ids = {v.id for v in self.variables}
        for c in self.failure.any_of:
            if c.var not in var_ids:
                raise ValueError(f"failure condition uses unknown variable '{c.var}'. Known: {sorted(var_ids)}.")
        all_ids = set(ids)
        for kind in ("forbidden_edges", "required_edges"):
            for e in getattr(self.rules, kind):
                for end in (e.source, e.target):
                    if end not in all_ids:
                        raise ValueError(f"rules.{kind} references unknown id '{end}'.")
                if e.lag is not None and e.lag > self.rules.max_lag:
                    raise ValueError(f"rules.{kind} edge {e.source}->{e.target} has lag {e.lag} > max_lag.")
        seen_tier: set[str] = set()
        for k, tier in enumerate(self.rules.tiers):
            for node in tier:
                if node not in all_ids:
                    raise ValueError(f"rules.tiers[{k}] references unknown id '{node}'.")
                if node in seen_tier:
                    raise ValueError(f"'{node}' appears in more than one tier. Each node belongs to one tier.")
                seen_tier.add(node)
        if not any(v.role == "controllable" for v in self.variables):
            raise ValueError("no controllable variables. The engine needs at least one lever it may recommend.")
        return self

    # ---- helpers -------------------------------------------------------------------------
    def var(self, var_id: str) -> Variable:
        for v in self.variables:
            if v.id == var_id:
                return v
        raise KeyError(f"unknown variable '{var_id}'")

    @property
    def controllables(self) -> list[Variable]:
        return [v for v in self.variables if v.role == "controllable"]

    @property
    def exogenous(self) -> list[Variable]:
        return [v for v in self.variables if v.role == "exogenous"]

    @property
    def failure_vars(self) -> list[str]:
        return list(dict.fromkeys(c.var for c in self.failure.any_of))

    @property
    def column_ids(self) -> list[str]:
        """Default column order used by the engine: variables then events."""
        return [v.id for v in self.variables] + [e.id for e in self.events]

    def is_event(self, node_id: str) -> bool:
        return any(e.id == node_id for e in self.events)

    def is_source_only(self, node_id: str) -> bool:
        """True for nodes that may not be caused by other *variables* (exogenous variables and events).

        Events never have parents. Exogenous variables may still be driven by events (a marketing
        campaign raises traffic) but never by other variables.
        """
        if self.is_event(node_id):
            return True
        return self.rules.exogenous_have_no_parents and any(
            v.id == node_id and v.role == "exogenous" for v in self.variables
        )

    def tier_of(self, node_id: str) -> int | None:
        for k, tier in enumerate(self.rules.tiers):
            if node_id in tier:
                return k
        return None

    def may_cause_same_step(self, src: str, tgt: str) -> bool:
        a, b = self.tier_of(src), self.tier_of(tgt)
        return a is None or b is None or a <= b

    def may_cause(self, src: str, tgt: str) -> bool:
        """Structural permission from roles alone (before forbidden-edge rules)."""
        if src == tgt:
            return True  # autocorrelation, lagged only
        if self.is_event(tgt):
            return False
        if self.is_source_only(tgt):
            return self.is_event(src)
        return True

    def link_assumptions(self, var_names: list[str] | None = None, tau_max: int | None = None,
                         tau_min: int = 0) -> dict[int, dict[tuple[int, int], LinkType]]:
        """Translate the spec's rules into tigramite's link_assumptions format.

        Format (tigramite 5.2): {j: {(i, -tau): link_type}}; absent entries mean "no link".
        Lagged candidate links use '-?>' (may exist, oriented forward in time).
        Contemporaneous candidates use 'o?o', or '-?>' / '<?-' when one direction is ruled out.
        Self-loops are allowed only at lag >= 1 (autocorrelation), including for source-only nodes.
        """
        names = var_names or self.column_ids
        tau_max = tau_max or self.rules.max_lag
        idx = {n: k for k, n in enumerate(names)}
        unknown = [n for n in names if n not in set(self.column_ids)]
        if unknown:
            raise SpecError(f"data columns {unknown} are not in the spec. Add them as variables or events.")

        forbidden: set[tuple[str, str, int | None]] = {(e.source, e.target, e.lag) for e in self.rules.forbidden_edges}

        def allowed(src: str, tgt: str, lag: int) -> bool:
            if not self.may_cause(src, tgt):
                return False
            if lag == 0 and not self.may_cause_same_step(src, tgt):
                return False
            return (src, tgt, None) not in forbidden and (src, tgt, lag) not in forbidden

        la: dict[int, dict[tuple[int, int], LinkType]] = {j: {} for j in range(len(names))}
        for tgt in names:
            j = idx[tgt]
            for src in names:
                i = idx[src]
                for lag in range(max(tau_min, 1), tau_max + 1):
                    if allowed(src, tgt, lag):
                        la[j][(i, -lag)] = "-?>"
        # contemporaneous: decide per unordered pair, keep both directions consistent
        if tau_min == 0:
            for a in names:
                for b in names:
                    if idx[a] >= idx[b]:
                        continue
                    ab, ba = allowed(a, b, 0), allowed(b, a, 0)
                    i, j = idx[a], idx[b]
                    if ab and ba:
                        la[j][(i, 0)] = "o?o"
                        la[i][(j, 0)] = "o?o"
                    elif ab:  # only a -> b possible
                        la[j][(i, 0)] = "-?>"
                        la[i][(j, 0)] = "<?-"
                    elif ba:  # only b -> a possible
                        la[i][(j, 0)] = "-?>"
                        la[j][(i, 0)] = "<?-"
        for e in self.rules.required_edges:
            if e.source in idx and e.target in idx and e.lag is not None and e.lag >= 1:
                la[idx[e.target]][(idx[e.source], -e.lag)] = "-->"
        return la


def _format_validation_error(err: ValidationError) -> str:
    lines = []
    for e in err.errors():
        loc = ".".join(str(p) for p in e["loc"]) or "spec"
        msg = e["msg"].removeprefix("Value error, ")
        lines.append(f"{loc}: {msg}")
    return "Invalid system spec:\n  " + "\n  ".join(lines)


def load_spec(source: str | Path) -> SystemSpec:
    """Load a spec from a file path or YAML text. Raises SpecError with field-level messages."""
    text: str
    if isinstance(source, Path) or (isinstance(source, str) and "\n" not in source and source.endswith((".yaml", ".yml"))):
        path = Path(source)
        if not path.exists():
            raise SpecError(f"spec file not found: {path}")
        text = path.read_text(encoding="utf-8")
    else:
        text = source
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise SpecError(f"spec is not valid YAML: {exc}") from exc
    if not isinstance(data, dict):
        raise SpecError("spec must be a YAML mapping with keys id, name, variables, failure, ...")
    try:
        return SystemSpec.model_validate(data)
    except ValidationError as exc:
        raise SpecError(_format_validation_error(exc)) from exc


def dump_spec(spec: SystemSpec) -> str:
    return yaml.safe_dump(spec.model_dump(mode="json", exclude_defaults=False), sort_keys=False)
