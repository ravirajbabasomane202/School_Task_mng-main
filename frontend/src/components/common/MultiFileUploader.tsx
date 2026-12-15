import { useRef, useState } from 'react';
import { Download, Eye, Paperclip, Trash2, Upload } from 'lucide-react';
import FilePreviewModal from './FilePreviewModal';
import {
  ATTACHMENT_ACCEPT, MAX_ATTACHMENTS, MAX_ATTACHMENT_BYTES, addFiles, fileExt, formatFileSize, isPreviewable,
} from '../../utils/attachments';

interface Props {
  files: File[];
  onChange: (files: File[]) => void;
  label?: string;
  required?: boolean;
  disabled?: boolean;
  /** Error from the parent (e.g. "upload proof before completing"). */
  error?: string | null;
}

/** Pick several files at once, add more later, preview / download / remove each before submitting. */
export default function MultiFileUploader({ files, onChange, label, required, disabled, error }: Props) {
  const inputRef = useRef<HTMLInputElement>(null);
  const [errors, setErrors] = useState<string[]>([]);
  const [preview, setPreview] = useState<File | null>(null);

  const handlePick = (list: FileList | null) => {
    if (!list || list.length === 0) return;
    const result = addFiles(files, Array.from(list));
    setErrors(result.errors);
    onChange(result.files);
    if (inputRef.current) inputRef.current.value = '';   // allow picking the same file again after removing it
  };

  const download = (file: File) => {
    const url = URL.createObjectURL(file);
    const a = document.createElement('a');
    a.href = url; a.download = file.name;
    document.body.appendChild(a); a.click(); a.remove();
    URL.revokeObjectURL(url);
  };

  const shownErrors = [...(error ? [error] : []), ...errors];

  return (
    <div>
      {label && (
        <span className="mb-1 block text-[12px] font-medium text-[#36506C]">
          {label} {required && <span className="text-[#C13F3A]">*</span>}
        </span>
      )}
      <input
        ref={inputRef} type="file" multiple accept={ATTACHMENT_ACCEPT} disabled={disabled}
        className="hidden" data-testid="multi-file-input"
        onChange={(e) => handlePick(e.target.files)}
      />
      <button
        type="button" disabled={disabled || files.length >= MAX_ATTACHMENTS}
        onClick={() => inputRef.current?.click()}
        className="flex w-full items-center justify-center gap-2 rounded-[8px] border border-dashed border-[#A9BCD6] bg-[#F5F8FC] px-3 py-3 text-[13px] font-medium text-[#185FA5] hover:bg-[#EAF1FB] disabled:opacity-50"
      >
        <Upload size={16} />
        {files.length === 0 ? 'Choose files' : 'Add more files'}
      </button>
      <p className="mt-1 text-[11px] text-[#6B7F99]">
        Select several files at once. Images, PDF, Word, Excel, CSV, PowerPoint, TXT/RTF, ZIP · max {MAX_ATTACHMENT_BYTES / (1024 * 1024)} MB each · up to {MAX_ATTACHMENTS} files.
      </p>

      {shownErrors.length > 0 && (
        <ul role="alert" className="mt-2 space-y-1 rounded-[8px] bg-[#FDECEC] px-3 py-2 text-[12px] text-[#C13F3A]">
          {shownErrors.map((m) => <li key={m}>{m}</li>)}
        </ul>
      )}

      {files.length > 0 && (
        <ul className="mt-2 divide-y divide-[#E3EBF5] rounded-[8px] border border-[#D5E0EE]" aria-label="Selected files">
          {files.map((f, i) => (
            <li key={`${f.name}-${f.size}-${f.lastModified}`} className="flex items-center gap-2 px-3 py-2 text-[13px]">
              <Paperclip size={14} className="shrink-0 text-[#6B7F99]" />
              <span className="min-w-0 flex-1 truncate" title={f.name}>{f.name}</span>
              <span className="shrink-0 rounded bg-[#EAF1FB] px-1.5 py-0.5 text-[10px] font-semibold uppercase text-[#185FA5]">{fileExt(f.name)}</span>
              <span className="shrink-0 text-[11px] text-[#6B7F99]">{formatFileSize(f.size)}</span>
              {isPreviewable(fileExt(f.name)) && (
                <button type="button" aria-label={`Preview ${f.name}`} onClick={() => setPreview(f)} className="p-1 text-[#185FA5] hover:text-[#0F3F70]"><Eye size={15} /></button>
              )}
              <button type="button" aria-label={`Download ${f.name}`} onClick={() => download(f)} className="p-1 text-[#185FA5] hover:text-[#0F3F70]"><Download size={15} /></button>
              <button
                type="button" aria-label={`Remove ${f.name}`} disabled={disabled}
                onClick={() => { onChange(files.filter((_, j) => j !== i)); setErrors([]); }}
                className="p-1 text-[#C13F3A] hover:text-[#8E2420]"
              ><Trash2 size={15} /></button>
            </li>
          ))}
        </ul>
      )}
      <FilePreviewModal source={preview ? { name: preview.name, blob: preview } : null} onClose={() => setPreview(null)} onDownload={preview ? () => download(preview) : undefined} />
    </div>
  );
}
