import type { Metadata } from "next";
import type { ReactNode } from "react";

import { SessionProvider } from "@/components/session";
import { Shell } from "@/components/shell";

import "./globals.css";

export const metadata: Metadata = { title: "DataGhor", description: "DataGhor privacy and data rights workspace" };

export default function RootLayout({ children }: { children: ReactNode }) {
  return <html lang="en"><body><SessionProvider><Shell>{children}</Shell></SessionProvider></body></html>;
}
