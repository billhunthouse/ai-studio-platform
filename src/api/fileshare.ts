import { del, download, get, upload } from "./http";

export type FileShare = {
  id: string;
  code: string;
  fileName: string;
  size: number;
  note: string;
  uploadedBy: string;
  projectId: string;
  createdAtTs: number;
  expiresAtTs: number;
};

export const fileShareApi = {
  list: (projectId = "") => get<FileShare[]>(`/fileshare${projectId ? `?project_id=${encodeURIComponent(projectId)}` : ""}`),
  upload: (file: File, ttlHours: number, note: string, projectId: string) => {
    const form = new FormData();
    form.append("file", file);
    form.append("ttlHours", String(ttlHours));
    form.append("note", note);
    form.append("projectId", projectId);
    return upload<FileShare>("/fileshare", form);
  },
  download: async (code: string, fileName: string) => {
    const blob = await download(`/fileshare/${encodeURIComponent(code)}/download`);
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = fileName;
    a.click();
    URL.revokeObjectURL(url);
  },
  remove: (code: string) => del<boolean>(`/fileshare/${encodeURIComponent(code)}`),
};
