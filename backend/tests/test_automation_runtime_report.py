"""Report verification must compare observed identity to approved identity, not itself."""
from app.runtime import automation


def test_report_uses_approved_runner_and_script_identity(monkeypatch, tmp_path):
    captured = {}
    monkeypatch.setattr(automation.sandbox, 'output_root', lambda _: tmp_path)
    monkeypatch.setattr(automation.service, 'artifact', lambda *args, **kwargs: None)
    def evaluator(ir, oracles, observation, root, execution, manifest):
        captured.update(execution=execution, manifest=manifest)
        return {'finalStatus': 'INCONCLUSIVE', 'assertionResults': [], 'integrityIssues': ['identity mismatch']}
    monkeypatch.setattr(automation, 'evaluate', evaluator)
    state = {'run_id': 'run', 'request': {'prepared': {'ir': {'source_commit': 'source'}, 'oracles': [], 'usage': {}}},
        'execution': {'exitCode': 0, 'executor': {'imageId': 'observed-image'}, 'evidenceHashes': {}},
        'executionManifest': {'scripts': {'test_generated.py': 'approved-script'},
                              'executors': {'pytest': {'imageId': 'approved-image'}},
                              'assetHashes': {}, 'irHash': 'ir', 'oracleHash': 'oracle'},
        'scriptHash': 'observed-script', 'approval': {'decision': 'approved'}, 'environment': {}}
    result = automation.report(state)
    assert captured['manifest']['runnerImageId'] == 'approved-image'
    assert captured['execution']['runnerImageId'] == 'observed-image'
    assert captured['manifest']['scriptHash'] == 'approved-script'
    assert captured['execution']['scriptHash'] == 'observed-script'
    assert result['report']['finalStatus'] == 'INCONCLUSIVE'
