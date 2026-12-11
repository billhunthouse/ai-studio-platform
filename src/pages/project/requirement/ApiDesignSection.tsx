import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { apiTestApi } from "@/api";
import type { Requirement } from "@/api/types";
import { useApp } from "@/store/app";
import { MonacoEditor } from "@/components/business";
import { Btn, Card } from "@/components/ui";

/** 接口设计区块：AI 生成的 OpenAPI YAML（只读，有内容时才渲染），提供「导入到 API 测试」联动入口 */
export function ApiDesignSection({ req }: { req: Requirement }) {
  const { projectId, toast } = useApp();
  const navigate = useNavigate();
  const [importing, setImporting] = useState(false);
  if (!req.apiYaml?.trim()) return null;

  const importToApi = async () => {
    setImporting(true);
    try {
      // 幂等导入（同方法同路径合并来源），随后跳转接口管理并展示结果提示条
      const result = await apiTestApi.importYaml(req.apiYaml!, `需求-${req.id}`);
      navigate(`/project/${projectId}/api?imported=1&count=${result.createdCount + result.mergedCount}`);
    } catch (e) {
      toast(e instanceof Error ? e.message : "导入失败");
    } finally {
      setImporting(false);
    }
  };

  return (
    <Card
      title="接口设计（OpenAPI）"
      extra={
        <div className="flex items-center gap-2">
          <span className="text-[10px] text-ink-400">只读 · 自动生成</span>
          <Btn size="sm" loading={importing} onClick={() => void importToApi()}>导入到 API 测试</Btn>
        </div>
      }
    >
      <MonacoEditor value={req.apiYaml} language="yaml" readOnly height={360} />
    </Card>
  );
}
