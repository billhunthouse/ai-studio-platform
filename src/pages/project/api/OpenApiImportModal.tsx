import { useState } from "react";
import { apiTestApi } from "@/api";
import { useApp } from "@/store/app";
import { Btn, Field, Modal, Textarea } from "@/components/ui";

const SAMPLE_YAML = `openapi: 3.0.3
info:
  title: 会员中心 API
  version: 1.0.0
paths:
  /api/v1/member/profile:
    get:
      summary: 获取会员信息
  /api/v1/member/points:
    get:
      summary: 积分明细
  /api/v1/member/benefits/{id}/claim:
    post:
      summary: 领取权益`;

/** 粘贴 OpenAPI YAML 导入接口：入口在「接口来源」，不在「接口管理」重复展示。 */
export function OpenApiImportModal({ open, onClose, onImported }: {
  open: boolean;
  onClose: () => void;
  onImported: () => void;
}) {
  const { toast } = useApp();
  const [yaml, setYaml] = useState("");
  const [busy, setBusy] = useState(false);
  const submit = async () => {
    if (!yaml.trim()) { toast("请粘贴 OpenAPI 文档"); return; }
    setBusy(true);
    try {
      const result = await apiTestApi.importYaml(yaml);
      toast(result.mergedCount > 0
        ? `导入完成：新增 ${result.createdCount} 个，合并 ${result.mergedCount} 个`
        : `已导入 ${result.createdCount} 个接口`);
      setYaml("");
      onImported();
      onClose();
    } catch (error) {
      toast(error instanceof Error ? error.message : "导入失败");
    } finally {
      setBusy(false);
    }
  };
  return (
    <Modal open={open} title="导入 OpenAPI" onClose={onClose} width="max-w-2xl"
      footer={<>
        <Btn v="ghost" onClick={() => setYaml(SAMPLE_YAML)}>填入示例</Btn>
        <Btn v="ghost" onClick={onClose}>取消</Btn>
        <Btn loading={busy} onClick={() => void submit()}>解析并导入</Btn>
      </>}>
      <Field label="OpenAPI 3.0 YAML" hint="仅解析 paths 下的接口定义，已存在的同方法同路径会合并来源并更新可覆盖字段。">
        <Textarea className="h-72 w-full font-mono text-[11px]" value={yaml}
          onChange={(event) => setYaml(event.target.value)} placeholder="粘贴 OpenAPI 3.0 文档…" spellCheck={false} />
      </Field>
    </Modal>
  );
}
