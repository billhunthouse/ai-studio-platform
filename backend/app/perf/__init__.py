"""性能测试模块：场景配置 → k6 脚本 → 执行 → 实时指标 → SLA 判定与 AI 解读。

导入本包即注册 ``perf_run`` 执行器，使压测任务进入平台统一任务通道。
"""
from . import runner as _runner

_runner.register()

__all__ = ["runner"]
