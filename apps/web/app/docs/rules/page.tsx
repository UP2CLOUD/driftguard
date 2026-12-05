import type { Metadata } from "next";
import { MarketingPageShell } from "@/components/MarketingPageShell";
import { jsonLdBreadcrumb, localizedPageMeta } from "@/lib/seo";
import { getUserPreferences } from "@/lib/preferences/server";
import { type Locale } from "@/i18n/config";
import { RulesCatalogClient } from "./RulesCatalogClient";

export async function generateMetadata(): Promise<Metadata> {
  const prefs = await getUserPreferences();
  const locale = prefs.locale as Locale;
  return localizedPageMeta({
    path: "/docs/rules",
    locale,
    title: "Built-In Security Rules Reference (40 Rules) — DriftGuard",
    description:
      "Complete reference for all 40 DriftGuard AST & static analysis rules across AWS, GCP, Azure, OpenTofu, Kubernetes, GitHub Actions, and AI prompt-injection defense.",
  });
}

export default async function RulesDocsPage() {
  return (
    <MarketingPageShell
      jsonLd={jsonLdBreadcrumb([
        { name: "Home", path: "/" },
        { name: "Docs", path: "/docs" },
        { name: "Rules Reference", path: "/docs/rules" },
      ])}
      eyebrow="40 DETERMINISTIC RULES · DORA / NIS2 / ISO 27001"
      title="Security & Policy Rules Reference"
      subtitle="Every rule executes deterministically offline via python-hcl2 AST and YAML parsers, mapped directly to European and global regulatory controls."
    >
      <RulesCatalogClient />
    </MarketingPageShell>
  );
}
