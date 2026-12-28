import { AlertTriangle, CheckCircle, CircleHelp, SearchX, XCircle } from "lucide-react";
import { ClaimVerdict } from "../lib/api";

const VERDICTS = {
  supported: { label: "Supported", className: "text-success", Icon: CheckCircle },
  partial: { label: "Partly supported", className: "text-warning", Icon: AlertTriangle },
  contradicted: { label: "Contradicted", className: "text-danger", Icon: XCircle },
  not_found: { label: "Not found in source", className: "text-danger", Icon: SearchX },
  not_checked: { label: "Not checked", className: "text-muted-foreground", Icon: CircleHelp },
} satisfies Record<ClaimVerdict, unknown>;

interface ClaimVerdictLabelProps {
  verdict: ClaimVerdict;
  /** Shows only the icon when the claim is supported, to keep prose readable. */
  compact?: boolean;
}

export default function ClaimVerdictLabel({ verdict, compact = false }: ClaimVerdictLabelProps) {
  const { label, className, Icon } = VERDICTS[verdict];
  const iconOnly = compact && (verdict === "supported" || verdict === "not_checked");
  return (
    <span className={`inline-flex items-center gap-1 ${className}`}>
      <Icon size={12} aria-hidden="true" />
      <span className={iconOnly ? "sr-only" : undefined}>{label}</span>
    </span>
  );
}
