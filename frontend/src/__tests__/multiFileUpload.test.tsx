import { describe, expect, it, vi } from 'vitest';
import { render, screen, fireEvent, within } from '@testing-library/react';
import { useState } from 'react';
import MultiFileUploader from '../components/common/MultiFileUploader';
import { addFiles, formatFileSize, validateFile, MAX_ATTACHMENTS, MAX_ATTACHMENT_BYTES } from '../utils/attachments';

const file = (name: string, size = 100, type = 'application/octet-stream') => {
  const f = new File(['x'], name, { type });
  Object.defineProperty(f, 'size', { value: size });
  return f;
};

describe('attachment validation', () => {
  it.each(['a.jpg', 'a.jpeg', 'a.png', 'a.gif', 'a.webp', 'a.svg', 'a.pdf', 'a.doc', 'a.docx', 'a.txt', 'a.rtf',
    'a.xls', 'a.xlsx', 'a.csv', 'a.ppt', 'a.pptx', 'A.PDF'])('accepts %s', (name) => {
    expect(validateFile(file(name))).toBeNull();
  });

  it('rejects unsupported types and oversized / empty files with clear messages', () => {
    expect(validateFile(file('virus.exe'))).toMatch(/"virus.exe" is not a supported file type/);
    expect(validateFile(file('big.pdf', MAX_ATTACHMENT_BYTES + 1))).toMatch(/too large/);
    expect(validateFile(file('empty.pdf', 0))).toMatch(/empty/);
  });

  it('merges new files into the selection, skipping duplicates and invalid ones, and caps the total', () => {
    const a = file('a.pdf');
    const first = addFiles([], [a, file('b.png'), file('bad.exe')]);
    expect(first.files.map((f) => f.name)).toEqual(['a.pdf', 'b.png']);
    expect(first.errors).toHaveLength(1);
    expect(addFiles(first.files, [a]).files).toHaveLength(2);           // duplicate ignored
    const many = Array.from({ length: MAX_ATTACHMENTS + 2 }, (_, i) => file(`f${i}.pdf`));
    expect(addFiles([], many).files).toHaveLength(MAX_ATTACHMENTS);
  });

  it('formats sizes', () => {
    expect(formatFileSize(512)).toBe('512 B');
    expect(formatFileSize(2048)).toBe('2.0 KB');
    expect(formatFileSize(3 * 1024 * 1024)).toBe('3.0 MB');
  });
});

function Harness({ onChange }: { onChange?: (f: File[]) => void }) {
  const [files, setFiles] = useState<File[]>([]);
  return <MultiFileUploader label="Task Proof" required files={files} onChange={(f) => { setFiles(f); onChange?.(f); }} />;
}

describe('MultiFileUploader', () => {
  it('selects several files, shows name / type / size, lets the user add more and remove one', () => {
    const onChange = vi.fn();
    render(<Harness onChange={onChange} />);
    const input = screen.getByTestId('multi-file-input') as HTMLInputElement;
    expect(input.multiple).toBe(true);

    fireEvent.change(input, { target: { files: [file('report.pdf', 2048), file('photo.png', 3 * 1024 * 1024)] } });
    const list = screen.getByRole('list', { name: 'Selected files' });
    expect(within(list).getByText('report.pdf')).toBeInTheDocument();
    expect(within(list).getByText('2.0 KB')).toBeInTheDocument();
    expect(within(list).getByText('3.0 MB')).toBeInTheDocument();
    expect(screen.getByText('Add more files')).toBeInTheDocument();

    fireEvent.change(input, { target: { files: [file('sheet.xlsx', 500)] } });      // add more later
    expect(within(screen.getByRole('list', { name: 'Selected files' })).getAllByRole('listitem')).toHaveLength(3);

    fireEvent.click(screen.getByLabelText('Remove photo.png'));
    expect(onChange).toHaveBeenLastCalledWith(expect.arrayContaining([expect.objectContaining({ name: 'report.pdf' })]));
    expect(screen.queryByText('photo.png')).not.toBeInTheDocument();
  });

  it('shows a clear error for unsupported or oversized files and still keeps the valid ones', () => {
    render(<Harness />);
    const input = screen.getByTestId('multi-file-input') as HTMLInputElement;
    fireEvent.change(input, { target: { files: [file('ok.docx'), file('run.exe'), file('huge.pdf', MAX_ATTACHMENT_BYTES + 5)] } });
    const alert = screen.getByRole('alert');
    expect(alert).toHaveTextContent('"run.exe" is not a supported file type');
    expect(alert).toHaveTextContent('"huge.pdf" is too large');
    expect(screen.getByText('ok.docx')).toBeInTheDocument();
    expect(screen.queryByText('run.exe', { selector: 'span.truncate' })).not.toBeInTheDocument();
  });
});
