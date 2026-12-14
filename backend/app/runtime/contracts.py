from __future__ import annotations
from typing import Any, Literal
from urllib.parse import urlsplit
from pydantic import BaseModel, ConfigDict, Field, field_validator

class Contract(BaseModel):
    model_config = ConfigDict(extra='forbid')

class EnvironmentInput(Contract):
    name: str = Field(min_length=1, max_length=120)
    apiUrl: str = Field(max_length=500)
    webUrl: str = Field(max_length=500)
    @field_validator('apiUrl','webUrl')
    @classmethod
    def origin(cls,value):
        from ..net_policy import ensure_target_allowed
        ensure_target_allowed(value)
        parts=urlsplit(value)
        if parts.username or parts.password or parts.query or parts.fragment or parts.path not in ('','/'):
            raise ValueError('环境地址只包含协议、主机和端口')
        return value.rstrip('/')

class Assertion(Contract):
    path: str = Field(max_length=160, pattern=r'^(?:[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)*)?$',
                      description='Response JSON field path, e.g. code or data.total; never an HTTP route. Empty selects the whole JSON.')
    operator: Literal['equals','contains','exists','not_empty','gte'] = 'equals'
    expected: Any = None

class ApiCase(Contract):
    id: str = Field(pattern=r'^[A-Za-z0-9_-]+$',max_length=60)
    title: str = Field(min_length=1,max_length=200)
    method: Literal['GET','POST','PUT','PATCH','DELETE'] = 'GET'
    path: str = Field(min_length=1,max_length=500)
    status: int = Field(default=200,ge=100,le=599)
    body: dict[str,Any] | None = None
    headers: dict[str,str] = Field(default_factory=dict)
    captures: dict[str,str] = Field(default_factory=dict, description='保存响应字段供后续用例变量引用')
    assertions: list[Assertion] = Field(min_length=1,max_length=20)
    @field_validator('path')
    @classmethod
    def relative(cls,value):
        parts=urlsplit(value)
        if not value.startswith('/') or value.startswith('//') or parts.scheme or parts.netloc:
            raise ValueError('用例只能访问登记环境内的相对路径')
        return value
    @field_validator('headers')
    @classmethod
    def safe_headers(cls,value):
        if any(k.lower() in {'host','proxy-authorization','connection','transfer-encoding'} for k in value):
            raise ValueError('禁止覆盖网络路由头')
        return value

class WebCase(Contract):
    id: str = Field(pattern=r'^[A-Za-z0-9_-]+$',max_length=60)
    title: str = Field(min_length=1,max_length=200)
    path: str = Field(default='/',max_length=500)
    text: str = Field(min_length=1,max_length=200)
    viewport: Literal['desktop','mobile'] = 'desktop'
    browser: Literal['chromium','firefox'] = 'chromium'
    @field_validator('path')
    @classmethod
    def relative(cls,value): return ApiCase.relative(value)

class RunInput(Contract):
    environmentId: str
    requirement: str = Field(min_length=10,max_length=20000)
    mode: Literal['rules','model'] = 'rules'
    apiCases: list[ApiCase] = Field(default_factory=list,max_length=50)
    webCases: list[WebCase] = Field(default_factory=list,max_length=20)
    capabilities: list[Literal['api','web','performance','security','visual']] = Field(min_length=1,max_length=5)
    repositoryId: str | None = None
    sourceRefs: list[dict[str,str]] = Field(default_factory=list,max_length=20)
    maxP95Ms: int = Field(default=1000,ge=1,le=60000)
    maxErrorRate: float = Field(default=0,ge=0,le=1)
    performanceRequests: int = Field(default=20,ge=2,le=200)
    baselineRunId: str | None = None
    allowWrites: bool = False

class ReviewInput(Contract):
    decision: Literal['approved','rejected']
    note: str = Field(min_length=3,max_length=2000)

class ExecutionReviewInput(ReviewInput):
    manifestSha256: str = Field(pattern=r"^[a-f0-9]{64}$")

class SubmitInput(Contract):
    idempotencyKey: str = Field(min_length=8,max_length=120)
    request: RunInput
