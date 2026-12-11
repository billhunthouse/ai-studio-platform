import { useState } from "react";
import { apiTestApi } from "@/api";
import { useApp } from "@/store/app";
import { Btn, Field, Input, Modal, Select, Textarea } from "@/components/ui";

const TYPES = ["Swagger/OpenAPI", "Postman Collection", "RAML", "API Blueprint", "其他"];
const MAX_BYTES = 10 * 1024 * 1024;

/** 上传规范：名称/描述/类型 + 拖拽或点击选择文件，提交后后台异步解析。 */
export function SpecUploadModal({ open, onClose, onUploaded }: {
  open: boolean;
  onClose: () => void;
  onUploaded: () => void;
}) {
  const { toast } = useApp();
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [type, setType] = useState(TYPES[0]);
  const [file, setFile] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const reset = () => {
    setName(""); setDescription(""); setType(TYPES[0]); setFile(null); setError("");
  };

  const pick = (next: File | null) => {
    setError("");
    if (!next) { setFile(null); return; }
    if (!/\.(json|ya?ml)$/i.test(next.name)) { setError("仅支持 .json / .yaml / .yml 文件"); return; }
    if (next.size > MAX_BYTES) { setError("规范文件不能超过 10MB"); return; }
    setFile(next);
    if (!name.trim()) setName(next.name.replace(/\.[^.]+$/, ""));
  };

  const submit = async () => {
    if (!file) { setError("请选择规范文件"); return; }
    setBusy(true);
    setError("");
    try {
      await apiTestApi.uploadSpec(file, { name: name.trim(), description: description.trim(), type });
      toast("规范已上传，正在后台解析");
      reset();
      onUploaded();
      onClose();
    } catch (e) {
      setError(e instanceof Error ? e.message : "上传失败");
    } finally {
      setBusy(false);
    }
  };

  return (
    <Modal open={open} title="上传 Swagger API 文档" onClose={() => { reset(); onClose(); }} width="max-w-2xl"
      footer={<>
        <Btn v="ghost" onClick={() => { reset(); onClose(); }}>取消</Btn>
        <Btn loading={busy} onClick={() => void submit()}>上传并解析</Btn>
      </>}>
      <div className="space-y-3">
        <div className="grid grid-cols-2 gap-3">
          <Field label="规范名称" hint="留空时使用文件名">
            <Input className="w-full" value={name} onChange={(e) => setName(e.target.value)} placeholder="订单服务-v2.3" />
          </Field>
          <Field label="规范类型">
            <Select className="w-full" opts={TYPES} value={type} onChange={(e) => setType(e.target.value)} />
          </Field>
        </div>
        <Field label="规范描述">
          <Textarea className="h-20 w-full" value={description} onChange={(e) => setDescription(e.target.value)}
            placeholder="接口范围、负责人、版本说明…" />
        </Field>
        <Field label="规范文件" hint="支持 .json / .yaml / .yml，不超过 10MB">
          <label
            className="flex h-32 cursor-pointer flex-col items-center justify-center gap-1 rounded-xl border border-dashed border-ink-300 bg-ink-50/60 text-center hover:border-brand-300 hover:bg-brand-50/30"
            onDragOver={(e) => e.preventDefault()}
            onDrop={(e) => { e.preventDefault(); pick(e.dataTransfer.files?.[0] ?? null); }}
          >
            <input type="file" accept=".json,.yaml,.yml" className="hidden"
              onChange={(e) => pick(e.target.files?.[0] ?? null)} />
            <span className="text-[12px] font-medium text-ink-700">{file ? file.name : "点击上传或拖拽文件到此处"}</span>
            <span className="text-[10px] text-ink-400">{file ? `${(file.size / 1024).toFixed(1)} KB` : "OpenAPI 3.x / Swagger 2.0"}</span>
          </label>
        </Field>
        {error && <div className="rounded-lg bg-rose-50 px-3 py-2 text-[11px] text-rose-700">{error}</div>}
        <div className="text-[10px] leading-4 text-ink-400">
          其他类型（Postman Collection / RAML / API Blueprint）会先登记，解析阶段将明确提示暂不支持。
        </div>
      </div>
    </Modal>
  );
}
