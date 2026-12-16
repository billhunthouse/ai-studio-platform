import { useEffect } from "react";

/**
 * 定时静默刷新：给「USB 插拔 / root 状态」这类会自己变的数据用。
 *
 * 与 useAsync.reload 的区别：调用方自己决定怎么更新（通常直接 setData），
 * 不置 loading，页面不会每 10 秒闪一次骨架屏。
 */
export function useAutoRefresh(refresh: () => void, intervalMs = 10000) {
  useEffect(() => {
    const timer = window.setInterval(refresh, intervalMs);
    return () => window.clearInterval(timer);
  }, [refresh, intervalMs]);
}
