import { del, get, post } from "./http";
import type { Repo, RepoRole, Task } from "./types";

export const reposApi = {
  list: () => get<Repo[]>("/repos"),
  create: (input: { name: string; url: string; branch?: string; role?: RepoRole; system?: string }) =>
    post<Repo>("/repos", input),
  clone: (id: string) => post<Task>(`/repos/${encodeURIComponent(id)}/clone`),
  sync: (id: string) => post<Task>(`/repos/${encodeURIComponent(id)}/sync`),
  remove: (id: string, removeFiles = false) =>
    del<null>(`/repos/${encodeURIComponent(id)}?removeFiles=${removeFiles ? "true" : "false"}`),
};
