import { useEffect, useState } from 'react';
import Modal from './Modal';
import Button from './Button';
import { fileExt, isImageExt, mimeForExt } from '../../utils/attachments';

interface Props {
  /** File to show. `blob` is either a local File or a Blob fetched with auth. */
  source: { name: string; blob: Blob } | null;
  onClose: () => void;
  onDownload?: () => void;
}

/**
 * In-app preview. Everything is rendered inside this page without ever navigating to the blob
 * (an SVG opened as a page could run scripts): images go in an <img>, PDFs in an <iframe>
 * with the type forced from the extension, text as plain text.
 */
export default function FilePreviewModal({ source, onClose, onDownload }: Props) {
  const [url, setUrl] = useState<string | null>(null);
  const [text, setText] = useState<string | null>(null);
  const ext = source ? fileExt(source.name) : '';

  useEffect(() => {
    if (!source) return undefined;
    setText(null);
    if (ext === 'txt' || ext === 'csv') {
      void source.blob.text().then((t) => setText(t.slice(0, 200_000)));
      setUrl(null);
      return undefined;
    }
    const typed = new Blob([source.blob], { type: mimeForExt(ext) });
    const objectUrl = URL.createObjectURL(typed);
    setUrl(objectUrl);
    return () => URL.revokeObjectURL(objectUrl);
  }, [source, ext]);

  return (
    <Modal
      isOpen={Boolean(source)}
      onClose={onClose}
      title={source?.name ?? 'Preview'}
      footer={
        <div className="flex justify-end gap-2">
          {onDownload && <Button variant="ghost" onClick={onDownload}>Download</Button>}
          <Button onClick={onClose}>Close</Button>
        </div>
      }
    >
      {isImageExt(ext) && url && (
        <img src={url} alt={source?.name} className="mx-auto max-h-[70vh] max-w-full object-contain" />
      )}
      {ext === 'pdf' && url && <iframe src={url} title={source?.name} className="h-[70vh] w-full rounded border border-[#D5E0EE]" />}
      {text !== null && (
        <pre className="max-h-[70vh] overflow-auto whitespace-pre-wrap break-words rounded bg-[#F5F8FC] p-3 text-xs text-[#1D3557]">{text}</pre>
      )}
    </Modal>
  );
}
