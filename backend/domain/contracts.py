from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints, model_validator

Code = Annotated[str, StringConstraints(pattern=r"^[A-Z0-9-]{3,22}$")]
Label = Annotated[str, StringConstraints(strip_whitespace=True, min_length=2, max_length=80)]
Grade = Literal["kraft", "cream", "white"]
Serial = Annotated[int, Field(ge=1, le=1000199)]


class DeckEntry(BaseModel):
    code: Code
    event_label: Label
    paper_grade: Grade
    first_serial: Annotated[int, Field(ge=1, le=1000000)]
    last_serial: Serial

    @model_validator(mode="after")
    def valid_span(self):
        if not 0 <= self.last_serial - self.first_serial < 200:
            raise ValueError("Ticket range must span between one and 200 stubs")
        return self


class OpticalReading(BaseModel):
    thickness_um: Annotated[float, Field(ge=30, le=800, allow_inf_nan=False)]
    transmission_pct: Annotated[float, Field(ge=1, le=99, allow_inf_nan=False)]


class CalibrationReading(OpticalReading):
    sample_code: Code
    paper_grade: Grade
    sheet_count: Literal[1, 2]


class RunEntry(BaseModel):
    code: Code
    deck_code: Code


class ScanReading(OpticalReading):
    feed_index: Annotated[int, Field(ge=1, le=200)]
    leading_serial: Serial


class Witness(BaseModel):
    stub_serials: Annotated[list[Serial], Field(max_length=2)]

    @model_validator(mode="after")
    def unique_serials(self):
        if len(set(self.stub_serials)) != len(self.stub_serials):
            raise ValueError("Repeated serial within the same passage")
        return self


class SpotCheck(BaseModel):
    # 显式指定抽查的过片序号；与 sample_size 二选一，都缺省表示全批重跑。
    feed_indices: Annotated[
        list[Annotated[int, Field(ge=1, le=200)]], Field(max_length=200)
    ] | None = None
    sample_size: Annotated[int, Field(ge=1, le=200)] | None = None
