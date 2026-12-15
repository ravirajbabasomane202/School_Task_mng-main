import { useState } from 'react';
import toast from 'react-hot-toast';
import { Download, Eye, Paperclip, Trash2 } from 'lucide-react';
import FilePreviewModal from './FilePreviewModal';
import { downloadAuthenticatedUpload, fetchAuthenticatedUpload } from '../../utils/fileDownload';
import { fileExt, formatFileSize, isPreviewable, type AttachmentRecord } from '../../utils/attachments';

interface Props {
  files: AttachmentRecord[];
  /** When given, a remove button is shown for each file. */
  onRemove?: (file: AttachmentRecord) => void;
  emptyText?: string;
}

/** Files already stored on the server: name, type, size, preview and download (both send the auth token). */
export default function AttachmentList({ files, onRemove, emptyText = 'No files attached' }: Props) {
  const [preview, setPreview] = useState<{ name: string; blob: Blob; path: string } | null>(null);

  if (files.length === 0) return <p className="text-[13px] text-[#6B7F99]">{emptyText}</p>;

  const open = async (f: AttachmentRecord) => {
    try {
      setPreview({ name: f.file_name, blob: await fetchAuthenticatedUpload(f.file_path), path: f.file_path });
    } catch { toast.error('Could not open this file'); }
  };
  const download = async (f: AttachmentRecord) => {
    try { await downloadAuthenticatedUpload(f.file_path, f.file_name); } catch { toast.error('Could not download this file'); }
  };

  return (
    <>
      <ul className="divide-y divide-[#E3EBF5] rounded-[8px] border border-[#D5E0EE]">
        {files.map((f) => {
          const ext = f.file_type || fileExt(f.file_name);
          return (
            <li key={f.id} className="flex items-center gap-2 px-3 py-2 text-[13px]">
              <Paperclip size={14} className="shrink-0 text-[#6B7F99]" />
              <span className="min-w-0 flex-1 truncate" title={f.file_name}>{f.file_name}</span>
              <span className="shrink-0 rounded bg-[#EAF1FB] px-1.5 py-0.5 text-[10px] font-semibold uppercase text-[#185FA5]">{ext}</span>
              {f.file_size > 0 && <span className="shrink-0 text-[11px] text-[#6B7F99]">{formatFileSize(f.file_size)}</span>}
              {isPreviewable(ext) && (
                <button type="button" aria-label={`Preview ${f.file_name}`} onClick={() => void open(f)} className="p-1 text-[#185FA5]"><Eye size={15} /></button>
              )}
              <button type="button" aria-label={`Download ${f.file_name}`} onClick={() => void download(f)} className="p-1 text-[#185FA5]"><Download size={15} /></button>
              {onRemove && (
                <button type="button" aria-label={`Remove ${f.file_name}`} onClick={() => onRemove(f)} className="p-1 text-[#C13F3A]"><Trash2 size={15} /></button>
              )}
            </li>
          );
        })}
      </ul>
      <FilePreviewModal
        source={preview} onClose={() => setPreview(null)}
        onDownload={preview ? () => void downloadAuthenticatedUpload(preview.path, preview.name) : undefined}
      />
    </>
  );
}
