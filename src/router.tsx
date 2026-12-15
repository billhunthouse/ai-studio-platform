import { lazy, type ComponentType, type ReactNode } from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { GlobalLayout } from "@/layouts/GlobalLayout";
import { ProjectLayout } from "@/layouts/ProjectLayout";
import { AdminLayout } from "@/layouts/AdminLayout";
import { NotFound } from "@/pages/NotFound";
import { Login } from "@/pages/Login";
import { AcceptInvite } from "@/pages/AcceptInvite";
import { RequireAdmin, RequireAuth } from "@/store/auth";

type PageModule = Record<string, ComponentType>;

const page = <T extends PageModule>(loader: () => Promise<T>, name: keyof T) =>
  lazy(async () => ({ default: (await loader())[name] }));

const Dashboard = page(() => import("@/pages/global/Dashboard"), "Dashboard");
const Skills = page(() => import("@/pages/global/Skills"), "Skills");
const SkillMarket = page(() => import("@/pages/global/SkillMarket"), "SkillMarket");
const McpMarket = page(() => import("@/pages/global/McpMarket"), "McpMarket");
const Agents = page(() => import("@/pages/global/Agents"), "Agents");
const BuiltinSkills = page(() => import("@/pages/global/BuiltinSkills"), "BuiltinSkills");
const SecurityCenter = page(() => import("@/pages/global/SecurityCenter"), "SecurityCenter");
const WeKnora = page(() => import("@/pages/global/WeKnora"), "WeKnora");
const FileShare = page(() => import("@/pages/global/FileShare"), "FileSharePage");
const McpServers = page(() => import("@/pages/global/McpServers"), "McpServers");
const TeamMembers = page(() => import("@/pages/global/TeamMembers"), "TeamMembers");
const TeamRoles = page(() => import("@/pages/global/TeamRoles"), "TeamRoles");
const TeamAssignments = page(() => import("@/pages/global/TeamAssignments"), "TeamAssignments");
const ProfileInfo = page(() => import("@/pages/global/ProfileInfo"), "ProfileInfo");
const ProfileSecurity = page(() => import("@/pages/global/ProfileSecurity"), "ProfileSecurity");
const ProfileAssets = page(() => import("@/pages/global/ProfileAssets"), "ProfileAssets");
const ProfileKeys = page(() => import("@/pages/global/ProfileKeys"), "ProfileKeys");
const ProfileLLM = page(() => import("@/pages/global/ProfileLLM"), "ProfileLLM");
const Quality = page(() => import("@/pages/project/Quality"), "Quality");
const Overview = page(() => import("@/pages/project/Overview"), "Overview");
const RequirementWorkbench = page(() => import("@/pages/project/RequirementWorkbench"), "RequirementWorkbench");
const RequirementList = page(() => import("@/pages/project/RequirementList"), "RequirementList");
const RequirementDetail = page(() => import("@/pages/project/RequirementDetail"), "RequirementDetail");
const RequirementCoverage = page(() => import("@/pages/project/RequirementCoverage"), "RequirementCoverage");
const RequirementRegressionPlan = page(() => import("@/pages/project/RequirementRegressionPlan"), "RequirementRegressionPlan");
const TraceCenter = page(() => import("@/pages/project/TraceCenter"), "TraceCenter");
const TraceEntity = page(() => import("@/pages/project/TraceEntity"), "TraceEntity");
const TraceImpact = page(() => import("@/pages/project/TraceImpact"), "TraceImpact");
const TraceReleases = page(() => import("@/pages/project/TraceReleases"), "TraceReleases");
const TraceCallgraph = page(() => import("@/pages/project/TraceCallgraph"), "TraceCallgraph");
const TraceSecurity = page(() => import("@/pages/project/TraceSecurity"), "TraceSecurity");
const TraceFiles = page(() => import("@/pages/project/TraceFiles"), "TraceFiles");
const TraceHotspots = page(() => import("@/pages/project/TraceHotspots"), "TraceHotspots");
const TraceGalaxy = page(() => import("@/pages/project/TraceGalaxy"), "TraceGalaxy");
const PanoramaPage = page(() => import("@/pages/project/trace/PanoramaPage"), "PanoramaPage");
const TopologyPage = page(() => import("@/pages/project/trace/TopologyPage"), "TopologyPage");
const GraphCanvasPage = page(() => import("@/pages/project/trace/GraphCanvasPage"), "GraphCanvasPage");
const Repos = page(() => import("@/pages/project/Repos"), "Repos");
const ImportPipeline = page(() => import("@/pages/project/ImportPipeline"), "ImportPipeline");
const CaseList = page(() => import("@/pages/project/CaseList"), "CaseList");
const CaseDetail = page(() => import("@/pages/project/CaseDetail"), "CaseDetail");
const CaseGenerate = page(() => import("@/pages/project/CaseGenerate"), "CaseGenerate");
const CaseReview = page(() => import("@/pages/project/CaseReview"), "CaseReview");
const ApiSources = page(() => import("@/pages/project/ApiSources"), "ApiSources");
const MinimalPoc = page(() => import("@/pages/project/MinimalPoc"), "MinimalPoc");
const AutomationReports = page(() => import("@/pages/project/AutomationReports"), "AutomationReports");
const ApiManage = page(() => import("@/pages/project/ApiManage"), "ApiManage");
const ApiDebug = page(() => import("@/pages/project/ApiDebug"), "ApiDebug");
const ApiSuites = page(() => import("@/pages/project/ApiSuites"), "ApiSuites");
const ApiReports = page(() => import("@/pages/project/ApiReports"), "ApiReports");
const ApiCoverage = page(() => import("@/pages/project/ApiCoverage"), "ApiCoverage");
const ElementLibrary = page(() => import("@/pages/project/ElementLibrary"), "ElementLibrary");
const ApiCases = page(() => import("@/pages/project/ApiCases"), "ApiCases");
const ApiVersions = page(() => import("@/pages/project/ApiVersions"), "ApiVersions");
const ApiScenarios = page(() => import("@/pages/project/ApiScenarios"), "ApiScenarios");
const UnitTests = page(() => import("@/pages/project/UnitTests"), "UnitTests");
const UnitRuns = page(() => import("@/pages/project/UnitRuns"), "UnitRuns");
const MiniProgram = page(() => import("@/pages/project/MiniProgram"), "MiniProgram");
const AuthStates = page(() => import("@/pages/project/webui/AuthStates"), "AuthStates");
const WebCases = page(() => import("@/pages/project/WebCases"), "WebCases");
const UiCoverage = page(() => import("@/pages/project/UiCoverage"), "UiCoverage");
const UiScripts = page(() => import("@/pages/project/UiScripts"), "UiScripts");
const Recorder = page(() => import("@/pages/project/Recorder"), "Recorder");
const UiRuns = page(() => import("@/pages/project/UiRuns"), "UiRuns");
const UiRunBatch = page(() => import("@/pages/project/UiRunBatch"), "UiRunBatch");
const UiBindings = page(() => import("@/pages/project/UiBindings"), "UiBindings");
const Devices = page(() => import("@/pages/project/Devices"), "Devices");
const UiFlow = page(() => import("@/pages/project/UiFlow"), "UiFlow");
const AppRuns = page(() => import("@/pages/project/AppRuns"), "AppRuns");
const AppCases = page(() => import("@/pages/project/AppCases"), "AppCases");
const AppGovernance = page(() => import("@/pages/project/AppGovernance"), "AppGovernance");
const PerfOverview = page(() => import("@/pages/project/performance/PerfOverview"), "PerfOverview");
const PerfScenarios = page(() => import("@/pages/project/performance/ScenarioList"), "ScenarioList");
const PerfScenarioEditor = page(() => import("@/pages/project/performance/ScenarioEditor"), "ScenarioEditor");
const PerfExecutions = page(() => import("@/pages/project/performance/ExecutionList"), "ExecutionList");
const PerfExecutionReport = page(() => import("@/pages/project/performance/ExecutionReport"), "ExecutionReport");
const RequestMonitor = page(() => import("@/pages/project/performance/RequestMonitor"), "RequestMonitor");
const PerfNodes = page(() => import("@/pages/project/performance/PerfNodes"), "PerfNodes");
const Chat = page(() => import("@/pages/project/Chat"), "Chat");
const Workflow = page(() => import("@/pages/project/Workflow"), "Workflow");
const FlowTemplates = page(() => import("@/pages/project/FlowTemplates"), "FlowTemplates");
const FlowRuns = page(() => import("@/pages/project/FlowRuns"), "FlowRuns");
const FlowDashboard = page(() => import("@/pages/project/FlowDashboard"), "FlowDashboard");
const KnowledgeList = page(() => import("@/pages/project/KnowledgeList"), "KnowledgeList");
const Documents = page(() => import("@/pages/project/Documents"), "Documents");
const Recall = page(() => import("@/pages/project/Recall"), "Recall");
const Contradictions = page(() => import("@/pages/project/Contradictions"), "Contradictions");
const TaskList = page(() => import("@/pages/project/TaskList"), "TaskList");
const Defects = page(() => import("@/pages/project/Defects"), "Defects");
const ZentaoDefects = page(() => import("@/pages/project/ZentaoDefects"), "ZentaoDefectBoard");
const DataFactory = page(() => import("@/pages/project/DataFactory"), "DataFactory");
const AgentEval = page(() => import("@/pages/project/AgentEval"), "AgentEval");
const QualityGate = page(() => import("@/pages/project/QualityGate"), "QualityGate");
const Approvals = page(() => import("@/pages/project/Approvals"), "Approvals");
const VersionCompare = page(() => import("@/pages/project/VersionCompare"), "VersionCompare");
const Providers = page(() => import("@/pages/admin/Providers"), "Providers");
const ModelRouting = page(() => import("@/pages/admin/ModelRouting"), "ModelRouting");
const ConnectionTest = page(() => import("@/pages/admin/ConnectionTest"), "ConnectionTest");
const Users = page(() => import("@/pages/admin/Users"), "Users");
const Health = page(() => import("@/pages/admin/Health"), "Health");
const Usage = page(() => import("@/pages/admin/Usage"), "Usage");
const Notifications = page(() => import("@/pages/admin/Notifications"), "Notifications");
const AuditLogPage = page(() => import("@/pages/admin/AuditLog"), "AuditLogPage");

function Auth({ children }: { children: ReactNode }) {
  return <RequireAuth>{children}</RequireAuth>;
}

function Admin({ children }: { children: ReactNode }) {
  return <RequireAdmin>{children}</RequireAdmin>;
}

export function AppRouter() {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/login" element={<Login />} />
        <Route path="/accept-invite" element={<AcceptInvite />} />

        <Route element={<Auth><GlobalLayout /></Auth>}>
          <Route index element={<Navigate to="/dashboard" replace />} />
          <Route path="dashboard" element={<Dashboard />} />
          <Route path="skills/list" element={<Skills />} />
          <Route path="skills/mcp" element={<Skills />} />
          <Route path="skills/market" element={<SkillMarket />} />
          <Route path="skills/mcp-market" element={<McpMarket />} />
          <Route path="skills/agents" element={<Agents />} />
          <Route path="skills/builtin" element={<BuiltinSkills />} />
          <Route path="security/scans" element={<SecurityCenter />} />
          <Route path="weknora" element={<WeKnora />} />
          <Route path="fileshare" element={<FileShare />} />
          <Route path="mcp" element={<Admin><McpServers /></Admin>} />
          <Route path="team/members" element={<Admin><TeamMembers /></Admin>} />
          <Route path="team/roles" element={<Admin><TeamRoles /></Admin>} />
          <Route path="team/assignments" element={<Admin><TeamAssignments /></Admin>} />
          <Route path="profile/info" element={<ProfileInfo />} />
          <Route path="profile/llm" element={<ProfileLLM />} />
          <Route path="profile/security" element={<ProfileSecurity />} />
          <Route path="profile/assets" element={<ProfileAssets />} />
          <Route path="profile/keys" element={<ProfileKeys />} />
        </Route>

        <Route path="/project/:pid" element={<Auth><ProjectLayout /></Auth>}>
          <Route index element={<Navigate to="overview" replace />} />
          <Route path="overview" element={<Overview />} />
          <Route path="quality/:qualityTab?" element={<Quality />} />
          <Route path="requirements-workbench" element={<RequirementWorkbench />} />
          <Route path="requirements" element={<RequirementList />} />
          <Route path="requirements/:rid" element={<RequirementDetail />} />
          <Route path="requirements-coverage" element={<RequirementCoverage />} />
          <Route path="requirements-regression" element={<RequirementRegressionPlan />} />
          <Route path="trace" element={<TraceCenter />} />
          <Route path="trace/panorama" element={<PanoramaPage />} />
          <Route path="trace/topology" element={<TopologyPage />} />
          <Route path="trace/graph" element={<GraphCanvasPage />} />
          <Route path="trace/entity" element={<TraceEntity />} />
          <Route path="trace/impact" element={<TraceImpact />} />
          <Route path="trace/releases" element={<TraceReleases />} />
          <Route path="trace/callgraph" element={<TraceCallgraph />} />
          <Route path="trace/security" element={<TraceSecurity />} />
          <Route path="trace/files" element={<TraceFiles />} />
          <Route path="trace/hotspots" element={<TraceHotspots />} />
          <Route path="trace/galaxy" element={<TraceGalaxy />} />
          <Route path="testcases" element={<CaseList />} />
          <Route path="testcases/:caseId" element={<CaseDetail />} />
          <Route path="testcases/generate" element={<CaseGenerate />} />
          <Route path="testcases/review" element={<CaseReview />} />
          <Route path="api/sources" element={<ApiSources />} />
          <Route path="api/specs" element={<ApiSources />} />
          <Route path="testcases/poc" element={<MinimalPoc />} />
          <Route path="api" element={<ApiManage />} />
          <Route path="api/versions" element={<ApiVersions />} />
          <Route path="api/cases" element={<ApiCases />} />
          <Route path="api/scenarios" element={<ApiScenarios />} />
          <Route path="api/debug" element={<ApiDebug />} />
          <Route path="api/suites" element={<ApiSuites />} />
          <Route path="api/reports" element={<ApiReports />} />
          <Route path="api/coverage" element={<ApiCoverage />} />
          <Route path="webui" element={<ElementLibrary />} />
          <Route path="unit" element={<UnitTests />} />
          <Route path="unit/runs" element={<UnitRuns />} />
          <Route path="mp" element={<MiniProgram />} />
          <Route path="webui/cases" element={<WebCases />} />
          <Route path="webui/scripts" element={<UiScripts />} />
          <Route path="webui/coverage" element={<UiCoverage />} />
          <Route path="webui/auth-states" element={<AuthStates />} />
          <Route path="webui/recorder" element={<Recorder />} />
          <Route path="webui/runs" element={<UiRuns />} />
          <Route path="webui/runs/:runId" element={<UiRunBatch />} />
          <Route path="webui/bindings" element={<UiBindings />} />
          <Route path="app" element={<Devices />} />
          <Route path="app/flow" element={<UiFlow />} />
          <Route path="app/cases" element={<AppCases />} />
          <Route path="app/runs" element={<AppRuns />} />
          <Route path="app/governance" element={<AppGovernance />} />
          <Route path="perf" element={<PerfOverview />} />
          <Route path="perf/scenarios" element={<PerfScenarios />} />
          <Route path="perf/scenarios/:sid" element={<PerfScenarioEditor />} />
          <Route path="perf/runs" element={<PerfExecutions />} />
          <Route path="perf/runs/:runId" element={<PerfExecutionReport />} />
          <Route path="perf/requests" element={<RequestMonitor />} />
          <Route path="perf/nodes" element={<PerfNodes />} />
          <Route path="ai/chat" element={<Chat />} />
          <Route path="ai/workflow" element={<Workflow />} />
          <Route path="flow/templates" element={<FlowTemplates />} />
          <Route path="flow/runs" element={<FlowRuns />} />
          <Route path="flow/dashboard" element={<FlowDashboard />} />
          <Route path="knowledge" element={<KnowledgeList />} />
          <Route path="knowledge/documents" element={<Documents />} />
          <Route path="knowledge/recall" element={<Recall />} />
          <Route path="knowledge/contradictions" element={<Contradictions />} />
          <Route path="knowledge/learning" element={<Navigate to="../knowledge" replace />} />
          <Route path="tasks" element={<TaskList />} />
          <Route path="tasks/defects" element={<Defects />} />
          <Route path="tasks/zentao-defects" element={<ZentaoDefects />} />
          <Route path="repos" element={<Repos />} />
          <Route path="repos/import" element={<ImportPipeline />} />
          <Route path="data-factory" element={<DataFactory />} />
          <Route path="data-factory/envs" element={<DataFactory />} />
          <Route path="data-factory/templates" element={<DataFactory />} />
          <Route path="data-factory/tasks" element={<DataFactory />} />
          <Route path="data-factory/datasets" element={<DataFactory />} />
          <Route path="data-factory/tools" element={<DataFactory />} />
          <Route path="data-factory/functions" element={<DataFactory />} />
          <Route path="data-factory/ai" element={<DataFactory />} />
          <Route path="tasks/agent-eval" element={<AgentEval />} />
          <Route path="tasks/automation-reports" element={<AutomationReports />} />
          <Route path="tasks/gate" element={<QualityGate />} />
          <Route path="tasks/approvals" element={<Approvals />} />
          <Route path="tasks/compare" element={<VersionCompare />} />
        </Route>

        <Route path="/admin" element={<Admin><AdminLayout /></Admin>}>
          <Route index element={<Navigate to="models/providers" replace />} />
          <Route path="models/providers" element={<Providers />} />
          <Route path="models/routing" element={<ModelRouting />} />
          <Route path="models/test" element={<ConnectionTest />} />
          <Route path="system/users" element={<Users />} />
          <Route path="system/health" element={<Health />} />
          <Route path="system/usage" element={<Usage />} />
          <Route path="system/notifications" element={<Notifications />} />
          <Route path="audit/logs" element={<AuditLogPage />} />
        </Route>

        <Route path="*" element={<NotFound />} />
      </Routes>
    </BrowserRouter>
  );
}
