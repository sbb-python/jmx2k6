import csv
import io
import json
import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .target_policy import is_safe_service_path


_NAME = r"[A-Za-z_][A-Za-z0-9_]{0,63}"
_REFERENCE = re.compile(r"\{\{(" + _NAME + r")\}\}")
_HEADER = re.compile(r"^[A-Za-z0-9!#$%&'*+.^_`|~-]{1,128}$")
_JSON_PATH = re.compile(r"^\$(?:\.[A-Za-z_][A-Za-z0-9_]*|\[[0-9]+\])+$")
_FORBIDDEN_HEADERS = {
    "cookie", "host", "content-length",
    "proxy-authorization", "connection", "transfer-encoding",
}
# Authorization may only forward a token extracted by an earlier step.
_TOKEN_REFERENCE = re.compile(r"(?:Bearer )?\{\{(" + _NAME + r")\}\}")
MAX_DATA_ROWS = 1000


def parse_data_csv(text: str) -> list[dict[str, str]]:
    """Return one variable mapping per CSV data row."""
    if not text.strip():
        return []
    if len(text.encode("utf-8")) > 65_536:
        raise ValueError("CSV data must not exceed 64 KiB.")
    try:
        rows = [row for row in csv.reader(io.StringIO(text.lstrip("\ufeff")), strict=True) if row]
    except csv.Error as error:
        raise ValueError("CSV data is not valid.") from error
    header = [name.strip() for name in rows[0]]
    if len(set(header)) != len(header) or not all(re.fullmatch(_NAME, name) for name in header):
        raise ValueError("The CSV header row must contain unique variable names.")
    if not 2 <= len(rows) <= MAX_DATA_ROWS + 1:
        raise ValueError(f"CSV data needs a header row and 1 to {MAX_DATA_ROWS} data rows.")
    if any(len(row) != len(header) or any(len(cell) > 4096 for cell in row) for row in rows[1:]):
        raise ValueError("Every CSV row needs one value of up to 4096 characters per column.")
    return [dict(zip(header, row)) for row in rows[1:]]


def _references(value: str) -> set[str]:
    remaining = _REFERENCE.sub("", value)
    if "{{" in remaining or "}}" in remaining:
        raise ValueError("Invalid variable reference; use {{name}}.")
    return set(_REFERENCE.findall(value))


def _body_references(value: Any) -> set[str]:
    if isinstance(value, str):
        return _references(value)
    if isinstance(value, list):
        return set().union(*(_body_references(item) for item in value))
    if isinstance(value, dict):
        return set().union(*(_body_references(item) for item in value.values()))
    return set()


class ScenarioExtraction(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    name: str = Field(pattern=r"^" + _NAME + r"$")
    source: Literal["json", "header"]
    selector: str = Field(min_length=1, max_length=256)

    @model_validator(mode="after")
    def validate_selector(self) -> "ScenarioExtraction":
        if self.source == "json" and not _JSON_PATH.fullmatch(self.selector):
            raise ValueError("JSON selectors must use paths such as $.data.id or $.items[0].")
        if self.source == "header" and not _HEADER.fullmatch(self.selector):
            raise ValueError("Enter a valid response header name.")
        return self


class ScenarioStep(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    endpoint_id: str = Field(min_length=1, max_length=36)
    path_suffix: str = Field(default="", max_length=1024)
    headers: dict[str, str] = Field(default_factory=dict, max_length=20)
    body: dict[str, Any] | list[Any] | None = None
    extract: list[ScenarioExtraction] = Field(default_factory=list, max_length=20)
    # Without expect_status any 2xx response passes.
    expect_status: int | None = Field(default=None, ge=100, le=599)
    expect_text: str | None = Field(default=None, min_length=1, max_length=1024)

    @field_validator("path_suffix")
    @classmethod
    def validate_path(cls, value: str) -> str:
        _references(value)
        if value and not is_safe_service_path(_REFERENCE.sub("value", value)):
            raise ValueError("Path suffix must be a safe absolute path.")
        return value

    @field_validator("headers")
    @classmethod
    def validate_headers(cls, value: dict[str, str]) -> dict[str, str]:
        seen: set[str] = set()
        for name, header_value in value.items():
            normalized = name.casefold()
            if not _HEADER.fullmatch(name) or normalized in _FORBIDDEN_HEADERS:
                raise ValueError("Header name is invalid or reserved.")
            if normalized in seen:
                raise ValueError("Header names must be unique, ignoring case.")
            if len(header_value) > 4096 or any(ord(char) < 32 or ord(char) == 127 for char in header_value):
                raise ValueError("Header value is invalid or too long.")
            _references(header_value)
            if normalized == "authorization" and not _TOKEN_REFERENCE.fullmatch(header_value):
                raise ValueError(
                    "Authorization may only be {{token}} or Bearer {{token}}, "
                    "using a value extracted by an earlier step."
                )
            seen.add(normalized)
        return value

    @field_validator("body")
    @classmethod
    def validate_body(cls, value: dict[str, Any] | list[Any] | None) -> dict[str, Any] | list[Any] | None:
        if value is not None:
            try:
                serialized = json.dumps(value, allow_nan=False)
            except (TypeError, ValueError, RecursionError) as error:
                raise ValueError("Body must contain valid JSON.") from error
            if len(serialized.encode("utf-8")) > 65_536:
                raise ValueError("JSON body must not exceed 64 KiB.")
            _body_references(value)
        return value


class ScenarioRequest(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    name: str = Field(min_length=1, max_length=80)
    variables: dict[str, str] = Field(default_factory=dict, max_length=50)
    steps: list[ScenarioStep] = Field(min_length=1, max_length=50)
    data_csv: str = Field(default="", max_length=65_536)

    @field_validator("name")
    @classmethod
    def validate_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Scenario name cannot be blank.")
        return value

    @model_validator(mode="after")
    def validate_variables(self) -> "ScenarioRequest":
        available: set[str] = set()
        for name, value in self.variables.items():
            if not re.fullmatch(_NAME, name) or len(value) > 4096:
                raise ValueError("Initial variable name or value is invalid.")
            available.add(name)
        rows = parse_data_csv(self.data_csv)
        if rows:
            if available & rows[0].keys():
                raise ValueError("CSV columns and variables must have different names.")
            available |= rows[0].keys()
        extracted: set[str] = set()
        for step in self.steps:
            references = _references(step.path_suffix) | _body_references(step.body)
            for name, value in step.headers.items():
                references |= _references(value)
                if name.casefold() == "authorization" and not _references(value) <= extracted:
                    raise ValueError("Authorization needs a value extracted by an earlier step.")
            if references - available:
                raise ValueError("A step references a variable before it is defined.")
            for extraction in step.extract:
                if extraction.name in available:
                    raise ValueError("Variable and extraction names must be unique.")
                available.add(extraction.name)
                extracted.add(extraction.name)
        return self


class ScenarioResponse(ScenarioRequest):
    id: str
