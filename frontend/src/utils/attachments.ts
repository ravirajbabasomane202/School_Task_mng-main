/**
 * Shared rules for multi-file uploads (budget request quotations, proof of completion).
 * MUST match backend/app/utils/file_utils.py (ATTACHMENT_EXTENSIONS, MAX_ATTACHMENT_BYTES,
 * MAX_ATTACHMENTS_PER_REQUEST) — the backend re-validates everything.
 */
export const ATTACHMENT_EXTENSIONS = [
  'jpg', 'jpeg', 'png', 'gif', 'webp', 'svg',
  'pdf', 'doc', 'docx', 'txt', 'rtf', 'odt',
  'xls', 'xlsx', 'csv', 'ods',
  'ppt', 'pptx', 'odp',
  'zip',
] as const;

export const MAX_ATTACHMENT_BYTES = 10 * 1024 * 1024;
export const MAX_ATTACHMENTS = 10;
export const ATTACHMENT_ACCEPT = ATTACHMENT_EXTENSIONS.map((e) => `.${e}`).join(',');

const IMAGE_EXT = ['jpg', 'jpeg', 'png', 'gif', 'webp', 'svg'];
const MIME_BY_EXT: Record<string, string> = {
  jpg: 'image/jpeg', jpeg: 'image/jpeg', png: 'image/png', gif: 'image/gif', webp: 'image/webp',
  svg: 'image/svg+xml', pdf: 'application/pdf', txt: 'text/plain', csv: 'text/plain',
};

export function fileExt(name: string): string {
  const i = name.lastIndexOf('.');
  return i >= 0 ? name.slice(i + 1).toLowerCase() : '';
}

export function formatFileSize(bytes: number | null | undefined): string {
  if (bytes == null) return '';
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

export const isImageExt = (ext: string) => IMAGE_EXT.includes(ext);
/** Types that can be shown in the in-app preview; everything else is download-only. */
export const isPreviewable = (ext: string) => isImageExt(ext) || ext === 'pdf' || ext === 'txt' || ext === 'csv';
export const mimeForExt = (ext: string) => MIME_BY_EXT[ext] ?? 'application/octet-stream';

/** Error message for one file, or null when it is acceptable. */
export function validateFile(file: File): string | null {
  const ext = fileExt(file.name);
  if (!(ATTACHMENT_EXTENSIONS as readonly string[]).includes(ext)) {
    return `"${file.name}" is not a supported file type. Allowed: ${ATTACHMENT_EXTENSIONS.map((e) => e.toUpperCase()).join(', ')}.`;
  }
  if (file.size === 0) return `"${file.name}" is empty.`;
  if (file.size > MAX_ATTACHMENT_BYTES) {
    return `"${file.name}" is too large (${formatFileSize(file.size)}). The maximum size per file is ${MAX_ATTACHMENT_BYTES / (1024 * 1024)} MB.`;
  }
  return null;
}

const sameFile = (a: File, b: File) => a.name === b.name && a.size === b.size && a.lastModified === b.lastModified;

/**
 * Merge newly picked files into the current selection. Invalid files are skipped and
 * reported in `errors`; duplicates are ignored silently; the total is capped.
 */
export function addFiles(current: File[], incoming: File[]): { files: File[]; errors: string[] } {
  const files = [...current];
  const errors: string[] = [];
  for (const f of incoming) {
    const problem = validateFile(f);
    if (problem) { errors.push(problem); continue; }
    if (files.some((x) => sameFile(x, f))) continue;
    if (files.length >= MAX_ATTACHMENTS) {
      errors.push(`You can attach at most ${MAX_ATTACHMENTS} files. "${f.name}" was not added.`);
      continue;
    }
    files.push(f);
  }
  return { files, errors };
}

export interface AttachmentRecord {
  id: number;
  file_name: string;
  file_path: string;
  file_type: string;
  mime_type: string | null;
  file_size: number;
  uploaded_by: number | null;
  uploaded_at: string | null;
}
