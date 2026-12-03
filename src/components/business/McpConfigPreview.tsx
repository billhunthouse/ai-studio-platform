import { useEffect, useState } from "react";
import { mcpMarketApi } from "@/api";
import type { McpConfigExport } from "@/api/types";
import { useApp } from "@/store/app";
import { downloadText } from "@/lib/download";
import { Btn, Modal, Tag } from "@/components/ui";

interface Props {
  serviceId: string;
  serviceName: string;
  onClose: () => void;
}

/** MCP 标准配置预览：确定性生成 mcpServers JSON，凭证占位符，可复制/下载/安装到 ~/.claude/mcp。 */
export function McpConfigPreview({ serviceId, serviceName, onClose }: Props) {
  const [data, setData] = useState<McpConfigExport | null>(null);
  const [loading, setLoading] = useState(true);
  const [copied, setCopied] = useState(false);
  const [busy, setBusy] = useState(false);
  const [installed, setInstalled] = useState<string | null>(null);
  const { toast } = useApp();

  useEffect(() => {
    let alive = true;
    setLoading(true);
    mcpMarketApi.config(serviceId)
      .then((r) => { if (alive) setData(r); })
      .catch((err) => { if (alive) toast(err instanceof Error ? err.message : "生成 MCP 配置失败"); })
      .finally(() => { if (alive) setLoading(false); });
    return () => { alive = false; };
  }, [serviceId, toast]);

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
    downloadText(data.filename, data.content, "application/json;charset=utf-8");
    toast("已下载 " + data.filename);
  };

  const doInstall = async () => {
    setBusy(true);
    try {
      const r = await mcpMarketApi.install(serviceId);
      setInstalled(r.settings?.file ?? r.file);
      toast(r.settings?.overwritten
        ? "已下载（同名服务已更新）：" + (r.settings?.file ?? r.file)
        : "已下载到 " + (r.settings?.file ?? r.file));
    } catch (err) {
      toast(err instanceof Error ? err.message : "下载失败（可能后端无写权限，可改用安装脚本）");
    } finally {
      setBusy(false);
    }
  };

  const doDownloadScript = () => {
    if (!data) return;
    const dest = `mcp/${data.filename}`;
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
    downloadText("install-mcp.sh", script, "text/x-shellscript;charset=utf-8");
    toast("已下载安装脚本 install-mcp.sh，运行 bash install-mcp.sh 即可安装");
  };

  return (
    <Modal open title={`MCP 标准配置 · ${serviceName}`} onClose={onClose} width="max-w-4xl"
      footer={<>
        <Btn v="ghost" onClick={onClose}>关闭</Btn>
        <Btn v="secondary" onClick={() => void copy()} disabled={!data}>{copied ? "已复制" : "复制"}</Btn>
        <Btn v="secondary" onClick={doDownload} disabled={!data}>另存为文件</Btn>
        <Btn v="secondary" onClick={doDownloadScript} disabled={!data}>下载安装脚本</Btn>
        <Btn onClick={() => void doInstall()} loading={busy} disabled={!data}>下载</Btn>
      </>}>
      <div className="text-xs space-y-2">
        <p className="text-ink-500 leading-relaxed">
          生成主流客户端（Claude Desktop / Cursor / Cline）通用的 <code className="font-mono">mcpServers</code> 配置。
          凭证均以环境变量占位符呈现，不会泄露已加密的接入凭证。
        </p>

        {installed && (
          <div className="rounded bg-emerald-50 px-3 py-2 text-emerald-700">
            已下载到 <span className="font-mono">~/.claude/mcp/</span> 并合并进 <span className="font-mono">{installed}</span> 的 mcpServers，Claude Code 重启后即可加载。
          </div>
        )}

        {data && (
          <div className="flex items-center gap-2 flex-wrap">
            <Tag t={data.transport === "http" ? "远程 HTTP" : data.transport === "stdio" ? "本地 stdio" : "其他协议"} c={data.transport === "http" ? "blue" : "green"} />
            <Tag t={`服务键 ${data.serverKey}`} c="gray" />
            <span className="text-ink-400">{data.filename} · {data.generatedAt.slice(0, 16).replace("T", " ")}</span>
          </div>
        )}

        <pre className="bg-ink-50 rounded p-3 whitespace-pre-wrap break-words max-h-[55vh] overflow-auto font-mono text-[11px] leading-relaxed">
          {loading ? "正在生成 MCP 配置…" : (data?.content ?? "（无内容）")}
        </pre>
      </div>
    </Modal>
  );
}
