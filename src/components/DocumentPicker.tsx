import { ChangeEvent, useEffect, useState } from "react";
import { Loader, Trash2, Upload } from "lucide-react";
import { deleteDocument, listDocuments, uploadDocument, UploadedDocument } from "../lib/api";
import { plural } from "../lib/format";

interface DocumentPickerProps {
  selected: string[];
  maxSelected: number;
  onChange: (update: (current: string[]) => string[]) => void;
  onBusy: (busy: boolean) => void;
  /** New uploads are put in this project. */
  projectId?: string | null;
}

/** Uploads papers to the account's library and chooses which ones a run should use. */
export default function DocumentPicker({ selected, maxSelected, onChange, onBusy, projectId }: DocumentPickerProps) {
  const [library, setLibrary] = useState<UploadedDocument[] | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);
  const [uploading, setUploading] = useState<string | null>(null);
  const [deleting, setDeleting] = useState(false);
  const [errors, setErrors] = useState<string[]>([]);
  const busy = uploading !== null || deleting;

  useEffect(() => {
    let active = true;
    listDocuments().then(
      (documents) => { if (active) setLibrary(documents); },
      (cause: Error) => { if (active) setLoadError(cause.message); },
    );
    return () => { active = false; };
  }, [attempt]);

  const upload = async (event: ChangeEvent<HTMLInputElement>) => {
    const input = event.target;
    const files = [...(input.files ?? [])];
    input.value = ""; // lets the same file be chosen again
    if (files.length === 0) return;
    setErrors([]);
    onBusy(true);
    for (const file of files) {
      setUploading(file.name);
      try {
        const added = await uploadDocument(file, projectId);
        setLibrary((current) => [added, ...(current ?? [])]);
        onChange((current) => current.length < maxSelected ? [...current, added.id] : current);
      } catch (cause) {
        setErrors((current) => [...current, `${file.name}: ${cause instanceof Error ? cause.message : "upload failed"}`]);
      }
    }
    setUploading(null);
    onBusy(false);
  };

  const remove = async (item: UploadedDocument) => {
    if (!window.confirm(`Delete "${item.name}" from your library? Past reports keep their quotes, but the file can't be opened again.`)) return;
    setDeleting(true);
    setErrors([]);
    onBusy(true);
    try {
      await deleteDocument(item.id);
      setLibrary((current) => current?.filter(({ id }) => id !== item.id) ?? null);
      onChange((current) => current.filter((id) => id !== item.id));
    } catch (cause) {
      setErrors([cause instanceof Error ? cause.message : "Couldn't delete the file."]);
    } finally {
      setDeleting(false);
      onBusy(false);
    }
  };

  return (
    <fieldset className="text-sm">
      <legend className="mb-1.5">Papers and files</legend>
      <label className="inline-flex cursor-pointer items-center gap-2 rounded border border-border px-3 py-2 text-xs font-medium focus-within:outline-2 focus-within:outline-ring hover:bg-secondary">
        {uploading ? <Loader size={13} className="animate-spin" /> : <Upload size={13} />}
        {uploading ? `Reading ${uploading}` : "Upload PDF, Word or text"}
        <input type="file" multiple accept=".pdf,.docx,.txt,.md,.tex,.csv" disabled={busy || library === null} onChange={upload} className="sr-only" />
      </label>
      {library === null && !loadError && <p role="status" className="mt-2 text-xs text-muted-foreground">Loading files</p>}
      {loadError && (
        <div className="mt-2 text-xs">
          <p role="alert" className="text-danger">{loadError}</p>
          <button type="button" className="mt-1 text-link underline" onClick={() => {
            setLoadError(null);
            setAttempt((current) => current + 1);
          }}>Try again</button>
        </div>
      )}
      {selected.length >= maxSelected && <p className="mt-2 text-xs text-muted-foreground">You can attach up to {maxSelected} files.</p>}
      {errors.map((message) => <p key={message} role="alert" className="mt-2 text-xs text-danger">{message}</p>)}
      <ul className="mt-2 flex max-h-52 flex-col overflow-y-auto">
        {library?.map((item) => (
          <li key={item.id} className="flex items-center gap-2">
            <label className="flex min-w-0 flex-1 cursor-pointer items-center gap-2 py-1.5 text-xs">
              <input
                type="checkbox"
                checked={selected.includes(item.id)}
                disabled={deleting || (selected.length >= maxSelected && !selected.includes(item.id))}
                onChange={(event) => {
                  const { checked } = event.target;
                  onChange((current) => {
                    if (!checked) return current.filter((id) => id !== item.id);
                    return current.length < maxSelected ? [...current, item.id] : current;
                  });
                }}
                className="accent-primary"
              />
              <span className="truncate">{item.name}</span>
              {item.pages && <span className="shrink-0 text-muted-foreground">{plural(item.pages, "page")}</span>}
            </label>
            <button type="button" disabled={busy} aria-label={`Delete ${item.name}`} onClick={() => remove(item)} className="rounded p-1.5 text-muted-foreground hover:text-danger disabled:opacity-50">
              <Trash2 size={12} />
            </button>
          </li>
        ))}
      </ul>
    </fieldset>
  );
}
