import { useLocation } from "react-router-dom";
import { MarketList } from "@/components/business/MarketList";

export function Skills() {
  const location = useLocation();
  const isMcp = location.pathname.endsWith("/mcp");
  return <MarketList key={location.pathname} isMcp={isMcp} />;
}
