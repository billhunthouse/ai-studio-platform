import { Navigate, useParams } from "react-router-dom";
import { Btn, Card } from "@/components/ui";
import { qualityApi } from "@/api/quality";
import { useAsync } from "@/hooks/useAsync";
import { QualityAgent } from "./quality/QualityAgent";
import { QualityEvidencePage } from "./quality/QualityEvidence";
import { QualityRuns } from "./quality/QualityRuns";
import { QualitySkills } from "./quality/QualitySkills";

import { QualityRuntime } from "./quality/QualityRuntime";

import { QualityEvaluations } from "./quality/QualityEvaluations";

import { QualityModelEvaluations } from "./quality/QualityModelEvaluations";

import { QualityCapabilities } from "./quality/QualityCapabilities";

import { QualityRepository } from "./quality/QualityRepository";
import { QualityBusiness } from "./quality/QualityBusiness";

type Tab = "business" | "repository" | "capabilities" | "agent" | "evidence" | "runs" | "skills" | "runtime" | "evaluations" | "model-evaluations";

export function Quality() {
  const { pid, qualityTab } = useParams<{ pid: string; qualityTab: string }>();
  if (!pid) return <Navigate to="/dashboard" replace />;
  const tab = qualityTab ?? "agent";
  if (tab !== "business" && tab !== "repository" && tab !== "agent" && tab !== "evidence" && tab !== "runs" && tab !== "skills" && tab !== "runtime" && tab !== "evaluations" && tab !== "model-evaluations") {
    return <Navigate to={"/project/" + pid + "/quality"} replace />;
  }
  return <ProjectQuality key={pid} pid={pid} tab={tab} />;
}

function ProjectQuality({ pid, tab }: { pid: string; tab: Tab }) {
  const api = qualityApi(pid);
  const { data, loading, error, reload, setData } = useAsync(async () => {
    const [workspace, catalog] = await Promise.all([api.workspace(), api.catalog()]);
    return { workspace, catalog };
  }, [pid], null);
  if (!data) return <Card>
    <p role={error ? "alert" : "status"}>{error ?? (loading ? "正在加载质量工作台…" : "暂无数据")}</p>
    {error && <Btn v="secondary" className="mt-3" onClick={reload}>重试</Btn>}
  </Card>;
  const { workspace, catalog } = data;
  const refresh = async () => {
    const updated = await api.workspace();
    setData({ catalog, workspace: updated });
  };
  const shared = { pid, api, workspace, catalog, refresh };
  if (tab === "business") return <QualityBusiness {...shared} />;
  if (tab === "repository") return <QualityRepository pid={pid} canEdit={workspace.canEdit} canReview={workspace.canReview} />;
  if (tab === "capabilities") return <QualityCapabilities pid={pid} canEdit={workspace.canEdit} canReview={workspace.canReview} />;
  if (tab === "model-evaluations") return <QualityModelEvaluations pid={pid} canEdit={workspace.canEdit} />;
  if (tab === "evaluations") return <QualityEvaluations pid={pid} canEdit={workspace.canEdit} />;
  if (tab === "runtime") return <QualityRuntime pid={pid} canEdit={workspace.canEdit} canReview={workspace.canReview} />;
  if (tab === "evidence") return <QualityEvidencePage {...shared} />;
  if (tab === "runs") return <QualityRuns {...shared} />;
  if (tab === "skills") return <QualitySkills pid={pid} catalog={catalog} />;
  return <QualityAgent {...shared} />;
}
