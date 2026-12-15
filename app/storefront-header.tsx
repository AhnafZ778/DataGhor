import { ArrowUpRight, ShoppingBag } from "lucide-react";
import Link from "next/link";
import type { ReactNode } from "react";

import { Badge } from "./ui";

export function StorefrontHeader({ children, dashboard, online }: {
  children: ReactNode;
  dashboard?: string;
  online?: boolean;
}) {
  return <header className="storefront-header">
    <div className="storefront-bar">
      <Link href="/" className="storefront-brand">
        <span><ShoppingBag size={20} aria-hidden /></span>Padma Market
      </Link>
      <nav aria-label="Storefront">{children}</nav>
      <div className="connection">
        <Badge tone={online ? "good" : online === false ? "attention" : "neutral"}>
          {online ? "DataGhor connected" : online === false ? "DataGhor offline" : "Checking connection"}
        </Badge>
        {dashboard && <a href={dashboard} target="_blank" rel="noreferrer" aria-label="DataGhor dashboard">
          <span>Dashboard</span><ArrowUpRight size={16} aria-hidden />
        </a>}
      </div>
    </div>
  </header>;
}
