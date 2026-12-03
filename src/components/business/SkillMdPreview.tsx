import { useEffect, useState } from "react";
import { skillHubApi } from "@/api";
import type { SkillMdExport } from "@/api/types";
import { useApp } from "@/store/app";
import { downloadText } from "@/lib/download";
import { Btn, Modal, Tag } from "@/components/ui";
import { cx } from "@/lib/cx";

interface Props {
  skillId: string;
  skillName: string;
  onClose: () => void;
}

type Mode = "auto" | "local" | "ai";

/** SKILL.md 高质量预览：模式切换（本地解析/AI 增强）、生成质量提示、原文对照、复制、下载与安装到 ~/.claude/skills。 */
export function SkillMdPreview({ skillId, skillName, onClose }: Props) {
  const [mode, setMode] = useState<Mode>("auto");
  const [data, setData] = useState<SkillMdExport | null>(null);
  const [loading, setLoading] = useState(true);
  const [copied, setCopied] = useState(false);
  const [busy, setBusy] = useState(false);
  const [installed, setInstalled] = useState<string | null>(null);
  const [showOriginal, setShowOriginal] = useState(false);
  const { toast } = useApp();

  useEffect(() => {
    let alive = true;
    setLoading(true);
    skillHubApi.skillMd(skillId, mode)
      .then((r) => { if (alive) setData(r); })
      .catch((err) => { if (alive) toast(err instanceof Error ? err.message : "生成 SKILL.md 失败"); })
      .finally(() => { if (alive) setLoading(false); });
    return () => { alive = false; };
  }, [skillId, mode, toast]);

  const copy = async () => {
    if (!data) return;
    try {
      await navigator.clipboard.writeText(data.content);
      setCopied(true);
      window.setTimeout(() => setCopied(false), 1500);
    } catch {
      toast("复制失败，请手动选择文本");
    }
  };

  const doDownload = () => {
    if (!data) return;
    downloadText(data.filename, data.content, "text/markdown;charset=utf-8");
    toast("已下载 " + data.filename);
  };

  const slug = data?.filename.endsWith(".md") ? data.filename.slice(0, -3) : (data?.filename ?? skillName);

  const doInstall = async () => {
    setBusy(true);
    try {
      const r = await skillHubApi.install(skillId, mode);
      setInstalled(r.file);
      toast("已下载到 " + r.file);
    } catch (err) {
      toast(err instanceof Error ? err.message : "下载失败（可能后端无写权限，可改用安装脚本）");
    } finally {
      setBusy(false);
    }
  };

  const doDownloadScript = () => {
    if (!data || !slug) return;
    const dest = `skills/${slug}/SKILL.md`;
    const script = [
      "#!/usr/bin/env bash",
      "set -e",
      'CLAUDE_HOME="${CLAUDE_HOME:-$HOME/.claude}"',
      `DEST="$CLAUDE_HOME/${dest}"`,
      'mkdir -p "$(dirname "$DEST")"',
      "cat > \"$DEST\" <<'WORKBUDDY_EOF'",
      data.content,
      "WORKBUDDY_EOF",
      'echo "installed -> $DEST"',
    ].join("\n");
    downloadText("install-skill.sh", script, "text/x-shellscript;charset=utf-8");
    toast("已下载安装脚本 install-skill.sh，运行 bash install-skill.sh 即可安装");
  };

  const parsed = data?.parsed;
  const qualityBits = parsed
    ? [parsed.questions && `识别 ${parsed.questions} 项输入`, parsed.steps && `${parsed.steps} 步工作流`,
       parsed.formulas && `${parsed.formulas} 条公式`, parsed.constraints && `${parsed.constraints} 条约束`].filter(Boolean)
    : [];

  return (
    <Modal open title={`SKILL.md 规范 · ${skillName}`} onClose={onClose} width="max-w-5xl"
      footer={<>
        <Btn v="ghost" onClick={onClose}>关闭</Btn>
        <Btn v="secondary" onClick={() => void copy()} disabled={!data}>{copied ? "已复制" : "复制"}</Btn>
        <Btn v="secondary" onClick={doDownload} disabled={!data}>另存为文件</Btn>
        <Btn v="secondary" onClick={doDownloadScript} disabled={!data}>下载安装脚本</Btn>
        <Btn onClick={() => void doInstall()} loading={busy} disabled={!data}>下载</Btn>
      </>}>
      <div className="text-xs space-y-2">
        <div className="flex items-center gap-2 flex-wrap">
          <span className="text-ink-500">生成方式</span>
          {(["auto", "local", "ai"] as Mode[]).map((m) => (
            <button key={m} onClick={() => setMode(m)}
              className={cx("px-2.5 h-6 rounded-full text-[11px] border",
                mode === m ? "bg-brand-500 text-white border-brand-500" : "bg-white border-ink-300")}>
              {m === "auto" ? "自动" : m === "local" ? "本地解析" : "云端生成"}
            </button>
          ))}
          {data && <Tag t={data.mode === "ai" ? `模型生成${data.model ? ` · ${data.model}` : ""}` : "本地解析"} c={data.mode === "ai" ? "green" : "blue"} />}
          {mode === "ai" && data?.mode === "local" && <span className="text-ink-400">（未配置可用模型，已自动回退本地解析）</span>}
        </div>

        <p className="text-ink-500 leading-relaxed">
          按 Anthropic Agent Skills 规范生成：YAML frontmatter（核心用途前置 + 触发条件）+ 正文（意图 / 何时使用 / 输入 / 工作流 / 规则 / 边界 / 输出契约 / 自检）。
          {qualityBits.length > 0 && <span className="text-ink-600"> 已从提示词识别：{qualityBits.join("、")}。</span>}
        </p>

        {installed && (
          <div className="rounded bg-emerald-50 px-3 py-2 text-emerald-700">
            已下载到 <span className="font-mono">{installed}</span>，Claude Code 可直接识别该 Skill。
          </div>
        )}

        {data && (
          <div className="flex items-center gap-2 flex-wrap">
            <Tag t={`版本 ${data.version}`} c="gray" />
            <span className="text-ink-400">{data.filename} · {data.generatedAt.slice(0, 16).replace("T", " ")}</span>
            <button className="ml-auto text-brand-600 hover:underline" onClick={() => setShowOriginal(!showOriginal)}>
              {showOriginal ? "隐藏原始提示词" : "查看原始提示词对照"}
            </button>
          </div>
        )}

        {showOriginal && data?.originalPrompt && (
          <div>
            <div className="font-medium text-ink-700 mb-1">原始提示词（生成输入）</div>
            <pre className="bg-ink-50 rounded p-3 whitespace-pre-wrap max-h-40 overflow-auto text-[11px] leading-relaxed text-ink-600">{data.originalPrompt}</pre>
          </div>
        )}

        <pre className="bg-ink-50 rounded p-3 whitespace-pre-wrap break-words max-h-[55vh] overflow-auto font-mono text-[11px] leading-relaxed">
          {loading ? "正在生成 SKILL.md…" : (data?.content ?? "（无内容）")}
        </pre>
      </div>
    </Modal>
  );
}
