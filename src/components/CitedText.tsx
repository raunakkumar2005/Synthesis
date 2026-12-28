import { Fragment, ReactNode } from "react";
import { Claim, Source } from "../lib/api";
import ClaimVerdictLabel from "./ClaimVerdictLabel";

interface CitedTextProps {
  text: string;
  sources: Map<string, Source>;
  /** The claims made in this text, in the order they appear. */
  claims: Claim[];
  selected: Claim | null;
  onCite: (sourceId: string) => void;
  onSelect: (claim: Claim) => void;
  /** Shown at the end when the text does not already cite it. */
  fallbackCitation?: string;
}

const MARKER = /(\[\s*s\d+(?:\s*[,;]\s*s\d+)*\s*\]|\[citation needed\])/gi;

/** Divides text into claims and the plain text between them. */
function segments(text: string, claims: Claim[]): { text: string; claim?: Claim }[] {
  const parts: { text: string; claim?: Claim }[] = [];
  let position = 0;
  for (const claim of claims) {
    const start = text.indexOf(claim.text, position);
    if (start < 0) continue;
    parts.push({ text: text.slice(position, start) }, { text: claim.text, claim });
    position = start + claim.text.length;
  }
  return [...parts, { text: text.slice(position) }];
}

/** Renders paragraphs with linked citations and a verdict after each cited claim. */
export default function CitedText({ text, sources, claims, selected, onCite, onSelect, fallbackCitation }: CitedTextProps) {
  const badge = (id: string, key: string) => {
    const source = sources.get(id);
    return source ? (
      <button
        key={key}
        type="button"
        className="citation-badge"
        title={source.title}
        aria-label={`Source ${id.slice(1)}: ${source.title}`}
        onClick={() => onCite(id)}
      >
        {id.slice(1)}
      </button>
    ) : null;
  };

  const withCitations = (part: string): ReactNode[] =>
    part.split(MARKER).map((piece, index) => {
      if (index % 2 === 0) return <Fragment key={index}>{piece}</Fragment>;
      if (/citation needed/i.test(piece)) {
        return (
          <mark key={index} className="rounded bg-transparent px-1 text-xs font-medium text-warning" title="The writer cited a source that does not exist in this run">
            [citation needed]
          </mark>
        );
      }
      return (piece.toLowerCase().match(/s\d+/g) ?? []).map((id) => badge(id, `${index}-${id}`));
    });

  const isCited = fallbackCitation && new RegExp(`\\b${fallbackCitation}\\b`, "i").test((text.match(MARKER) ?? []).join());
  const paragraphs = text.split(/\n\s*\n/).filter((paragraph) => paragraph.trim());
  let remaining = claims;
  return paragraphs.map((paragraph, index) => {
    const parts = segments(paragraph, remaining);
    const used = new Set(parts.map((part) => part.claim));
    remaining = remaining.filter((claim) => !used.has(claim));
    return (
      <p key={index} className="mb-4 whitespace-pre-line">
        {parts.map(({ text: part, claim }, position) =>
          claim ? (
            <span key={position} className={claim === selected ? "claim-selected" : undefined}>
              {withCitations(part)}
              <button type="button" className="claim-mark" title="Show the evidence for this claim" onClick={() => onSelect(claim)}>
                <ClaimVerdictLabel verdict={claim.verdict} compact />
              </button>
            </span>
          ) : (
            <Fragment key={position}>{withCitations(part)}</Fragment>
          ),
        )}
        {fallbackCitation && !isCited && index === paragraphs.length - 1 && <> {badge(fallbackCitation, "fallback")}</>}
      </p>
    );
  });
}
