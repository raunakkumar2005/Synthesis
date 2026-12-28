import { ReactNode } from "react";

interface NoticeProps {
  title: string;
  children?: ReactNode;
  tone?: "neutral" | "danger";
}

export default function Notice({ title, children, tone = "neutral" }: NoticeProps) {
  return (
    <div
      role={tone === "danger" ? "alert" : undefined}
      className={`rounded-lg border bg-card p-5 text-sm ${tone === "danger" ? "border-danger" : "border-border"}`}
    >
      <p className={`font-semibold ${tone === "danger" ? "text-danger" : ""}`}>{title}</p>
      {children && <div className="mt-1.5 leading-relaxed text-muted-foreground">{children}</div>}
    </div>
  );
}
