import { ReactNode } from "react";
import { X } from "lucide-react";
import { Claim, Source } from "../lib/api";
import ClaimVerdictLabel from "./ClaimVerdictLabel";
import EvidenceQuote from "./EvidenceQuote";

interface ClaimPanelProps {
  claim: Claim;
  source?: Source;
  onClose: () => void;
  children?: ReactNode;
}

/** What the cited source actually says about one claim. */
export default function ClaimPanel({ claim, source, onClose, children }: ClaimPanelProps) {
  return (
    <section id="claim-panel" tabIndex={-1} aria-label="Evidence for the selected claim" className="mb-6 scroll-mt-16 rounded-lg border border-primary bg-card p-4 text-xs leading-relaxed">
      <div className="mb-2 flex items-center justify-between text-sm font-semibold">
        <ClaimVerdictLabel verdict={claim.verdict} />
        <button type="button" aria-label="Close" onClick={onClose} className="rounded p-1 text-muted-foreground hover:text-foreground">
          <X size={14} />
        </button>
      </div>
      {claim.reason && <p>{claim.reason}</p>}
      {claim.quote && source && <EvidenceQuote evidence={claim} source={source} className="mt-3" />}
      {claim.verdict !== "not_checked" && (
        <p className="mt-3 text-muted-foreground">An AI model made this judgement. {claim.quote && "The quotation was located in the source."}</p>
      )}
      {children && <div className="mt-4 border-t border-border pt-4">{children}</div>}
    </section>
  );
}
