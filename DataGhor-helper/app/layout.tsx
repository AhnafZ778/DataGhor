import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Padma Market · DataGhor demo",
  description: "A synthetic storefront connected to DataGhor privacy middleware.",
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return <html lang="en"><body>{children}</body></html>;
}
