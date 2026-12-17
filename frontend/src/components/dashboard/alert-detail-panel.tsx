"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowLeft } from "lucide-react";
import { CaseDocuments } from "@/components/dashboard/case-documents";
import { CaseWorkflow } from "@/components/dashboard/case-workflow";
import { formatAmount } from "@/components/dashboard/transactions-table";
import { Button } from "@/components/ui/button";
import { Panel } from "@/components/ui/panel";
import { useLocale, useTranslations } from "@/i18n/context";
import { caseDetailQueryKey, fetchCaseDetail, type InvestigationCase } from "@/lib/api";
import { useSessionStore } from "@/store/session";
import styles from "./alert-detail-panel.module.css";

export function AlertDetailPanel({
  caseRecord,
  displayStatus,
  canMutate,
  onDrawerChange,
  headingRef,
  onReturnToList
}: {
  caseRecord: InvestigationCase;
  displayStatus: string;
  canMutate: boolean;
  onDrawerChange: (drawer: "upload", trigger?: HTMLElement) => void;
  headingRef: (heading: HTMLHeadingElement | null) => void;
  onReturnToList: () => void;
}) {
  const t = useTranslations();
  const locale = useLocale();
  const userDataEpoch = useSessionStore((state) => state.userDataEpoch);
  const caseDetail = useQuery({
    queryKey: caseDetailQueryKey(caseRecord?.id ?? "none"),
    queryFn: () => {
      if (!caseRecord) throw new Error("A case must be selected");
      return fetchCaseDetail(caseRecord.id);
    },
    enabled: Boolean(caseRecord && canMutate),
    retry: false
  });

  return (
    <Panel id="selected-alert-panel" as="section" className="min-w-0 p-0" aria-labelledby="selected-alert-heading">
      <div className={styles.header}>
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            <h2 ref={headingRef} id="selected-alert-heading" tabIndex={-1} className="scroll-mt-28 text-xs font-semibold uppercase tracking-wide text-muted">{t("selectedAlert")}</h2>
            <p className={styles.merchant}>
              {caseRecord?.merchant ?? t("noAlertSelected")}
            </p>
            <p className="mt-2 break-all text-xs text-muted">
              <span className="font-semibold text-foreground">{t("caseId")}</span>{" "}
              <span className="select-text">{caseRecord?.id ?? "--"}</span>
            </p>
          </div>
          <Button type="button" variant="secondary" size="touch" className="shrink-0 xl:hidden" onClick={onReturnToList}>
            <ArrowLeft aria-hidden className="h-4 w-4" />{t("viewCaseList")}
          </Button>
        </div>

        <dl className="mt-4 flex flex-wrap gap-x-8 gap-y-3 text-sm">
          <div><dt className="text-xs font-semibold uppercase tracking-wide text-muted">{t("status")}</dt><dd className="mt-1 inline-flex rounded-full border border-accent/30 bg-accent/10 px-2.5 py-1 font-semibold">{displayStatus}</dd></div>
          <div><dt className="text-xs font-semibold uppercase tracking-wide text-muted">{t("assignment")}</dt><dd className="mt-2 font-medium">{caseRecord?.assignee_name ?? t("unassigned")}</dd></div>
        </dl>
      </div>

      <div className={styles.body}>
        <div className={styles.context}>
          <section aria-labelledby="signal-heading" className={styles.signal}>
            <h3 id="signal-heading" className="text-sm font-semibold">{t("whyFlagged")}</h3>
            <p className="mt-2 break-words text-lg font-semibold leading-snug">{caseRecord?.category ?? t("awaitingSelection")}</p>
            <p className="mt-2 break-words text-sm leading-6 text-muted">{caseRecord?.description ?? t("selectCaseForInvestigation")}</p>
          </section>

          <div className="space-y-6 border-t border-border pt-5">
            <section aria-labelledby="financial-context-heading">
              <h3 id="financial-context-heading" className="text-sm font-semibold">{t("financialContext")}</h3>
              <dl className={styles.facts}>
                <CaseFactItem label={t("exposure")} value={caseRecord ? formatAmount(caseRecord, locale) : "--"} />
                <CaseFactItem label={t("posted")} value={caseRecord?.posted_at ?? "--"} />
                <CaseFactItem label={t("detectionSource")} value={caseRecord?.source ?? "--"} />
              </dl>
            </section>

            <section aria-labelledby="supporting-documents-heading" className="border-t border-border pt-5">
              <h3 id="supporting-documents-heading" className="text-sm font-semibold">{t("supportingDocuments")}</h3>
              <p className="mt-2 text-sm leading-6 text-muted">{t("caseDocumentsScope")}</p>
              {caseRecord ? <CaseDocuments key={`${caseRecord.id}:${userDataEpoch}`} caseId={caseRecord.id} canMutate={canMutate} isClosed={caseRecord.status === "resolved" && (caseRecord.decision === "escalate" || caseRecord.decision === "request_verification")} /> : null}
              <button type="button" className="mt-2 inline-flex min-h-11 items-center text-sm font-semibold text-accent underline-offset-4 hover:underline" onClick={(event) => onDrawerChange("upload", event.currentTarget)}>
                {t("uploadDocument")}
              </button>
            </section>
          </div>
        </div>

        {caseRecord ? <section aria-labelledby="case-actions-heading" className={styles.actions}>
          <h3 id="case-actions-heading" className="mb-4 text-xs font-semibold uppercase tracking-wide text-muted">{t("caseActions")}</h3>
          <CaseWorkflow
            key={`${caseRecord.id}:${canMutate}:${userDataEpoch}`}
            caseRecord={caseRecord}
            detail={caseDetail.data}
            canMutate={canMutate}
            isDetailLoading={caseDetail.isLoading}
            isDetailError={caseDetail.isError}
            onRetryDetail={() => void caseDetail.refetch()}
          />
        </section> : null}
      </div>
    </Panel>
  );
}

function CaseFactItem({ label, value }: { label: string; value: string }) {
  return <div className="min-w-0"><dt className="text-xs font-semibold uppercase tracking-wide text-muted">{label}</dt><dd className="mt-1 break-words font-semibold">{value}</dd></div>;
}
