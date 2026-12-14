"""Single-stock task admission and deterministic task summary."""
from collections import Counter
from datetime import datetime, timedelta, timezone

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator

from aika.data_config import COMPANIES_EXTENDED_CSV, DEFAULT_COMPANIES, load_companies
from aika.investment_framework import resolve_framework

BEIJING = timezone(timedelta(hours=8))
MARKETS = {"SZ": "深市", "SH": "沪市"}


def directory():
    # Avoid bootstrapping metadata on a read-only HTTP request.
    if COMPANIES_EXTENDED_CSV.exists():
        rows = [(c.company, c.stock_code, c.market, c.aliases) for c in load_companies()]
    else:
        rows = [(name, code, market, aliases.split(";"))
                for name, code, market, _, aliases, _ in DEFAULT_COMPANIES]
    counts = Counter(row[1] for row in rows)
    companies = []
    for name, code, market, aliases in rows:
        full_name = next((a for a in aliases if a.endswith("有限公司")), None)
        if market in MARKETS and counts[code] == 1 and full_name:
            companies.append(dict(stock_code=code, company=name, market=market, full_name=full_name))
    return companies


class Months(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    min: int = Field(gt=0)
    max: int = Field(gt=0)

    @model_validator(mode="after")
    def ordered(self):
        if self.min > self.max:
            raise ValueError("起始月数不能超过结束月数")
        return self


class StockRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    stock_code: str = Field(pattern=r"^[0-9]{6}$")
    as_of: AwareDatetime | None = None
    fundamental_months: Months = Months(min=12, max=36)
    event_months: Months = Months(min=1, max=3)
    # A single user framework version is selected explicitly; both fields are
    # provided together or both omitted (generic research template).
    framework_id: str | None = Field(default=None, min_length=1, max_length=64)
    framework_version: str | None = Field(default=None, min_length=1, max_length=64)

    @model_validator(mode="after")
    def framework_pair(self):
        if (self.framework_id is None) != (self.framework_version is None):
            raise ValueError("framework_id 与 framework_version 必须同时提供或同时省略")
        return self

    @field_validator("as_of", mode="before")
    @classmethod
    def require_timestamp(cls, value):
        if value is not None and (not isinstance(value, str) or "T" not in value):
            raise ValueError("请输入带时区的分析时点")
        return value

    @field_validator("as_of")
    @classmethod
    def cutoff(cls, value):
        if value is None:
            return None
        if value > datetime.now(BEIJING):
            raise ValueError("分析时点不能晚于当前时间")
        return value.astimezone(BEIJING)


class UnknownStock(ValueError):
    pass


def freeze(params):
    company = next((c for c in directory() if c["stock_code"] == params["stock_code"]), None)
    if company is None:
        raise UnknownStock("investment_research.stock_code 请选择目录中唯一的 A 股代码")
    # Freeze the resolved rule snapshot now so later registry upgrades never
    # change an accepted task.
    framework = None
    if params.get("framework_id") is not None:
        framework = resolve_framework(params["framework_id"], params["framework_version"])
    frozen = {**params, **company, "template_version": 1, "framework": framework}
    frozen["as_of"] = params.get("as_of") or datetime.now(BEIJING).isoformat()
    return frozen


def research_question(question, frozen):
    cutoff_date = frozen["as_of"][:10]
    return f"截至{cutoff_date}，{frozen['company']}（{frozen['stock_code']}）{question.strip()}"
