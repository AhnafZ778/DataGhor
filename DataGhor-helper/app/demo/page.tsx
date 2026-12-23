import type { Metadata } from "next";

import { DEMO_CUSTOMER_COUNT } from "@/lib/fixtures";

import { WalkthroughPage } from "./walkthrough";

export const metadata: Metadata = { title: "Live walkthrough | Padma Market" };

export default async function Demo({ searchParams }: {
  searchParams: Promise<{ customer?: string | string[] }>;
}) {
  const { customer } = await searchParams;
  const id = typeof customer === "string" && /^[1-9]\d{0,3}$/.test(customer) ? Number(customer) : null;
  const initial = id !== null && id <= (process.env.NEXT_PUBLIC_CLASSROOM === "1" || process.env.DATAGHOR_PAIRING_SECRET ? 9999 : DEMO_CUSTOMER_COUNT) ? id : null;
  return <WalkthroughPage initial={initial} />;
}
