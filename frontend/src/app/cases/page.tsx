import type { Metadata } from "next";
import { Suspense } from "react";
import { AppShell } from "@/components/app-shell";
import { CasesWorkspace } from "@/components/dashboard/dashboard-workspace";
import { LoadingStatus } from "@/components/loading-status";
import { fetchInitialCaseQueue } from "@/lib/server-data";
import { headers } from "next/headers";
import { normalizeLocale } from "@/i18n/config";
import { translate } from "@/i18n/messages";

export const dynamic = "force-dynamic";

export async function generateMetadata(): Promise<Metadata> {
  const locale = normalizeLocale((await headers()).get("x-locale") ?? undefined);
  return { title: translate(locale, "cases") };
}

type CasesSearchParams = Promise<{ case?: string }>;

async function CasesQueue({ searchParams }: { searchParams: CasesSearchParams }) {
  const [params, initialQueue] = await Promise.all([searchParams, fetchInitialCaseQueue()]);
  return <CasesWorkspace initialQueue={initialQueue} initialSelectedId={params.case} />;
}

function CasesQueueFallback() {
  return (
    <div aria-busy="true" aria-describedby="workspace-loading-status">
      <LoadingStatus />
      <div className="space-y-4 motion-safe:animate-pulse" aria-hidden="true">
        <div className="h-16 rounded-lg bg-border/50" />
        <div className="h-72 rounded-lg bg-border/50" />
      </div>
    </div>
  );
}

export default function CasesPage({ searchParams }: { searchParams: CasesSearchParams }) {
  return (
    <AppShell activeRoute="cases">
      <Suspense fallback={<CasesQueueFallback />}>
        <CasesQueue searchParams={searchParams} />
      </Suspense>
    </AppShell>
  );
}
