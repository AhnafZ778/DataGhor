import type { Metadata } from "next";

import { ReviewCustomer } from "./review-customer";

export const metadata: Metadata = { title: "Walkthrough review | DataGhor" };

export default async function Review({ searchParams }: { searchParams: Promise<{ subject?: string | string[] }> }) {
  const { subject } = await searchParams;
  const key = typeof subject === "string" && /^[\da-f]{8}(?:-[\da-f]{4}){3}-[\da-f]{12}$/i.test(subject) ? subject : "";
  return <ReviewCustomer subject={key} />;
}
