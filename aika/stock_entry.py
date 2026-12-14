"""Single-stock task admission and deterministic task summary."""
from collections import Counter
from datetime import datetime, timedelta, timezone

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, field_validator, model_validator

from aika.data_config import COMPANIES_EXTENDED_CSV, DEFAULT_COMPANIES, load_companies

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


def summary(params):
    company = next((c for c in directory() if c["stock_code"] == params["stock_code"]), None)
    if company is None:
        raise UnknownStock("investment_research.stock_code 请选择目录中唯一的 A 股代码")
    frozen = {**params, **company, "template_version": 1}
    frozen["as_of"] = params.get("as_of") or datetime.now(BEIJING).isoformat()
    return frozen, task_summary_answer(frozen)


def task_summary_answer(frozen):
    fundamental, event = frozen["fundamental_months"], frozen["event_months"]
    answer = (
        f"**{frozen['full_name']}（{MARKETS[frozen['market']]} A 股 {frozen['stock_code']}）**\n\n"
        f"- 分析时点（北京时间） {frozen['as_of']}\n"
        f"- 基本面展望 {fundamental['min']}–{fundamental['max']} 个月\n"
        f"- 短期事件 {event['min']}–{event['max']} 个月\n\n"
        "仅展示研究任务信息，尚未检索资料或形成投资研究结论。"
    )
    return answer


def research_header(frozen):
    fundamental, event = frozen["fundamental_months"], frozen["event_months"]
    return (
        f"**{frozen['full_name']}（{MARKETS[frozen['market']]} A 股 {frozen['stock_code']}）**\n\n"
        f"- 分析时点（北京时间） {frozen['as_of']}\n"
        f"- 基本面展望 {fundamental['min']}–{fundamental['max']} 个月\n"
        f"- 短期事件 {event['min']}–{event['max']} 个月\n"
        f"- 研究模板 通用模板 v{frozen['template_version']}"
    )


def research_question(question, frozen):
    cutoff_date = frozen["as_of"][:10]
    return f"截至{cutoff_date}，{frozen['company']}（{frozen['stock_code']}）{question.strip()}"
