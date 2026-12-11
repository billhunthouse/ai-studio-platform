import { get, post, setAccessToken } from "./http";
import type { RoleName } from "./types";

export interface AuthUser {
  id: string;
  email: string;
  name: string;
  role: RoleName;
  status: string;
  dept: string;
  avatar: string;
}

export interface AuthSession {
  accessToken: string;
  user: AuthUser;
}

export interface OAuthProvider {
  id: string;
  name: string;
}

export const authApi = {
  async login(email: string, password: string): Promise<AuthSession> {
    // 后端热重载/守护进程重启可能有 1~3 秒不可达窗口，登录做最多 4 次短重试即可。
    // 不再用 25 次 × 2 秒的长重试去覆盖后端冷启动：后端未启动时会让按钮
    // 长时间停在“登录中…”，用户反而无法判断是账号问题还是服务问题。
    // 密码错误（401）不重试。
    const maxAttempts = 5;
    let lastError: unknown;
    for (let attempt = 0; attempt < maxAttempts; attempt += 1) {
      try {
        const session = await post<AuthSession>("/auth/login", { email, password });
        setAccessToken(session.accessToken);
        return session;
      } catch (error) {
        lastError = error;
        const message = error instanceof Error ? error.message : "";
        const transient = /HTTP 50[23]/.test(message) || message.includes("无法连接后端");
        if (!transient || attempt === maxAttempts - 1) throw error;
        await new Promise((resolve) => setTimeout(resolve, 600));
      }
    }
    throw lastError;
  },
  async refresh(): Promise<AuthSession | null> {
    try {
      const session = await post<AuthSession>("/auth/refresh");
      setAccessToken(session.accessToken);
      return session;
    } catch {
      return null;
    }
  },
  async me(): Promise<AuthUser> {
    return get<AuthUser>("/auth/me");
  },
  async logout(): Promise<void> {
    try {
      await post<null>("/auth/logout");
    } finally {
      setAccessToken(null);
    }
  },
  async acceptInvite(token: string, name: string, password: string): Promise<AuthSession> {
    const session = await post<AuthSession>("/auth/invites/accept", { token, name, password });
    setAccessToken(session.accessToken);
    return session;
  },
  async invites(): Promise<{ id: string; email: string; role: string; status: string; expiresAt: string }[]> {
    return get("/auth/invites");
  },
  async createInvite(email: string, role: RoleName): Promise<{ invite: { id: string; email: string; role: string }; link: string; token: string }> {
    return post("/auth/invites", { email, role });
  },
  async oauthProviders(): Promise<OAuthProvider[]> {
    return get<OAuthProvider[]>("/auth/oauth/providers");
  },
  oauthUrl(provider: string): string {
    return `${(import.meta.env.VITE_API_BASE_URL as string | undefined) ?? "/api/v1"}/auth/oauth/${provider}/authorize`;
  },
};
