"""Read-only preparation preview; READY is a compilation state, never a verdict."""
from copy import deepcopy

from ..runtime.service import digest
from . import service
from .mapper import case_preconditions, expected_items

SOURCE_FIELDS = ('source', 'sourceTrust', 'sourceRequirementId', 'sourceRequirementVersionId',
                 'sourceRequirementVersion', 'sourceClaimRefs', 'sourceEvidenceRefs',
                 'sourceTestPointId', 'sourceTestPoint', 'requirementId', 'relatedRequirementIds')


def preview(db, pid, case_id, package_id, oracle_ids, test_data, credential_ref=None, intent=None):
    with db.no_autoflush:
        case = service._case(db, pid, case_id)
        result = {'status': 'NEEDS_REVIEW', 'caseId': case_id, 'caseVersion': case.get('version'),
            'caseHash': digest(case), 'source': {key: deepcopy(case[key]) for key in SOURCE_FIELDS if key in case},
            'original': {'steps': deepcopy(case.get('steps', [])), 'expected': deepcopy(case.get('expected'))},
            'gaps': [], 'usage': {'calls': 0, 'inputTokens': 0, 'outputTokens': 0}}
        gaps = result['gaps']

        def gap(code, field, message):
            gaps.append({'code': code, 'field': field, 'message': message})

        fixture = case.get('status') == 'authorized_fixture' and case.get('source') == 'authorized-acceptance-fixture'
        if not fixture and case.get('status') not in {'approved', '已审核', '通过'} and case.get('reviewStatus') not in {'approved', '已审核', '通过'}:
            gap('CASE_REVIEW_REQUIRED', 'status', '来源用例尚未审核，不能冻结自动化脚本。')
        if not case.get('version'):
            gap('CASE_VERSION_REQUIRED', 'version', '来源用例缺少版本。')
        for field, reader in [('preconditions', case_preconditions), ('expectedItems', expected_items)]:
            try:
                result['original'][field] = reader(case)
            except ValueError as exc:
                gap('SOURCE_FIELD_INVALID', field, str(exc))
        mapping = intent if intent is not None else case.get('automationIntent')
        if not isinstance(mapping, dict) or not mapping.get('steps') or not mapping.get('assertions'):
            gap('MAPPING_REQUIRED', 'intent', '缺少完整动作和断言映射；不按标题替换原测试目标。')
        if not package_id:
            gap('ASSET_PACKAGE_REQUIRED', 'packageId', '请选择由固定源码生成的资产包。')
        if not oracle_ids:
            gap('ORACLE_REQUIRED', 'oracleIds', '缺少独立批准的预期依据；预览不会创建或批准Oracle。')
        if gaps:
            return result
        try:
            _, ir, _, source = service.compile_case(db, pid, case_id, package_id, oracle_ids,
                                                   test_data, credential_ref, intent)
        except (LookupError, ValueError) as exc:
            gap('MAPPING_OR_CONTRACT_INVALID', 'intent', str(exc))
            return result
        return {**result, 'status': 'READY', 'ir': ir, 'irHash': digest(ir),
                'script': source, 'scriptHash': digest(source.encode())}
