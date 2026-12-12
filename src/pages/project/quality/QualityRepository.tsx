import { useEffect, useRef, useState } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { Card, Btn, Field, Input, Select, Textarea, Tag } from '@/components/ui';
import { repositoryTestingApi } from '@/api/repositoryTesting';
import { runtimeApi } from '@/api/runtime';
import type { Repo, RepositoryTestRun, RepositoryRuleDecision, RuntimeEnvironment } from '@/api/types';
import { downloadText } from '@/lib/download';

const statusLabels: Record<string, string> = { queued:'排队中', running:'处理中', completed:'产物已生成', failed:'失败', cancelled:'已取消', rejected:'已驳回' };

export function QualityRepository({ pid, canEdit, canReview }: { pid: string; canEdit: boolean; canReview: boolean }) {
  const api = repositoryTestingApi(pid); const navigate = useNavigate(); const [params, setParams] = useSearchParams();
  const selected = params.get('run') ?? ''; const [repos, setRepos] = useState<Repo[]>([]); const [runs, setRuns] = useState<RepositoryTestRun[]>([]);
  const [detail, setDetail] = useState<RepositoryTestRun | null>(null); const [repositoryId, setRepository] = useState('');
  const [ref, setRef] = useState(''); const [refs, setRefs] = useState<string[]>([]); const [scopes, setScopes] = useState('');
  const [focus, setFocus] = useState('');
  const [url, setUrl] = useState(''); const [name, setName] = useState(''); const [branch, setBranch] = useState('main');
  const [environments, setEnvironments] = useState<RuntimeEnvironment[]>([]); const [environmentId, setEnvironment] = useState('');
  const [rules, setRules] = useState<RepositoryRuleDecision[]>([]); const [note, setNote] = useState('');
  const [error, setError] = useState(''); const [message, setMessage] = useState(''); const [busy, setBusy] = useState(false);
  const current = useRef(selected); current.current = selected; const loaded = useRef('');
  const keys = useRef<Record<string, string>>({});
  const key = (intent: string) => keys.current[intent] ?? (keys.current[intent] = crypto.randomUUID());
  useEffect(() => {
    let live = true;
    const load = async () => {
      try {
        const [r, list, env, value] = await Promise.all([api.repos(), api.runs(), runtimeApi(pid).environments(), selected ? api.run(selected) : Promise.resolve(null)]);
        if (!live || current.current !== selected) return;
        setRepos(r); setRuns(list); setEnvironments(env); setDetail(value);
        if (value?.output.rules && loaded.current !== selected) {
          setRules(value.output.rules.map(rule => ({ id: rule.id, statement: rule.statement, basis: '' }))); loaded.current = selected;
        }
      } catch (e) { if (live) setError(String(e)); }
    };
    void load(); const timer = window.setInterval(() => void load(), 2500);
    return () => { live = false; window.clearInterval(timer); };
  }, [pid, selected]);
  useEffect(() => { setDetail(null); setRules([]); setNote(''); loaded.current = ''; }, [selected]);
  useEffect(() => {
    let live = true; setRefs([]); setRef('');
    if (repositoryId) void api.refs(repositoryId).then(value => { if (live) { setRefs(value.refs); setRef(value.refs[0] ?? value.head); } }).catch(e => { if (live) setError(String(e)); });
    return () => { live = false; };
  }, [pid, repositoryId]);
  async function act(fn: () => Promise<void>) { setBusy(true); setError(''); setMessage(''); try { await fn(); } catch (e) { setError(e instanceof Error ? e.message : String(e)); } finally { setBusy(false); } }
  const open = (id: string) => setParams({ run: id }); const output = detail?.output;
  const artifact = detail?.artifacts?.find(a => a.name === 'repository-result.json');
  const isProfile = output?.kind === 'repository-profile'; const approved = detail?.approval.decision === 'approved';
  const canApprove = !output?.validationIssues?.length && (!isProfile || rules.length === output?.rules?.length && rules.every(r => r.statement.trim().length >= 5 && r.basis.trim().length >= 5));
  return <div className="space-y-4">
    <Card title="仓库测试 · 固定版本的可信测试闭环"><p className="text-sm text-ink-600">1 接入与冻结 → 2 项目画像 → 3 确认规则 → 4 用例审核 → 5 审批执行 → 6 证据追溯。首版面向 Java/Spring 业务模块，可附带 Vue 源码；生成用例仅支持无凭据 GET。</p></Card>
    {error && <p role="alert" className="text-sm text-rose-700">{error}</p>}{message && <p role="status" className="text-sm">{message}</p>}
    <Card title="1 · 仓库与被测版本">
      <details><summary className="cursor-pointer text-sm">通过仓库地址接入</summary><form className="mt-3 grid gap-3 md:grid-cols-3" onSubmit={e => { e.preventDefault(); void act(async () => {
        const repo = await api.create(name, url, branch); await api.clone(repo.id); setMessage('仓库已登记并开始克隆，请在就绪后从下方选择。'); setName(''); setUrl('');
      }); }}>
        <Field label="仓库名称"><Input aria-label="仓库名称" required value={name} onChange={e => setName(e.target.value)} /></Field>
        <Field label="仓库地址"><Input aria-label="仓库地址" required value={url} onChange={e => setUrl(e.target.value)} /></Field>
        <Field label="克隆分支"><Input aria-label="克隆分支" required value={branch} onChange={e => setBranch(e.target.value)} /></Field>
        <p className="text-xs text-ink-500 md:col-span-3">私有仓库使用已有主机凭据；不要把密码或 Token 填入地址。接入仅克隆，不执行仓库脚本。</p>
        <Btn type="submit" loading={busy} disabled={!canEdit}>登记并克隆</Btn>
      </form></details>
      <form className="mt-4 space-y-3" onSubmit={e => { e.preventDefault(); void act(async () => {
        const input = scopes.split('\n').map(s => s.trim()).filter(Boolean); const intent = JSON.stringify({ repositoryId, ref, input, focus });
        const run = await api.profile(repositoryId, ref, input, key(intent), focus); open(run.id); setMessage('已固定提交及来源，画像任务已进入独立 Worker。');
      }); }}>
        <Field label="已接入仓库"><Select aria-label="已接入仓库" required value={repositoryId} onChange={e => setRepository(e.target.value)} opts={[{ label:'选择仓库', value:'' }, ...repos.map(r => ({ label:`${r.name} · ${r.status}`, value:r.id }))]} /></Field>
        <Field label="分支、Tag 或完整 Commit" hint="只分析已提交内容；提交时解析并冻结版本，不包含工作区修改。"><Input aria-label="被测版本" list="repository-refs" required value={ref} onChange={e => setRef(e.target.value)} /><datalist id="repository-refs">{refs.map(r => <option key={r} value={r} />)}</datalist></Field>
        <Field label="业务范围" hint="每行一个仓库相对文件或目录；最多40个文本文件、合计240KB。建议选择控制器、对应服务及Vue页面。"><Textarea aria-label="业务范围" required rows={3} value={scopes} onChange={e => setScopes(e.target.value)} className="w-full" /></Field>
        <Field label="测试关注点（可选）" hint="描述本次关注的接口或业务范围；这不是已确认需求。"><Input aria-label="测试关注点" value={focus} onChange={e => setFocus(e.target.value)} /></Field>
        <Btn type="submit" loading={busy} disabled={!canEdit || !repositoryId || !ref}>冻结版本并分析</Btn>
      </form>
    </Card>
    <Card title="仓库任务记录"><div className="max-h-64 space-y-2 overflow-auto">{runs.map(run => <button key={run.id} onClick={() => open(run.id)} className="block w-full rounded border border-line p-3 text-left text-sm"><Tag t={statusLabels[run.status] ?? run.status} /> {run.output.kind === 'repository-design' ? '用例设计' : '项目画像'} · {run.id.slice(-8)}</button>)}</div></Card>
    {detail && <Card title={isProfile ? '2–3 · 项目画像与规则确认' : '4–5 · 用例审核与执行'}><div className="space-y-4">
      <p className="break-all text-xs">运行 {detail.id} · {statusLabels[detail.status] ?? detail.status}</p>{detail.error && <p role="alert" className="text-rose-700">{detail.error}</p>}
      {!['completed','failed','cancelled','rejected'].includes(detail.status) && <Btn v="danger" disabled={!canEdit || busy} onClick={() => void act(async () => { await runtimeApi(pid).cancel(detail.id); setMessage('已请求取消'); })}>取消任务</Btn>}
      {['completed','failed','cancelled','rejected'].includes(detail.status) && <Btn v="secondary" disabled={!canEdit || busy} onClick={() => void act(async () => { const r = await runtimeApi(pid).retry(detail.id); open(r.id); setMessage('新版本运行已创建，原产物和审核保留。'); })}>创建新版本运行</Btn>}
      {output?.snapshot && <div className="space-y-2 text-sm"><p className="break-all">仓库 {output.snapshot.repositoryName} · {output.snapshot.ref}<br />固定提交 {output.snapshot.commit}<br />来源指纹 {output.snapshot.snapshotSha256}</p><p className="break-all">{output.snapshot.workingTreeChangesExcluded ? '已排除工作区未提交修改。' : '仅读取Git提交内容。'} 所选范围：{output.snapshot.scopes.join('、')}</p></div>}
      {output?.summary && <p className="text-sm">模型解释（尚需核对，不作为已确认事实）：{output.summary}</p>}{output?.profile && <p className="text-sm">{output.profile.files} 个来源文件 · {output.profile.springApis.length} 个识别接口 · {output.profile.entities.length} 个实体。{output.profile.scopeNote}</p>}
      {output?.upstream && <Link className="text-brand-600" to={`?run=${output.upstream.runId}`}>查看原始画像与已确认规则</Link>}
      {isProfile && output?.rules?.map((rule, index) => <div key={rule.id} className="space-y-2 rounded border border-line p-3">
        <p className="text-sm font-medium">{rule.id} · {approved ? '已确认规则' : '模型候选规则，尚未确认'}</p><p className="text-sm">原候选问题：{rule.question}</p>{approved && <div className="text-sm"><p>已确认预期：{detail.approval.rules?.find(r => r.id === rule.id)?.statement}</p><p>确认依据：{detail.approval.rules?.find(r => r.id === rule.id)?.basis}</p></div>}
        <p className="text-xs text-ink-500">来源：{rule.sourceIds.map(id => output.snapshot?.sources.find(s => s.id === id)?.path ?? id).join('、')}</p>
        {!detail.approval.decision && <><Field label="确认后的业务预期"><Textarea aria-label={`规则预期 ${index + 1}`} rows={2} className="w-full" value={rules[index]?.statement ?? rule.statement} onChange={e => setRules(r => r.map((v, i) => i === index ? { ...v, statement:e.target.value } : v))} /></Field><Field label="确认依据或问题答案"><Textarea aria-label={`规则依据 ${index + 1}`} rows={2} className="w-full" value={rules[index]?.basis ?? ''} onChange={e => setRules(r => r.map((v, i) => i === index ? { ...v, basis:e.target.value } : v))} /></Field></>}
      </div>)}
      {output?.design?.apiCases.map(c => <div key={c.id} className="rounded border border-line p-3 text-sm"><p>{c.title} · {c.method} {c.path} → HTTP {c.status}</p><p>规则 {c.ruleIds.join('、')}</p><pre className="mt-2 whitespace-pre-wrap break-all text-xs">{JSON.stringify(c.assertions, null, 2)}</pre></div>)}
      {!!output?.validationIssues?.length && <p role="alert" className="text-rose-700">不可批准：{output.validationIssues.join('；')}</p>}
      {detail.status === 'completed' && artifact && !detail.approval.decision && <div className="space-y-3"><Field label="审核说明"><Textarea aria-label="仓库审核说明" className="w-full" value={note} onChange={e => setNote(e.target.value)} /></Field><div className="flex gap-2">{(['approved','rejected'] as const).map(decision => <Btn key={decision} disabled={!canReview || busy || note.trim().length < 3 || (decision === 'approved' && !canApprove)} onClick={() => void act(async () => { const run = await api.review(detail.id, artifact.sha256, decision, note, isProfile ? rules : []); setDetail(run); setMessage('审核已保存；管理员自审会显式记录。'); })}>{decision === 'approved' ? '批准此版本' : '驳回此版本'}</Btn>)}</div></div>}
      {!!detail.approval.decision && <p className="text-sm">审核：{detail.approval.decision === 'approved' ? '已批准' : '已驳回'} · {detail.approval.mode === 'admin-self-override' ? '管理员自审例外已留痕' : '独立审核'}</p>}
      {approved && artifact && isProfile && <Btn disabled={!canEdit || busy} onClick={() => void act(async () => { const run = await api.design(detail.id, artifact.sha256, key('design-'+detail.id)); open(run.id); })}>依据确认规则生成用例</Btn>}
      {approved && artifact && !isProfile && <div className="space-y-2"><Field label="执行环境"><Select aria-label="仓库执行环境" value={environmentId} onChange={e => setEnvironment(e.target.value)} opts={[{ label:'选择已登记环境', value:'' }, ...environments.map(e => ({ label:e.name, value:e.id }))]} /></Field><p className="text-xs text-ink-500">创建执行后仍须批准冻结脚本与镜像。环境的部署版本尚未自动绑定源码，不将其标成已验证。</p><Link to={`/project/${pid}/quality/runtime`} className="text-sm text-brand-600">管理环境</Link><Btn disabled={!canEdit || busy || !environmentId} onClick={() => void act(async () => { const run = await api.execute(detail.id, artifact.sha256, environmentId, key('execute-'+detail.id+'-'+environmentId)); navigate(`/project/${pid}/quality/runtime?run=${run.id}`); })}>创建待审批执行</Btn></div>}
      {output?.snapshot && <details><summary className="cursor-pointer text-sm">查看冻结源码与全部原始证据</summary><pre className="max-h-96 overflow-auto whitespace-pre-wrap break-all text-xs">{JSON.stringify(detail, null, 2)}</pre><Btn v="ghost" onClick={() => downloadText(detail.id+'.json', JSON.stringify(detail, null, 2))}>导出来源与产物</Btn></details>}
    </div></Card>}
  </div>;
}
