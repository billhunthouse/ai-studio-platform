import { useEffect, useState } from "react";
import { allureApi, type AllureReportStatus } from "@/api/allure";
import { Btn, Modal, Tag } from "@/components/ui";

const framePolicy = `<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline' blob:; style-src 'unsafe-inline'; img-src data: blob:; font-src data:; connect-src blob: data:; worker-src blob:; frame-src blob: data:">`;

export function AllureReportPanel({ pid, runId, completed, canGenerate }: {
  pid: string; runId: string; completed: boolean; canGenerate: boolean;
}) {
  const [status, setStatus] = useState<AllureReportStatus | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [html, setHtml] = useState("");
  useEffect(() => {
    let current = true;
    setStatus(null); setError(""); setHtml("");
    allureApi(pid).status(runId).then(value => { if (current) setStatus(value); })
      .catch(e => { if (current) setError(e instanceof Error ? e.message : String(e)); });
    return () => { current = false; };
  }, [pid, runId, completed]);
  async function openReport() {
    setBusy(true); setError("");
    try {
      let value = status;
      if (value?.status !== "ready") {
        if (!canGenerate || !completed) throw new Error("报告尚未生成，请由项目开发者生成。");
        value = await allureApi(pid).generate(runId);
        setStatus(value);
      }
      const report = await allureApi(pid).report(runId);
      const text = await report.text();
      if (!text.toLowerCase().includes("<html")) throw new Error("Allure 报告内容无效");
      setHtml(text.replace(/<head([^>]*)>/i, `<head$1>${framePolicy}`));
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally { setBusy(false); }
  }
  return <div className="space-y-2 rounded border border-line p-3">
    <div className="flex flex-wrap items-center gap-2">
      <span className="font-medium">Allure 3 测试报告</span>
      <Tag t={status?.status === "ready" ? `已生成 · ${status.version}` : "尚未生成"} c={status?.status === "ready" ? "blue" : "gray"} />
      <Btn size="sm" v="ghost" disabled={busy || !completed || (status?.status !== "ready" && !canGenerate)} onClick={() => void openReport()}>
        {busy ? "加载报告…" : status?.status === "ready" ? "查看 Allure 3 报告" : "生成并查看 Allure 3"}
      </Btn>
    </div>
    <p className="text-ink-500">报告使用独立验证器结论，包含断言期望、实际值和真实执行附件。流程完成不等于测试通过。</p>
    {status?.status === "ready" && <p>独立结果：{status.finalStatus} · Pytest 原始采集：{status.rawPytestAvailable ? "已保留" : "历史运行未采集"}</p>}
    {error && <p role="alert" className="text-red-600">{error}</p>}
    <Modal open={!!html} title="Allure 3 测试报告" onClose={() => setHtml("")} width="max-w-[96vw]">
      <iframe title="Allure 3 报告内容" sandbox="allow-scripts allow-downloads" referrerPolicy="no-referrer"
        className="h-[65vh] w-full rounded border border-line" srcDoc={html} />
    </Modal>
  </div>;
}
