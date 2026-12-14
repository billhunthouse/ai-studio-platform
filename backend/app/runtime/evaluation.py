"""Evaluate execution evidence against the planned identities, never observed result count."""
from collections import Counter


def evaluate(state):
    capabilities = state.get('plan', {}).get('capabilities', [])
    design = state.get('design', {})
    expected = []
    for kind, field in (('api', 'apiCases'), ('web', 'webCases')):
        if kind in capabilities or kind == 'web' and 'visual' in capabilities:
            expected.extend({'kind': kind, 'id': case['id']} for case in design.get(field, []))
    expected.extend({'kind': kind, 'id': kind} for kind in ('performance', 'security', 'visual') if kind in capabilities)
    execution = state.get('execution', {})
    results = [*execution.get('results', []), *state.get('toolResults', [])]
    planned_ids = [(r['kind'], r['id']) for r in expected]
    actual_ids = [(r.get('kind'), r.get('id')) for r in results]
    counts = Counter(r.get('outcome', 'unknown') for r in results)
    issues = []
    if not expected: issues.append('没有计划检查，不能判定通过')
    if len(set(planned_ids)) != len(planned_ids): issues.append('计划包含重复检查ID')
    if Counter(planned_ids) != Counter(actual_ids): issues.append('结果与计划不一致：缺失、重复或未知检查')
    if any(r.get('outcome') not in {'passed', 'failed', 'error'} for r in results): issues.append('结果包含未知或未执行状态')
    if any(r.get('outcome') != 'passed' for r in results) or len(results) < len(expected): issues.append('存在未通过或未执行的检查')
    if any(r['kind'] in {'api', 'web'} for r in expected) and execution.get('exitCode') != 0:
        issues.append('执行器退出码不是0或缺失')
    if state.get('review', {}).get('status') != 'pass': issues.append('设计评审未通过')
    if state.get('approval', {}).get('decision') != 'approved': issues.append('执行未经批准')
    if state.get('unverified'): issues.append('存在未验证的能力或证据')
    executed = len(set(actual_ids).intersection(planned_ids))
    passed = len({(r.get('kind'), r.get('id')) for r in results if r.get('outcome') == 'passed'}.intersection(planned_ids))
    return {'verdict': 'block' if issues else 'pass', 'planned': len(expected), 'executed': executed,
            'counts': dict(counts), 'results': results,
            'passRate': round(passed / len(expected) * 100, 2) if expected else None,
            'executionRate': round(executed / len(expected) * 100, 2) if expected else 0,
            'integrityIssues': issues, 'evaluation': {'version': 'evidence-contract-v1', 'expected': expected}}
