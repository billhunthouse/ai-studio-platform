import { get, post } from "./http";
import type { AgentRegistry, AgentRun, BuiltinSkill, OrchestrateResult } from "./types";

export const agentsApi = {
  list: () => get<AgentRegistry[]>("/agents"),
  get: (id: string) => get<AgentRegistry>(`/agents/${encodeURIComponent(id)}`),
  builtinSkills: (category?: string) =>
    get<BuiltinSkill[]>(`/builtin-skills${category ? `?category=${encodeURIComponent(category)}` : ""}`),
  builtinSkill: (id: string) => get<BuiltinSkill>(`/builtin-skills/${encodeURIComponent(id)}`),
  runs: (agentId?: string, limit = 50) =>
    get<AgentRun[]>(`/agent-runs${agentId ? `?agent_id=${encodeURIComponent(agentId)}&limit=${limit}` : `?limit=${limit}`}`),
  orchestrate: (task: string, mode = "auto", maxSkills = 3) =>
    post<OrchestrateResult>("/orchestrate", { task, mode, max_skills: maxSkills }),
  catalog: () => get<{ id: string; name: string; category: string; description: string }[]>("/orchestrate/catalog"),
};
