import { useRef, useState } from "react"
import { useLocation, useNavigate, useSearchParams } from "react-router-dom"
import { prdApi, requirementsApi } from "@/api"
import type { Requirement, RequirementReview } from "@/api/types"
import { useAsync } from "@/hooks/useAsync"
import { useApp } from "@/store/app"
import { confirmDelete } from "@/lib/confirm"
import {
  Btn,
  Card,
  Field,
  Icon,
  Input,
  Modal,
  Select,
  StatTip,
  Textarea,
  Toolbar,
} from "@/components/ui"
import { MineModal } from "./requirement/MineModal"
import { ReviewOverviewModal } from "./requirement/ReviewOverviewModal"
import { DocsTab } from "./requirement/DocsTab"
import { ModulesTab } from "./requirement/ModulesTab"
import { cx } from "@/lib/cx"
import { requirementEntryState, requirementFilterParams } from "./requirement/navigation"

const STATUSES = [
  "全部状态",
  "待解析",
  "解析中",
  "已解析",
  "待评审",
  "已完成",
  "已驳回",
]

export function RequirementList() {
  const { data, setData, reload, loading } = useAsync(
    () => requirementsApi.list(),
    [],
    [] as Requirement[],
  )
  const { data: cover } = useAsync(
    () => prdApi.coverage().catch(() => null),
    [],
    null as {
      requirementCoverage: number
      verifiedCoverage: number
      detail: {
        withCase: number
        verified: number
        caseTotal: number
        caseNotRun: number
      }
    } | null,
  )
  const {
    data: reviews,
    setData: setReviews,
    reload: reloadReviews,
  } = useAsync(
    () => requirementsApi.reviewResults().catch(() => []),
    [],
    [] as RequirementReview[],
  )
  const { projectId, addTask, toast } = useApp()
  const navigate = useNavigate()
  const location = useLocation()
  const [params, setParams] = useSearchParams()
  const tab = params.get("tab") === "modules" ? "modules" : "docs"
  const [open, setOpen] = useState(false)
  const [uploadOpen, setUploadOpen] = useState(false)
  const [mineOpen, setMineOpen] = useState(false)
  const [overviewOpen, setOverviewOpen] = useState(false)
  const [reviewing, setReviewing] = useState(false)
  const query = params.get("q") || ""
  const status = params.get("status") || "全部状态"
  const setQuery = (q: string) => setParams(current => requirementFilterParams(current, { q }), { replace: true })
  const setStatus = (status: string) => setParams(current => requirementFilterParams(current, { status }), { replace: true })
  const [form, setForm] = useState({
    title: "",
    priority: "P1" as Requirement["priority"],
    owner: "",
    description: "",
  })
  const [uploadTitle, setUploadTitle] = useState("")
  const [files, setFiles] = useState<File[]>([])
  const [autoSplit, setAutoSplit] = useState(true)
  const [busy, setBusy] = useState(false)
  const fileRef = useRef<HTMLInputElement>(null)

  const roots = data.filter((item) => !item.parentId)
  const childrenOf = (parentId: string) =>
    data.filter((item) => item.parentId === parentId)
  const moduleRoots = roots.filter((root) => childrenOf(root.id).length > 0)
  const standaloneRoots = roots.filter(
    (root) => childrenOf(root.id).length === 0,
  )
  const matches = (item: Requirement) =>
    (status === "全部状态" || item.status === status) &&
    (!query || item.title.includes(query) || item.id.includes(query))
  const isFiltering = query.trim() !== "" || status !== "全部状态"

  const setTab = (next: "docs" | "modules") => {
    setParams(
      (prev) => {
        const copy = new URLSearchParams(prev)
        copy.set("tab", next)
        return copy
      },
      { replace: true },
    )
  }

  const goDetail = (id: string) =>
    navigate(`/project/${projectId}/requirements/${encodeURIComponent(id)}`, { state: requirementEntryState(location, projectId) })

  const create = async () => {
    if (!form.title.trim()) {
      toast("请输入需求名称")
      return
    }
    try {
      const requirement = await requirementsApi.create(form)
      setData([requirement, ...data])
      setOpen(false)
      setForm({ title: "", priority: "P1", owner: form.owner, description: "" })
      toast(`需求 ${requirement.id} 已创建`)
    } catch (err) {
      toast(err instanceof Error ? err.message : "创建失败")
    }
  }

  const upload = async () => {
    if (files.length === 0) {
      toast("请选择至少一个文件")
      return
    }
    setBusy(true)
    try {
      const requirement = await addTask(
        `需求文档解析 · ${files.length} 个文件`,
        "解析",
        () => requirementsApi.upload(files, uploadTitle),
      )
      if (!requirement) return
      setUploadOpen(false)
      setFiles([])
      setUploadTitle("")
      await reload()
      if (autoSplit) {
        try {
          await requirementsApi.split(requirement.id)
          toast("文档已解析，已生成子需求草案")
        } catch (err) {
          toast(
            err instanceof Error ? err.message : "自动拆分失败，可在详情页重试",
          )
        }
      } else {
        toast("文档已上传并解析")
      }
      goDetail(requirement.id)
    } catch (err) {
      toast(err instanceof Error ? err.message : "上传失败")
    } finally {
      setBusy(false)
    }
  }

  const remove = async (ids: string[]) => {
    const names = ids.map(
      (id) => data.find((item) => item.id === id)?.title ?? id,
    )
    if (
      !confirmDelete(
        names.length > 1
          ? `${names[0]} 等 ${names.length} 项（含文档与代码挖掘两个来源）`
          : names[0],
      )
    )
      return
    try {
      for (const id of ids) await requirementsApi.remove(id)
      setData(data.filter((item) => !ids.includes(item.id)))
      toast("需求已删除")
    } catch (err) {
      toast(err instanceof Error ? err.message : "删除失败")
    }
  }

  const subCount = data.filter((item) => item.parentId).length

  // 质量评估概览（取每条需求最新一次评估的分数）
  const latestByReq = new Map<string, RequirementReview>()
  for (const r of reviews) {
    if (!latestByReq.has(r.requirementId)) latestByReq.set(r.requirementId, r)
  }
  const reviewedCount = latestByReq.size
  const scored = [...latestByReq.values()].map((r) => r.score)
  const avgScore = scored.length
    ? Math.round(scored.reduce((a, b) => a + b, 0) / scored.length)
    : null
  const needFixCount = scored.filter((s) => s < 60).length

  const runBatchReview = async () => {
    if (
      !window.confirm(
        "将评估本项目的全部主需求（会调用模型，耗时较长），确定继续？",
      )
    )
      return
    setReviewing(true)
    try {
      const res = await requirementsApi.review()
      if (res.async) {
        toast(`已启动后台评估（${res.total} 条主需求），进度见任务悬浮窗`)
        setOverviewOpen(false)
      } else {
        await reloadReviews()
        toast("质量评估完成")
      }
    } catch (e) {
      toast(e instanceof Error ? e.message : "评估失败")
    } finally {
      setReviewing(false)
    }
  }

  const runBatchEnrich = async () => {
    if (
      !window.confirm(
        "将基于评估整改建议，批量补全全部主需求的业务规则与验收标准（会调用模型，耗时较长），确定继续？",
      )
    )
      return
    try {
      const res = await requirementsApi.enrich()
      if (res.async) {
        toast(`已启动后台补全（${res.total} 条主需求），进度见任务悬浮窗`)
      } else {
        toast("需求补全完成")
      }
    } catch (e) {
      toast(e instanceof Error ? e.message : "补全失败")
    }
  }

  return (
    <>
      <Card>
        <div className="mb-5 grid gap-3 sm:grid-cols-2 xl:grid-cols-7">
          {[
            ["业务模块", moduleRoots.length, "按主需求分组", "口径：有子需求的顶层需求数。说明：业务模块按主需求分组组织，一个主需求即一个模块。"],
            ["独立需求", standaloneRoots.length, "文档或单条需求", "口径：无子需求的顶层需求数（独立需求文档或单条需求）。"],
            ["子需求", subCount, "已拆分的功能点", "口径：AI 拆分或手工建立的子需求（功能点）总数。"],
            ["需求总数", data.length, "当前项目范围", "口径：当前项目需求记录总数（含主需求与子需求），实时统计。"],
            [
              "需求覆盖率",
              cover ? `${Math.round(cover.requirementCoverage * 100)}%` : "—",
              cover
                ? `已验证 ${Math.round(cover.verifiedCoverage * 100)}% · ${cover.detail.caseNotRun}/${cover.detail.caseTotal} 条用例未执行`
                : "点击查看覆盖缺口",
              "口径：已关联用例的需求 ÷ 需求总数；已验证 = 有用例执行通过的需求占比。说明：详细口径与缺口清单点击进入「需求覆盖率」页。",
            ],
            [
              "质量评估",
              avgScore != null ? `${avgScore} 分` : "—",
              reviewedCount > 0
                ? `已评估 ${reviewedCount} 条 · 需整改 ${needFixCount}`
                : "点击批量评估全部需求",
              "口径：已评估需求最新一次评估分的均值（0-100 分，四维度评估）。说明：需整改 = 最新评分 <60 分的需求条数。",
            ],
            [
              "补全规则",
              needFixCount > 0 ? `${needFixCount} 条` : "—",
              "基于评估建议补全业务规则与验收标准",
              "口径：质量评估中评分 <60 分的需求条数。说明：点击后按评估建议批量补全业务规则与验收标准，补全结果为草稿需人工确认。",
            ],
          ].map(([label, value, hint, tip]) => {
            const clickable =
              label === "需求覆盖率" ||
              label === "质量评估" ||
              label === "补全规则"
            return (
              <button
                key={String(label)}
                type="button"
                disabled={!clickable}
                onClick={() => {
                  if (!clickable) return
                  if (label === "需求覆盖率")
                    navigate(`/project/${projectId}/requirements-coverage`)
                  else if (label === "质量评估") setOverviewOpen(true)
                  else void runBatchEnrich()
                }}
                className={cx(
                  "rounded-xl border px-4 py-3 text-left transition-colors",
                  clickable
                    ? "border-brand-200 bg-brand-50/50 hover:border-brand-300 hover:bg-brand-50"
                    : "border-line bg-ink-50/60",
                )}
              >
                <div className="flex items-start justify-between gap-2">
                  <div className="flex items-center gap-1 text-[11px] font-medium text-ink-500">
                    {label}
                    {typeof tip === "string" && tip ? <StatTip text={tip} /> : null}
                  </div>
                  <Icon
                    name={
                      label === "需求覆盖率"
                        ? "activity"
                        : label === "质量评估"
                          ? "shield"
                          : label === "补全规则"
                            ? "sparkles"
                            : "folder"
                    }
                    size={14}
                    className={clickable ? "text-brand-400" : "text-ink-300"}
                  />
                </div>
                <div className="mt-1 tabular-nums text-[22px] font-semibold leading-none tracking-[-0.03em] text-ink-900">
                  {value}
                </div>
                <div className="mt-1.5 text-[10px] text-ink-400">{hint}</div>
              </button>
            )
          })}
        </div>

        <Toolbar
          placeholder="搜索需求名称/编号"
          searchValue={query}
          onSearch={setQuery}
          filters={
            <Select
              opts={STATUSES}
              value={status}
              onChange={(e) => setStatus(e.target.value)}
            />
          }
        >
          <Btn v="secondary" size="sm" onClick={() => setUploadOpen(true)}>
            上传文档
          </Btn>
          <Btn v="secondary" size="sm" onClick={() => setMineOpen(true)}>
            <Icon name="sparkles" size={13} /> 从代码挖掘
          </Btn>
          <Btn size="sm" onClick={() => setOpen(true)}>
            + 新建需求
          </Btn>
        </Toolbar>

        <div className="mb-4 flex items-center gap-1 border-b border-ink-100">
          {([
            ["docs", "独立需求文档", standaloneRoots.length],
            ["modules", "业务模块", moduleRoots.length],
          ] as const).map(([key, label, count]) => (
            <button
              key={key}
              onClick={() => setTab(key)}
              className={cx(
                "relative flex items-center gap-1.5 px-4 pb-2.5 pt-1 text-[13px] font-medium transition-colors",
                tab === key
                  ? "text-brand-600"
                  : "text-ink-500 hover:text-ink-800",
              )}
            >
              {label}
              <span
                className={cx(
                  "rounded-full px-1.5 text-[10px] tabular-nums",
                  tab === key
                    ? "bg-brand-50 text-brand-600"
                    : "bg-ink-100 text-ink-500",
                )}
              >
                {count}
              </span>
              {tab === key && (
                <span className="absolute inset-x-3 bottom-0 h-0.5 rounded-full bg-brand-500" />
              )}
            </button>
          ))}
        </div>

        {tab === "docs" ? (
          <DocsTab
            docs={standaloneRoots.filter(matches)}
            loading={loading}
            onDetail={goDetail}
            onDelete={remove}
            emptyAction={
              <Btn size="sm" onClick={() => setOpen(true)}>
                + 新建需求
              </Btn>
            }
          />
        ) : (
          <ModulesTab
            modules={moduleRoots}
            childrenOf={childrenOf}
            matches={matches}
            filtering={isFiltering}
            loading={loading}
            onDetail={goDetail}
            onDelete={remove}
          />
        )}
      </Card>

      <Modal
        open={open}
        title="新建需求"
        onClose={() => setOpen(false)}
        footer={
          <>
            <Btn v="ghost" onClick={() => setOpen(false)}>
              取消
            </Btn>
            <Btn onClick={create}>创建</Btn>
          </>
        }
      >
        <div className="space-y-3">
          <Field label="需求名称">
            <Input
              className="w-full"
              value={form.title}
              onChange={(e) => setForm({ ...form, title: e.target.value })}
              autoFocus
            />
          </Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label="优先级">
              <Select
                opts={["P0", "P1", "P2"]}
                className="w-full"
                value={form.priority}
                onChange={(e) =>
                  setForm({
                    ...form,
                    priority: e.target.value as Requirement["priority"],
                  })
                }
              />
            </Field>
            <Field label="负责人">
              <Input
                className="w-full"
                value={form.owner}
                onChange={(e) => setForm({ ...form, owner: e.target.value })}
              />
            </Field>
          </div>
          <Field label="需求描述">
            <Textarea
              className="h-24 w-full"
              value={form.description}
              onChange={(e) =>
                setForm({ ...form, description: e.target.value })
              }
            />
          </Field>
        </div>
      </Modal>

      <MineModal
        open={mineOpen}
        onClose={() => setMineOpen(false)}
        onApplied={reload}
      />
      <ReviewOverviewModal
        open={overviewOpen}
        onClose={() => setOverviewOpen(false)}
        onReviewAll={() => void runBatchReview()}
        reviewing={reviewing}
      />
      <Modal
        open={uploadOpen}
        title="上传需求文档"
        onClose={() => setUploadOpen(false)}
        footer={
          <>
            <Btn v="ghost" onClick={() => setUploadOpen(false)}>
              取消
            </Btn>
            <Btn loading={busy} onClick={upload}>
              {busy ? "上传解析中…" : "上传并解析"}
            </Btn>
          </>
        }
      >
        <div className="space-y-3">
          <Field label="主需求名称" hint="留空则使用第一个文件名">
            <Input
              className="w-full"
              value={uploadTitle}
              onChange={(e) => setUploadTitle(e.target.value)}
            />
          </Field>
          <div className="rounded-xl border border-dashed border-ink-300 bg-ink-50/50 p-6 text-center text-[12px] text-ink-500">
            <div className="mb-3">
              支持 PDF / DOCX / Markdown / TXT，可一次选择多个文件
            </div>
            <Btn
              v="secondary"
              size="sm"
              onClick={() => fileRef.current?.click()}
            >
              选择文件
            </Btn>
            <input
              ref={fileRef}
              type="file"
              multiple
              accept=".pdf,.docx,.md,.markdown,.txt"
              className="hidden"
              onChange={(e) => setFiles(Array.from(e.target.files ?? []))}
            />
            {files.length > 0 && (
              <div className="mt-3 text-ink-700">
                {files.map((file) => file.name).join("、")}
              </div>
            )}
          </div>
          <label className="flex items-center gap-2 text-[12px] text-ink-600">
            <input
              type="checkbox"
              className="h-3.5 w-3.5 accent-brand-500"
              checked={autoSplit}
              onChange={(e) => setAutoSplit(e.target.checked)}
            />
            上传后自动拆分主/子需求
          </label>
          <div className="text-[11px] leading-5 text-ink-500">
            原文件会保存到服务器，解析后的文本用于生成子需求草案；确认后才创建子需求。
          </div>
        </div>
      </Modal>
    </>
  )
}
