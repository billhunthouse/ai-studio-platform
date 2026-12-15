# Design: 需求导航与评审可靠性

状态：JEV技术复评APPROVE（2026-12-12），原库不写、原服务不重启。

## 导航
复用React Router/Btn/Icon。RequirementList和Workbench用useSearchParams保存q/status及各页适用的tab/priority/owner，修改筛选replace历史，不新增全局状态。进入详情时通过location.state传returnTo（pathname+search+hash）及来源标签。详情顶部始终有返回按钮，只有同项目requirements或requirements-workbench路径可作为列表来源；无有效来源回项目requirements。拒绝外部URL、跨项目、协议相对、详情自循环来源。主子需求跳转保留列表来源，并可保留受限同项目父详情作为上一页；不得构造无限state链。浏览器后退仍正常，未提交表单不因返回机制而自动保存。

## 审批状态
将人工审批API改成显式pid参数封装，不依赖可变全局项目头。详情只获取一份人工审批状态，由专用hook/controller向卡片和摘要提供，按pid/rid重挂载或token取消保证迟到响应无效。读取失败为error，不是未提交；加载/失败时禁动作，卡片提供只读重试。操作互斥覆盖submit/comment/decision，操作中禁编辑意见避免清空新输入。错误inline且保留意见，409后只读刷新真实状态而不自动重发。成功只用服务端新状态更新时间线/摘要；提交进入待评审，不代替通过。

保留权限：项目开发者/管理员提交；评审者/管理员决策；项目成员评论。输入空提交说明合法；评论及驳回原因仍必填。前端角色未稳定或项目不符不可提交。

## 后端/环境
复用既有_requirement_in_project支持lock参数，所有审批写路径先锁需求父记录，再查/创建审批。避免首次创建竞态，并确保submit/decision/comment相互串行；读接口不加写锁。保留409语义、事件和审计事务。

标准启动增加统一的只读schema就绪检查，在uvicorn前检查requirements/requirement_approvals/requirement_approval_events/requirement_prd；缺失时清楚报告并失败退出，不执行任何新增DDL。不新建migration或fallback，不改表定义、不自动批准数据。backend/start.sh、scripts/start.sh、Dockerfile各实际入口复用同一检查；不改变现有Alembic流程、不回显凭据。仅本任务已明确识别的隔离automation_platform:55435运行既有migrate_requirement_approval.py和migrate_prd.py进行测试准备。原库仅只读核对，缺表仍需单独授权才可运行已有初始化，绝不随本次代码修复静默建表。

## 验证
导航与审批异步逻辑用已有Vitest测试；后端扩展test_requirement_approval.py及独立并发测试，用两连接验证一成功一409、仅一轮一事件，既有状态机/项目隔离回归。初始化验证直接使用已有DDL在专用测试库或隔离环境，不删除业务表。浏览器仅在独立合成需求上提交，保留截图/API响应，不输出秘密或生成额外正式报告。
