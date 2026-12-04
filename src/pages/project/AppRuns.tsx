import { Navigate, useParams } from "react-router-dom";

/**
 * 执行记录已合并到「自动化用例」单页（用例 + 历史联动）。
 * 保留 /app/runs 旧链接自动跳转，避免外部收藏、历史面包屑与跨模块入口失效。
 */
export function AppRuns() {
  const { pid } = useParams();
  return <Navigate to={`/project/${pid ?? ""}/app/cases`} replace />;
}
