import { projectHttp } from './http';
import type { Repo, RepositoryTestRun, RepositoryRuleDecision, RuntimeRun } from './types';
export function repositoryTestingApi(pid: string) {
  const http = projectHttp(pid); const root = '/runtime/repository-tests';
  return {
    repos: () => http.get<Repo[]>('/repos'),
    create: (name: string, url: string, branch: string) => http.post<Repo>('/repos', { name, url, branch }),
    clone: (id: string) => http.post('/repos/' + encodeURIComponent(id) + '/clone'),
    refs: (id: string) => http.get<{ refs: string[]; head: string }>('/runtime/repository-refs/' + encodeURIComponent(id)),
    runs: () => http.get<RepositoryTestRun[]>(root),
    run: (id: string) => http.get<RepositoryTestRun>('/runtime/runs/' + encodeURIComponent(id)),
    profile: (repositoryId: string, ref: string, scopes: string[], idempotencyKey: string, focus: string) => http.post<RepositoryTestRun>(root, { repositoryId, ref, scopes, idempotencyKey, focus }),
    review: (id: string, artifactSha256: string, decision: 'approved' | 'rejected', note: string, rules: RepositoryRuleDecision[]) => http.post<RepositoryTestRun>(root + '/' + encodeURIComponent(id) + '/review', { artifactSha256, decision, note, rules }),
    design: (id: string, artifactSha256: string, idempotencyKey: string) => http.post<RepositoryTestRun>(root + '/' + encodeURIComponent(id) + '/design', { artifactSha256, idempotencyKey }),
    execute: (id: string, artifactSha256: string, environmentId: string, idempotencyKey: string) => http.post<RuntimeRun>(root + '/' + encodeURIComponent(id) + '/execute', { artifactSha256, environmentId, idempotencyKey }),
  };
}
