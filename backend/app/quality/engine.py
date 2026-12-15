"""Deterministic tools used by the quality controller."""
import hashlib
import itertools
import json
import re
from collections import Counter
from pathlib import Path

from jsonschema import Draft202012Validator
from referencing import Registry, Resource
from referencing.jsonschema import DRAFT202012

ROOT = Path(__file__).resolve().parent / 'skills'
OUTPUT = json.loads((ROOT / 'output.schema.json').read_text(encoding='utf-8'))
AGENTS = {
    'requirement': '需求评审', 'design': '产品设计评审', 'architecture': '架构评审',
    'analysis': '测试分析', 'cases': '用例生成', 'automation': '自动化生成',
    'execution': '执行诊断', 'evaluation': 'AI 评测',
    'security-performance': '安全与性能', 'governance': '质量治理',
}


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8'))


def load_catalog():
    catalog = {}
    for manifest in sorted(ROOT.glob('*/skill.json')):
        skill = read_json(manifest)
        skill['schema'] = read_json(manifest.parent / skill['input_schema'])
        skill['schema']['$id'] = manifest.parent.name + '/' + skill['input_schema']
        Draft202012Validator.check_schema(skill['schema'])
        skill['examples'] = read_json(manifest.parent / 'cases.json')
        skill['guide'] = (manifest.parent / 'SKILL.md').read_text(encoding='utf-8')
        catalog[skill['id']] = skill
    return catalog


CATALOG = load_catalog()
GROUPED_MEMBERS = {member for skill in CATALOG.values() for member in skill.get('members', [])}
MARKET_SKILLS = [skill for key, skill in CATALOG.items() if key not in GROUPED_MEMBERS]


def result(summary, status='pass', findings=(), artifacts=()):
    return dict(summary=summary, status=status, findings=list(findings), artifacts=list(artifacts))


def finding(rule, evidence, action, severity='warning'):
    return dict(rule=rule, evidence=evidence, action=action, severity=severity)


def artifact(name, content, media_type='application/json'):
    return dict(name=name, content=content, media_type=media_type)


def skill_digest(skill):
    """Skill 内容哈希：覆盖清单、规则、输入 Schema 与指南，用于运行记录的版本锁定（Q-22）。"""
    material = json.dumps({
        'id': skill['id'], 'version': skill['version'], 'tool': skill['tool'], 'agent': skill['agent'],
        'rules': skill.get('rules', []), 'members': skill.get('members', []),
        'schema': skill['schema'], 'guide': skill['guide'],
    }, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
    return hashlib.sha256(material.encode('utf-8')).hexdigest()


CATALOG_DIGESTS = {key: skill_digest(skill) for key, skill in CATALOG.items()}


def quality_registry():
    """从受控技能目录解析本地 JSON Schema，不发起远程 Schema 请求。"""
    resources = []
    for path in ROOT.rglob('*.json'):
        if path.name == 'cases.json':
            continue
        content = read_json(path)
        content['$id'] = path.relative_to(ROOT).as_posix()
        resources.append((content['$id'], Resource.from_contents(content, default_specification=DRAFT202012)))
    return Registry().with_resources(resources)


QUALITY_REGISTRY = quality_registry()


def id_findings(rule, ids, action, severity='warning', limit=50):
    """按编号逐条给证据；超过 limit 条时折叠为一条汇总，避免超出输出契约的 findings 上限。"""
    rows = [finding(rule, name, action, severity) for name in ids[:limit]]
    if len(ids) > limit:
        rows.append(finding(rule, f'另有 {len(ids) - limit} 条未逐条列出', action, severity))
    return rows


def script_manifest(kind):
    """脚本制品的状态说明（Q-26）：模板脚本默认是草稿，不能当作已验证的自动化用例。"""
    return artifact('script-manifest.json', {
        'kind': kind, 'status': 'draft', 'executable': False,
        'reason': '模板脚本未经人工复核，也未在隔离执行器中真实运行，不能标记为已验证用例。',
        'requires': ['人工复核脚本内容与断言', '登记到自动化模块并在隔离执行器真实执行', '执行通过并留存证据'],
        'lifecycle': ['draft', 'needs_review', 'executable', 'verified'],
    })


def text_review(data, skill):
    body = data['text']
    findings = []
    for rule in skill['rules']:
        match = re.search(rule['pattern'], body, re.IGNORECASE)
        if bool(match) == rule['on_match']:
            evidence = match.group() if match else '提交的文本中未识别到规则所需的信号。'
            findings.append(finding(rule['id'], evidence, rule['action']))
    return result('文本规则检查已完成，结论需结合原始材料复核。', 'review' if findings else 'pass', findings)


def test_scope(data):
    missing = sorted(set(data['changed']) - set(data['covered']))
    findings = [finding('覆盖缺口', name, '添加回归场景并关联证据。') for name in missing]
    return result(f'检查 {len(set(data["changed"]))} 个变更域。', 'review' if findings else 'pass',
                  findings, [artifact('回归范围.json', sorted(set(data['changed'])))])


def equivalence(data):
    overlap = sorted(set(data['valid']) & set(data['invalid']))
    groups = {name: list(dict.fromkeys(data[name])) for name in ('valid', 'invalid')}
    findings = [finding('分类互斥', item, '明确代表值所属的单一等价类。') for item in overlap]
    return result('已保留每个输入分组的代表值。', 'review' if findings else 'pass',
                  findings, [artifact('等价类.json', groups)])


def boundary(data):
    low, high = data['minimum'], data['maximum']
    if high < low:
        return result('上限低于下限。', 'block', [finding('区间有效性', f'{low} > {high}', '修正上下限。')])
    values = sorted({low - 1, low, low + 1, high - 1, high, high + 1})
    return result('已生成闭区间边界及邻值。', artifacts=[
        artifact('边界值.json', [{'value': v, 'valid': low <= v <= high} for v in values])])


def decision_table(data):
    conditions = data['conditions']
    combinations = set(itertools.product([False, True], repeat=len(conditions)))
    seen = {}
    findings = []
    for row in data['rows']:
        key = tuple(row['when'])
        if key not in combinations:
            findings.append(finding('条件数量', str(key), '为每个条件提供一个布尔值。'))
        elif key in seen:
            rule = '规则冲突' if seen[key] != row['then'] else '规则重复'
            findings.append(finding(rule, str(dict(zip(conditions, key))), '保留唯一的结果。'))
        else:
            seen[key] = row['then']
    for key in sorted(combinations - set(seen)):
        findings.append(finding('缺少条件组合', str(dict(zip(conditions, key))), '定义该组合的结果。'))
    return result('已核对条件组合与动作。', 'review' if findings else 'pass', findings)


def case_drafts(data):
    negative = 'constraints' in data
    rows = data['constraints'] if negative else data['criteria']
    duplicates = [name for name, hits in Counter(row['id'] for row in rows).items() if hits > 1]
    findings = [finding('来源 ID 重复', name, '明确来源与版本后重新生成。') for name in duplicates]
    drafts = []
    for index, row in enumerate(rows, 1):
        expected = row['expected_error'] if negative else row['expectation']
        steps = row.get('steps', [])
        precondition = row.get('precondition', '')
        if not steps or not precondition:
            findings.append(finding('复现条件不完整', row['id'], '补齐前置条件与有序操作步骤。'))
        drafts.append(dict(id=f'TC-{index:03}', source=row['id'], expected=expected,
                           input=row.get('invalid_input'), precondition=precondition,
                           steps=steps, review='pending'))
    return result(f'生成 {len(drafts)} 条待评审用例草案。', 'review' if findings else 'pass',
                  findings, [artifact('用例草案.json', drafts)])


def synthetic_data(data):
    prefix = data['prefix']
    rows = [dict(id=f'{prefix}-{i:03}', email=f'{prefix.lower()}{i}@example.invalid', name=f'虚拟用户{i}')
            for i in range(1, data['count'] + 1)]
    return result(f'已生成 {len(rows)} 条合成记录。', artifacts=[artifact('合成数据.json', rows)])


def api_script(data):
    path, status = data['path'], data['expected_status']
    code = (
        'import os\nfrom urllib.error import HTTPError\nfrom urllib.request import urlopen\n\n\n'
        'def test_read_endpoint():\n'
        f'    url = os.environ["TESTFORGE_BASE_URL"].rstrip("/") + {path!r}\n'
        '    try:\n        with urlopen(url, timeout=5) as response:\n'
        '            actual = response.status\n    except HTTPError as error:\n'
        '        actual = error.code\n        error.close()\n'
        f'    assert actual == {status}\n'
    )
    return result('已生成 pytest 脚本制品（草稿，需人工复核并真实执行验证后方可视为可执行用例）。',
                  artifacts=[artifact('test_endpoint.py', code, 'text/plain'), script_manifest('api')])


def playwright_script(data):
    path = json.dumps(data['path'])
    label = json.dumps(data['visible_text'], ensure_ascii=False)
    code = (
        "import { test, expect } from '@playwright/test';\n\n"
        "test('page displays expected content', async ({ page }) => {\n"
        "  const base = process.env.TESTFORGE_BASE_URL;\n"
        "  if (!base) throw new Error('Provide TESTFORGE_BASE_URL');\n"
        f"  await page.goto(new URL({path}, base).href);\n"
        f"  await expect(page.getByText({label}, {{ exact: true }})).toBeVisible();\n"
        "});\n"
    )
    return result('已生成 Playwright 脚本制品（草稿，需人工复核并真实执行验证后方可视为可执行用例）。',
                  artifacts=[artifact('visibility.spec.js', code, 'text/plain'), script_manifest('playwright')])


def classify(data):
    log = data['log']
    detectors = {'断言': r'AssertionError|assertion failed|expected.+(?:actual|got)',
                 '超时': r'TimeoutError|timed out|超时',
                 '基础设施': r'ECONNREFUSED|ENOSPC|DNS|连接拒绝'}
    hits = [name for name, regex in detectors.items() if re.search(regex, log, re.IGNORECASE)]
    findings = [] if len(hits) == 1 else [
        finding('分类信号', '、'.join(hits) or '未匹配分类信号', '补充结构化日志或人工分类。')]
    return result('候选分类：' + ('、'.join(hits) or '待确认'), 'review' if findings else 'pass',
                  findings, [artifact('失败分类.json', {'candidates': hits})])


def root_cause(data):
    evidence = f'基线：{data["baseline"]}\n观察：{data["observed"]}\n同期变更：{data["first_change"]}'
    if data['baseline'].strip() == data['observed'].strip():
        return result('此观测点未体现差异。', 'block',
                      [finding('差异证据', evidence, '补充同环境、同输入下可复现的差异与时间线。')])
    return result('发现同期差异，根因待验证。', 'review',
                  [finding('根因验证', evidence, '对照最小变更实验，记录可否稳定复现差异。')])


def flaky(data):
    counts = Counter(data['outcomes'])
    findings = []
    if len(counts) > 1:
        findings.append(finding('重复执行不稳定', f'{data["test_id"]} · {data["revision"]} · {data["environment"]}',
                                '检查共享状态、时序等待与环境依赖。'))
    return result(f'通过 {counts["passed"]} 次，失败 {counts["failed"]} 次。',
                  'review' if findings else 'pass', findings)


def evaluation_report(title, rows):
    findings = [finding(f'样本 {i}', json.dumps(row, ensure_ascii=False), '复核样本与参考标注。')
                for i, row in enumerate(rows, 1) if not row['passed']]
    return result(f'{title} · {len(rows) - len(findings)}/{len(rows)} 达标。',
                  'review' if findings else 'pass', findings, [artifact('评测明细.json', rows)])


def prompt_eval(data):
    rows = []
    for sample in data['samples']:
        normalized = ' '.join(sample['response'].casefold().split())
        missing = [s for s in sample['required'] if ' '.join(s.casefold().split()) not in normalized]
        rows.append({'passed': not missing, 'missing': missing})
    return evaluation_report('提示词包含项检查', rows)


def rag_eval(data):
    """规则化检索检查（只核对 ID 命中，不判断语义忠实度）；relevant 为空时按不通过处理，避免除零。"""
    rows = []
    for sample in data['samples']:
        relevant = set(sample['relevant'])
        retrieved = sample['retrieved'][:data['k']]
        hits = len(relevant.intersection(retrieved))
        rows.append(dict(passed=bool(relevant) and hits == len(relevant),
                         recall=round(hits / len(relevant), 4) if relevant else 0.0,
                         precision=round(hits / len(retrieved), 4) if retrieved else 0,
                         retrieved=retrieved, missed=sorted(relevant - set(retrieved))))
    return evaluation_report('检索评测（规则化 ID 命中检查）', rows)


def agent_eval(data):
    rows = [{**sample, 'passed': sample['expected_tools'] == sample['observed_tools'] and sample['goal_met']}
            for sample in data['samples']]
    return evaluation_report('Agent 轨迹评测', rows)


def defect_risk(data):
    opened = [item for item in data['defects'] if not item['resolved']]
    findings = [finding('开放缺陷', f'{item["id"]} · {item["severity"]}', '修复或提交人工风险裁决。',
                        'critical' if item['severity'] == 'critical' else 'warning') for item in opened]
    counts = dict(Counter(item['severity'] for item in opened))
    status = 'block' if counts.get('critical') else ('review' if opened else 'pass')
    return result(f'开放缺陷 {len(opened)} 项。', status, findings, [artifact('缺陷风险.json', counts)])


def quality_report(data):
    """汇总执行记录，区分四种口径（Q-07）：

    - ``pass_rate``：计划通过率 = passed / planned（保守口径，发布门禁使用）；
    - ``executed_pass_rate``：已执行通过率 = passed / executed；
    - ``execution_rate``：执行覆盖率 = executed / planned；
    - ``skip_rate``：跳过率 = skipped / planned。
    """
    executions = data['executions']
    ids = [row['id'] for row in executions]
    failed = [row['id'] for row in executions if row['outcome'] == 'failed']
    errors = [row['id'] for row in executions if row['outcome'] == 'error']
    skipped = [row['id'] for row in executions if row['outcome'] == 'skipped']
    duplicates = sorted(name for name, hits in Counter(ids).items() if hits > 1)
    planned = len(ids)
    executed = planned - len(skipped)
    passed = planned - len(failed) - len(errors) - len(skipped)

    def rate(numerator, denominator):
        return round(100 * numerator / denominator, 2) if denominator and not duplicates else None

    findings = [finding('重复执行编号', name, '提交唯一的执行记录或用例结果编号。') for name in duplicates]
    if not planned:
        findings.append(finding('执行记录', '没有导入记录', '导入实际执行结果。'))
    findings.extend(id_findings('执行失败', failed, '关联失败诊断与缺陷。'))
    findings.extend(id_findings('执行错误', errors, '排查环境或脚本错误后重跑。'))
    findings.extend(id_findings('跳过用例', skipped, '记录跳过原因；关键用例不应被跳过。'))
    metrics = dict(
        total=planned, planned=planned, executed=executed, passed=passed,
        failed=failed, errors=errors, skipped=skipped,
        counts=dict(planned=planned, executed=executed, passed=passed, failed=len(failed),
                    error=len(errors), skipped=len(skipped)),
        pass_rate=rate(passed, planned), executed_pass_rate=rate(passed, executed),
        execution_rate=rate(executed, planned), skip_rate=rate(len(skipped), planned),
    )
    return result(f'汇总 {planned} 条执行记录：通过 {passed}、失败 {len(failed)}、错误 {len(errors)}、'
                  f'跳过 {len(skipped)}。', 'review' if findings else 'pass',
                  findings, [artifact('质量报告.json', metrics)])


GATE_SOURCES = ('quality-report-generation', 'defect-risk-analysis')


def release_gate(data, upstream):
    """发布门禁（Q-08）：上游报告必须唯一、已审批、非阻断；通过率与执行覆盖率均按阈值判定；审批证据写入制品。"""
    findings, sources, approvals = [], {}, []
    for skill_id in GATE_SOURCES:
        matches = [run for run in upstream if run['skill'] == skill_id]
        rule = 'quality-report' if skill_id == 'quality-report-generation' else 'defect-risk'
        if len(matches) != 1 or matches[0]['review'] != 'approved':
            findings.append(finding(rule, '缺少唯一且已审批的上游报告', '关联并审批所需报告。', 'critical'))
            continue
        run = matches[0]
        if run['result']['status'] == 'block':
            findings.append(finding(rule, '上游报告自身状态为阻断', '先处理上游报告中的阻断项。', 'critical'))
        sources[skill_id] = run['result']['artifacts'][0]['content']
        approvals.append(dict(skill=skill_id, runId=run.get('id'), skillVersion=run.get('version'),
                              createdBy=run.get('createdBy'), reviewer=run.get('reviewer'),
                              reviewedAt=run.get('reviewedAt'), reviewMode=run.get('reviewMode', 'independent')))
    minimum_execution = data.get('minimum_execution_rate', 100)
    report = sources.get('quality-report-generation')
    if report:
        rate = report['pass_rate']
        if rate is None or rate < data['minimum_pass_rate']:
            findings.append(finding('pass-rate', f'实际 {rate}，要求 {data["minimum_pass_rate"]}%',
                                    '补足有效执行证据或提高通过率。', 'critical'))
        execution_rate = report.get('execution_rate')
        if execution_rate is None or execution_rate < minimum_execution:
            findings.append(finding('execution-rate', f'执行覆盖率 {execution_rate}，要求 {minimum_execution}%',
                                    '被跳过或未执行的用例不能计入质量结论；补跑或明确豁免。', 'critical'))
    if sources.get('defect-risk-analysis', {}).get('critical', 0):
        findings.append(finding('critical-defect', '存在开放关键缺陷', '解决关键缺陷并重做风险评估。', 'critical'))
    evidence = dict(thresholds=dict(minimum_pass_rate=data['minimum_pass_rate'],
                                    minimum_execution_rate=minimum_execution),
                    approvals=approvals, sources=sorted(sources))
    return result('发布门禁判定完成。', 'block' if findings else 'pass', findings,
                  [artifact('发布门禁判定.json', evidence)])


TOOLS = {
    'test-scope-analysis': test_scope, 'equivalence-partitioning': equivalence,
    'boundary-value-analysis': boundary, 'decision-table-analysis': decision_table,
    'test-case-generation': case_drafts, 'negative-test-generation': case_drafts,
    'test-data-generation': synthetic_data, 'api-test-generation': api_script,
    'playwright-script-generation': playwright_script, 'failure-classification': classify,
    'bug-root-cause-analysis': root_cause, 'flaky-test-analysis': flaky,
    'prompt-evaluation': prompt_eval, 'rag-evaluation': rag_eval, 'agent-evaluation': agent_eval,
    'defect-risk-analysis': defect_risk, 'quality-report-generation': quality_report,
}


def combined_review(skill, data):
    checks, findings = [], []
    for key in skill['members']:
        member = CATALOG[key]
        review = text_review(data, member)
        checks.append(dict(skill=key, version=member['version'], title=member['title'],
                           status=review['status'], findings=review['findings']))
        for item in review['findings']:
            findings.append({**item, 'rule': member['title'] + ' · ' + item['rule']})
    answer = result(f'已执行 {len(checks)} 项评审，发现 {len(findings)} 个待复核项。',
                    'review' if findings else 'pass', findings, [artifact('评审清单.json', checks)])
    if skill['id'] == 'requirements-review':
        from .business import requirement_score
        scoring = requirement_score(data['text'])
        answer['artifacts'].append(artifact('评分与校准.json', scoring))
        answer['summary'] += f' 本地规则初评分 {scoring["score"]}/100（{scoring["grade"]}）。'
    return answer


def combined_cases(data):
    cases, findings = [], []
    for field, label in [('criteria', '正向'), ('constraints', '负向')]:
        if field not in data:
            continue
        output = case_drafts({field: data[field]})
        findings.extend(output['findings'])
        for case in output['artifacts'][0]['content']:
            cases.append({**case, 'id': f'TC-{len(cases) + 1:03}', 'type': label})
    analyses = []
    status = 'review' if findings else 'pass'
    for field, method in [('scope', 'test-scope-analysis'), ('partitions', 'equivalence-partitioning'),
                          ('interval', 'boundary-value-analysis'), ('decision', 'decision-table-analysis')]:
        if field not in data:
            continue
        group = data[field]
        check = TOOLS[method](group)
        analyses.append(dict(method=method, status=check['status'], findings=check['findings'],
                             artifacts=check['artifacts']))
        if check['status'] != 'pass':
            if status != 'block':
                status = check['status']
            findings.append(finding(CATALOG[method]['title'], check['findings'][0]['evidence'],
                                    '查看测试分析报告中的明细并修订输入。'))
            continue
        if field == 'scope':
            continue
        if field == 'decision':
            points = [(dict(zip(group['conditions'], row['when'])), row['caseType'], row['then'])
                      for row in group['rows']]
        else:
            if field == 'partitions':
                groups = check['artifacts'][0]['content']
                values = [(value, label == 'valid') for label, items in groups.items() for value in items]
            else:
                values = [(row['value'], row['valid']) for row in check['artifacts'][0]['content']]
            points = [(value, '正向' if valid else '负向',
                       group['validExpected'] if valid else group['invalidExpected']) for value, valid in values]
        for value, label, expected in points:
            cases.append(dict(id=f'TC-{len(cases) + 1:03}', type=label, source=group['source'],
                              method=method, precondition=group['precondition'], input={group['field']: value},
                              steps=[group['action']], expected=expected, review='pending'))
    artifacts = [artifact('正反向用例集.json', cases)]
    if analyses:
        artifacts.append(artifact('测试分析报告.json', analyses))
    if not cases and status == 'pass':
        status = 'review'
        findings.append(finding('用例设计', '仅提供了范围清单', '补充代表值、判定规则或验收标准以生成用例。'))
    return result(f'执行 {len(analyses)} 项测试分析，生成 {len(cases)} 条待评审用例。', status, findings, artifacts)


def execute(skill_id, data, upstream=()):
    skill = CATALOG[skill_id]
    Draft202012Validator(skill['schema'], registry=QUALITY_REGISTRY).validate(data)
    if skill['tool'] == 'text_review':
        answer = text_review(data, skill)
    elif skill['tool'] == 'combined-review':
        answer = combined_review(skill, data)
    elif skill['tool'] == 'combined-cases':
        answer = combined_cases(data)
    elif skill['tool'] in {'impact-case-generation', 'automation-lifecycle',
                           'defect-intelligence', 'defect-draft'}:
        from . import business
        answer = getattr(business, skill['tool'].replace('-', '_'))(data)
    elif skill_id == 'release-readiness-check':
        answer = release_gate(data, upstream)
    else:
        answer = TOOLS[skill['tool']](data)
    OUTPUT_VALIDATOR.validate(answer)
    return answer


OUTPUT_VALIDATOR = Draft202012Validator(OUTPUT)
