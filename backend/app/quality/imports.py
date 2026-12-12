"""Normalize uploaded report evidence without running the reported tests."""
import os
import re
from xml.etree import ElementTree

from pydantic import BaseModel, ConfigDict, Field, ValidationError

# 单份报告的执行记录上限（Q-23：配置化；Schema 上限 1000，证据正文本身另受 20000 字符限制）
def _max_records() -> int:
    try:
        return min(1000, max(1, int(os.environ.get('QUALITY_MAX_EXECUTION_RECORDS', '1000'))))
    except ValueError:
        return 1000


MAX_EXECUTION_RECORDS = _max_records()
OUTCOMES = {'skipped': 'skipped', 'error': 'error', 'failure': 'failed'}


class PerformanceReport(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True, allow_inf_nan=False)
    requests: int = Field(gt=0)
    p95_ms: float = Field(ge=0)
    failure_rate: float = Field(ge=0, le=1)
    max_p95_ms: float = Field(ge=0)
    max_failure_rate: float = Field(ge=0, le=1)


def junit_quality_input(body):
    if re.search(r'<!\s*(?:DOCTYPE|ENTITY)\b', body, re.IGNORECASE):
        raise ValueError('JUnit XML 必须使用内联测试记录，禁止 DTD 或实体声明。')
    try:
        root = ElementTree.fromstring(body)
    except ElementTree.ParseError as error:
        raise ValueError('无法解析 JUnit XML。') from error
    if root.tag not in ('testsuites', 'testsuite'):
        raise ValueError('JUnit XML 需要 testsuites 或 testsuite 根元素。')
    rows = []
    for case in root.iter('testcase'):
        outcome = 'passed'
        for tag, value in OUTCOMES.items():  # skipped / error / failure 均保留，不再静默丢弃（Q-07）
            if case.find(tag) is not None:
                outcome = value
                break
        name = case.get('name', '').strip()
        identifier = '.'.join(filter(None, (case.get('classname', '').strip(), name)))
        if not name or len(identifier) > 450:
            raise ValueError('JUnit 用例需要有效名称。')
        rows.append({'id': f'{len(rows) + 1}: {identifier}', 'outcome': outcome})
    if len(rows) > MAX_EXECUTION_RECORDS:
        raise ValueError(f'当前每份质量报告任务支持最多 {MAX_EXECUTION_RECORDS} 条执行记录。')
    return {'executions': rows}


def performance_summary(body):
    """Assess a portable k6 summary with explicit, inclusive project limits."""
    try:
        data = PerformanceReport.model_validate_json(body)
    except ValidationError as error:
        raise ValueError('性能摘要需包含 requests、p95_ms、failure_rate、max_p95_ms 和 max_failure_rate。') from error
    metrics = [
        {'key': 'p95_ms', 'value': data.p95_ms, 'limit': data.max_p95_ms,
         'passed': data.p95_ms <= data.max_p95_ms},
        {'key': 'failure_rate', 'value': data.failure_rate, 'limit': data.max_failure_rate,
         'passed': data.failure_rate <= data.max_failure_rate},
    ]
    return {'requests': data.requests, 'passed': all(row['passed'] for row in metrics), 'metrics': metrics}
