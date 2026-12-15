import { useRef, useState } from "react";
import { fileShareApi } from "@/api";
import type { FileShare } from "@/api/fileshare";
import { useAsync } from "@/hooks/useAsync";
import { useApp } from "@/store/app";
import { Btn, Card, Empty, Input, Table, Tag } from "@/components/ui";

function fmtSize(n: number): string {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / 1024 / 1024).toFixed(1)} MB`;
}

function fmtTime(ts: number): string {
  return ts ? new Date(ts * 1000).toLocaleString("zh-CN", { hour12: false }) : "-";
}

export function FileSharePage() {
  const { toast, projectId } = useApp();
  const { data, reload } = useAsync<FileShare[]>(() => fileShareApi.list(projectId || ""), [projectId], []);
  const fileRef = useRef<HTMLInputElement>(null);
  const [ttl, setTtl] = useState(24);
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);

  const doUpload = async () => {
    const file = fileRef.current?.files?.[0];
    if (!file) {
      toast("请先选择文件");
      return;
    }
    setBusy(true);
    try {
      const item = await fileShareApi.upload(file, ttl, note, projectId || "");
      toast(`上传成功，提取码 ${item.code}`);
      if (fileRef.current) fileRef.current.value = "";
      setNote("");
      reload();
    } catch (error) {
      toast(`上传失败：${(error as Error).message}`);
    } finally {
      setBusy(false);
    }
  };

  const doDownload = async (item: FileShare) => {
    try {
      await fileShareApi.download(item.code, item.fileName);
      toast("已开始下载");
    } catch (error) {
      toast(`下载失败：${(error as Error).message}`);
    }
  };

  const doDelete = async (item: FileShare) => {
    try {
      await fileShareApi.remove(item.code);
      toast("已删除");
      reload();
    } catch (error) {
      toast(`删除失败：${(error as Error).message}`);
    }
  };

  return (
    <div className="space-y-4">
      <Card title="上传文件" extra={<span className="text-xs text-ink-500">文件保存在平台运行目录，到期自动清理</span>}>
        <div className="flex flex-wrap items-end gap-3">
          <div>
            <div className="text-xs text-ink-500 mb-1">选择文件</div>
            <input ref={fileRef} type="file" className="text-[12px]" />
          </div>
          <div>
            <div className="text-xs text-ink-500 mb-1">有效期（小时，最大 72）</div>
            <Input type="number" min={1} max={72} value={ttl} onChange={(e) => setTtl(Number(e.target.value))} />
          </div>
          <div className="flex-1 min-w-48">
            <div className="text-xs text-ink-500 mb-1">备注</div>
            <Input value={note} onChange={(e) => setNote(e.target.value)} placeholder="给同事的说明（可选）" />
          </div>
          <Btn onClick={doUpload} disabled={busy}>{busy ? "上传中…" : "上传"}</Btn>
        </div>
      </Card>

      <Card title="共享中的文件" extra={<Btn v="ghost" onClick={reload}>刷新</Btn>}>
        <Table
          cols={["文件名", "大小", "提取码", "上传者", "备注", "到期时间"]}
          rows={data.map((item) => [
            item.fileName,
            fmtSize(item.size),
            <code key="c" className="text-[11px]">{item.code}</code>,
            item.uploadedBy || "-",
            item.note || "-",
            fmtTime(item.expiresAtTs),
          ])}
          actions={(i) => (
            <div className="flex gap-1">
              <Btn v="ghost" onClick={() => void doDownload(data[i])}>下载</Btn>
              <Btn v="danger" onClick={() => void doDelete(data[i])}>删除</Btn>
            </div>
          )}
        />
        {data.length === 0 && <Empty text="暂无共享文件" />}
      </Card>
    </div>
  );
}
