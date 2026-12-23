import type { Metadata } from "next";
import type { ReactNode } from "react";

import { AppShell } from "@/components/layout/app-shell";
import { AuthProvider } from "@/lib/auth-provider";
import { BrandingProvider } from "@/lib/branding-provider";
import { QueryProvider } from "@/lib/query-provider";
import { ThemeProvider } from "@/lib/theme-provider";

import "./globals.css";

export const metadata: Metadata = {
  title: "Universal ERP SaaS — Multi-Tenant Dynamic ERP",
  description:
    "Multi-industry, multi-tenant Universal ERP SaaS platform (Nepal First, Global Expansion).",
};

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en" suppressHydrationWarning>
      <body className="antialiased">
        <ThemeProvider>
          <QueryProvider>
            <AuthProvider>
              <BrandingProvider>
                <AppShell>{children}</AppShell>
              </BrandingProvider>
            </AuthProvider>
          </QueryProvider>
        </ThemeProvider>
      </body>
    </html>
  );
}
