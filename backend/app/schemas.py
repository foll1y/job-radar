from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

VacancyStatus = Literal[
    "new",
    "saved",
    "applied",
    "interview",
    "offer",
    "rejected",
    "ghosted",
    "hidden",
    "scam",
]

RuleKind = Literal["stop_word", "boost_word"]
SourceMode = Literal["free", "api"]


class FlagItem(BaseModel):
    code: str
    label: str


class CompatFlagItem(BaseModel):
    code: str
    label: str
    positive: bool


class VacancySourceOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    source: str
    external_id: str
    url: str
    raw_company_name: str
    scraped_at: datetime


class CompanyBrief(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    domain: str | None = None
    is_blacklisted: bool
    ghost_count: int
    scam_reports: int
    is_hidden_placeholder: bool


class VacancyListItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    summary: str
    salary_min: int | None
    salary_max: int | None
    salary_currency: str | None
    salary_text: str | None
    employment_type: str
    work_format: str
    is_remote: bool
    geo_tag: str
    trust_score: float
    compat_score: float
    green_flags: list[FlagItem]
    red_flags: list[FlagItem]
    compat_flags: list[CompatFlagItem]
    skills: list[str]
    first_seen_at: datetime
    last_seen_at: datetime
    published_at: datetime | None
    repost_count: int
    status: str
    applied_at: datetime | None
    followup_at: datetime | None
    user_notes: str
    company: CompanyBrief
    sources: list[VacancySourceOut]


class VacancyDetail(VacancyListItem):
    description: str
    source_trusted_employer: bool


class VacancyListResponse(BaseModel):
    total: int
    items: list[VacancyListItem]


class StatusUpdateRequest(BaseModel):
    status: VacancyStatus
    user_notes: str | None = None
    blacklist_company: bool | None = None


class ManualImportRequest(BaseModel):
    url: str | None = None
    title: str | None = None
    company_name: str | None = None
    description: str | None = None
    salary_text: str | None = None
    status: VacancyStatus = "new"


class TrackerItem(VacancyListItem):
    days_since_applied: int | None = None
    needs_followup: bool = False


class TrackerResponse(BaseModel):
    counts: dict[str, int]
    needs_followup_count: int
    items: list[TrackerItem]


class CompanyOut(BaseModel):
    id: int
    name: str
    domain: str | None
    is_blacklisted: bool
    ghost_count: int
    scam_reports: int
    notes: str
    manual_trust_delta: float
    is_hidden_placeholder: bool
    vacancy_count: int
    avg_trust_score: float
    avg_compat_score: float
    last_seen_at: datetime | None


class CompanyUpdateRequest(BaseModel):
    is_blacklisted: bool | None = None
    notes: str | None = None
    manual_trust_delta: float | None = Field(default=None, ge=-5.0, le=5.0)


class SourceConfigOut(BaseModel):
    source: str
    display_name: str
    description: str
    enabled: bool
    mode: str
    supports_api: bool
    has_api_key: bool
    masked_api_key: str
    extra_config: dict[str, Any]
    last_sync_at: datetime | None
    last_sync_status: str
    last_sync_message: str
    last_sync_count: int


class SourceConfigUpdate(BaseModel):
    enabled: bool | None = None
    mode: SourceMode | None = None
    api_key: str | None = None
    extra_config: dict[str, Any] | None = None


class FilterRuleCreate(BaseModel):
    kind: RuleKind
    value: str = Field(min_length=1, max_length=120)


class FilterRuleOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    kind: str
    value: str
    created_at: datetime


class SourceSyncResult(BaseModel):
    source: str
    status: str
    fetched: int
    created: int
    updated: int
    deduplicated: int
    message: str


class SyncResponse(BaseModel):
    total_fetched: int
    total_created: int
    total_deduplicated: int
    results: list[SourceSyncResult]


class WebhookResponse(BaseModel):
    source: str
    received: int
    created: int
    updated: int
    deduplicated: int
