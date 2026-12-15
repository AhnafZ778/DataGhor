import type { Role } from "./session";

export const workspaces: { href: string; label: string; roles: Role[] }[] = [
  { href: "/storage-retention", label: "Storage & retention", roles: ["customer", "company_developer", "compliance_officer"] },
  { href: "/catalog-consent", label: "Catalog & consent", roles: ["customer", "company_developer", "compliance_officer"] },
  { href: "/secure-access", label: "Secure access", roles: ["customer", "company_developer", "compliance_officer", "system_admin"] },
  { href: "/partner-corrections", label: "Partners & corrections", roles: ["customer", "company_developer", "compliance_officer", "partner_vendor"] },
];
