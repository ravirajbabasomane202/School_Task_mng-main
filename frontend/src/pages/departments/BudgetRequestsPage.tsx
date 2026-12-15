import React, { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useSelector } from 'react-redux';
import toast from 'react-hot-toast';
import Button from '../../components/common/Button';
import Modal from '../../components/common/Modal';
import PageContainer from '../../components/common/PageContainer';
import ResponsiveTable from '../../components/common/ResponsiveTable';
import MultiFileUploader from '../../components/common/MultiFileUploader';
import AttachmentList from '../../components/common/AttachmentList';
import {
  addBudgetAttachments, createBudgetRequest, deleteBudgetAttachment, deleteBudgetRequest, getBudgetRequest,
  getBudgetRequests, reviewBudgetRequest,
} from '../../services/budgetRequestService';
import type { BudgetRequest, BudgetRequestPayload, BudgetRequestStatus } from '../../types/budgetRequest.types';
import type { RootState } from '../../store';

const STATUS_COLOR: Record<BudgetRequestStatus, string> = {
  PENDING: 'bg-amber-100 text-amber-700',
  APPROVED: 'bg-green-100 text-green-700',
  REJECTED: 'bg-red-100 text-red-700',
};

const today = () => new Date().toISOString().slice(0, 10);
const emptyForm = (): BudgetRequestPayload => ({
  title: '', description: '', requested_amount: '', request_date: today(), required_date: '', remarks: '',
});
const money = (n: number) => `₦${n.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;

/** Server message when there is one (validation, file type/size), otherwise a fallback. */
function apiMessage(err: unknown, fallback: string): string {
  const message = (err as { response?: { data?: { message?: string } } })?.response?.data?.message;
  return message || fallback;
}

const inputClass =
  'mt-1 w-full rounded-[10px] border border-[#D5E0EE] bg-white px-3 py-2 text-sm text-[#1E293B] focus:border-[#185FA5] focus:outline-none';

const BudgetRequestsPage: React.FC = () => {
  const user = useSelector((state: RootState) => state.auth.user);
  const qc = useQueryClient();
  const canReview = ['CHAIRMAN', 'PRINCIPAL', 'FINANCE'].includes(user?.role ?? '');

  const [filterStatus, setFilterStatus] = useState('ALL');
  const [showCreate, setShowCreate] = useState(false);
  const [form, setForm] = useState<BudgetRequestPayload>(emptyForm);
  const [files, setFiles] = useState<File[]>([]);
  const [formError, setFormError] = useState<string | null>(null);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [extraFiles, setExtraFiles] = useState<File[]>([]);
  const [reviewNote, setReviewNote] = useState('');

  const { data: requests = [], isLoading } = useQuery({
    queryKey: ['budget-requests', filterStatus],
    queryFn: () => getBudgetRequests(filterStatus),
  });
  const { data: detail } = useQuery({
    queryKey: ['budget-request', selectedId],
    queryFn: () => getBudgetRequest(selectedId as number),
    enabled: selectedId !== null,
  });

  const refresh = (id?: number) => {
    void qc.invalidateQueries({ queryKey: ['budget-requests'] });
    if (id) void qc.invalidateQueries({ queryKey: ['budget-request', id] });
  };

  const createMutation = useMutation({
    mutationFn: () => createBudgetRequest(form, files),
    onSuccess: () => {
      refresh();
      setShowCreate(false); setForm(emptyForm()); setFiles([]); setFormError(null);
      toast.success('Budget request submitted');
    },
    onError: (e) => setFormError(apiMessage(e, 'Failed to submit the budget request')),
  });
  const addMutation = useMutation({
    mutationFn: (id: number) => addBudgetAttachments(id, extraFiles),
    onSuccess: (_d, id) => { refresh(id); setExtraFiles([]); toast.success('Files uploaded'); },
    onError: (e) => toast.error(apiMessage(e, 'Upload failed')),
  });
  const removeAttachment = useMutation({
    mutationFn: ({ id, attachmentId }: { id: number; attachmentId: number }) => deleteBudgetAttachment(id, attachmentId),
    onSuccess: (_d, v) => { refresh(v.id); toast.success('Attachment removed'); },
    onError: (e) => toast.error(apiMessage(e, 'Could not remove the attachment')),
  });
  const reviewMutation = useMutation({
    mutationFn: ({ id, status }: { id: number; status: 'APPROVED' | 'REJECTED' }) => reviewBudgetRequest(id, status, reviewNote),
    onSuccess: (_d, v) => { refresh(v.id); setReviewNote(''); toast.success('Review saved'); },
    onError: (e) => toast.error(apiMessage(e, 'Review failed')),
  });
  const deleteMutation = useMutation({
    mutationFn: (id: number) => deleteBudgetRequest(id),
    onSuccess: () => { refresh(); setSelectedId(null); toast.success('Budget request deleted'); },
    onError: (e) => toast.error(apiMessage(e, 'Could not delete the request')),
  });

  const set = (key: keyof BudgetRequestPayload) =>
    (e: React.ChangeEvent<HTMLInputElement | HTMLTextAreaElement>) => { setForm((f) => ({ ...f, [key]: e.target.value })); setFormError(null); };

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!form.title.trim() || !form.description.trim()) return setFormError('Title and description / purpose are required.');
    if (!(Number(form.requested_amount) > 0)) return setFormError('Enter a requested amount greater than 0.');
    if (!form.required_date) return setFormError('Choose the date the budget is required by.');
    if (form.required_date < form.request_date) return setFormError('The required date must be on or after the request date.');
    setFormError(null);
    createMutation.mutate();
  };

  const stats = {
    total: requests.length,
    pending: requests.filter((r) => r.status === 'PENDING').length,
    approved: requests.filter((r) => r.status === 'APPROVED').length,
    rejected: requests.filter((r) => r.status === 'REJECTED').length,
  };

  const open: BudgetRequest | undefined = detail && detail.id === selectedId ? detail : undefined;

  return (
    <PageContainer className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-xl font-semibold text-[#1E293B]">Budget Requests</h1>
          <p className="mt-1 text-sm text-[#5B6E8C]">Request budget and attach supporting quotations and documents</p>
        </div>
        <Button onClick={() => setShowCreate(true)}>+ New Budget Request</Button>
      </div>

      <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
        {([['Total', stats.total, 'text-[#1E293B]'], ['Pending', stats.pending, 'text-amber-600'],
          ['Approved', stats.approved, 'text-green-600'], ['Rejected', stats.rejected, 'text-red-600']] as const).map(([label, value, cls]) => (
          <div key={label} className="rounded-xl border border-[#EFF2F6] bg-white p-4">
            <p className="text-xs text-[#8A99B0]">{label}</p>
            <p className={`text-2xl font-bold ${cls}`}>{value}</p>
          </div>
        ))}
      </div>

      <div className="flex items-center gap-2">
        <label htmlFor="br-filter" className="text-xs font-medium text-[#5B6E8C]">Status</label>
        <select id="br-filter" value={filterStatus} onChange={(e) => setFilterStatus(e.target.value)}
          className="rounded-[10px] border border-[#D5E0EE] bg-white px-3 py-1.5 text-sm">
          {['ALL', 'PENDING', 'APPROVED', 'REJECTED'].map((s) => <option key={s} value={s}>{s === 'ALL' ? 'All' : s.charAt(0) + s.slice(1).toLowerCase()}</option>)}
        </select>
      </div>

      <div className="overflow-hidden rounded-xl border border-[#EFF2F6] bg-white">
        {isLoading ? (
          <div className="py-12 text-center text-sm text-[#8A99B0]">Loading…</div>
        ) : requests.length === 0 ? (
          <div className="py-12 text-center text-sm text-[#8A99B0]">No budget requests found.</div>
        ) : (
          <ResponsiveTable minWidth={760}>
            <table className="w-full text-sm">
              <thead className="border-b border-[#EFF2F6] bg-[#F8F9FC]">
                <tr>{['Title', 'Requested By', 'Amount', 'Required By', 'Files', 'Status', ''].map((h) => (
                  <th key={h} className="px-4 py-3 text-left text-xs font-semibold text-[#8A99B0]">{h}</th>))}</tr>
              </thead>
              <tbody className="divide-y divide-[#F1F4F9]">
                {requests.map((r) => (
                  <tr key={r.id} className="transition hover:bg-[#F8F9FC]">
                    <td className="px-4 py-3 font-medium text-[#1E293B]">{r.title}</td>
                    <td className="px-4 py-3 text-[#5B6E8C]">{r.requested_by_name}{r.department_name ? ` · ${r.department_name}` : ''}</td>
                    <td className="px-4 py-3 text-[#5B6E8C]">{money(r.requested_amount)}</td>
                    <td className="px-4 py-3 text-xs text-[#8A99B0]">{r.required_date}</td>
                    <td className="px-4 py-3 text-xs text-[#5B6E8C]">{r.attachment_count}</td>
                    <td className="px-4 py-3"><span className={`rounded-full px-2 py-0.5 text-xs font-medium ${STATUS_COLOR[r.status]}`}>{r.status}</span></td>
                    <td className="px-4 py-3"><button className="text-xs text-blue-600 hover:underline" onClick={() => setSelectedId(r.id)}>View</button></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </ResponsiveTable>
        )}
      </div>

      <Modal isOpen={showCreate} onClose={() => setShowCreate(false)} title="New Budget Request">
        <form onSubmit={handleSubmit} className="space-y-4" noValidate>
          <label className="block text-sm font-medium text-[#36506C]">Budget Request Title *
            <input className={inputClass} value={form.title} onChange={set('title')} maxLength={200} />
          </label>
          <label className="block text-sm font-medium text-[#36506C]">Description / Purpose *
            <textarea className={inputClass} rows={3} value={form.description} onChange={set('description')} />
          </label>
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-3">
            <label className="block text-sm font-medium text-[#36506C]">Requested Amount (₦) *
              <input className={inputClass} type="number" min="0" step="0.01" value={form.requested_amount} onChange={set('requested_amount')} />
            </label>
            <label className="block text-sm font-medium text-[#36506C]">Request Date
              <input className={inputClass} type="date" value={form.request_date} onChange={set('request_date')} />
            </label>
            <label className="block text-sm font-medium text-[#36506C]">Required Date *
              <input className={inputClass} type="date" min={form.request_date} value={form.required_date} onChange={set('required_date')} />
            </label>
          </div>
          <label className="block text-sm font-medium text-[#36506C]">Additional Remarks
            <textarea className={inputClass} rows={2} value={form.remarks} onChange={set('remarks')} />
          </label>
          <MultiFileUploader label="Quotations & supporting documents" files={files} onChange={(f) => { setFiles(f); setFormError(null); }} />
          {formError && <p role="alert" className="text-sm text-[#C13F3A]">{formError}</p>}
          <div className="flex justify-end gap-2">
            <Button type="button" variant="ghost" onClick={() => setShowCreate(false)}>Cancel</Button>
            <Button type="submit" disabled={createMutation.isPending}>
              {createMutation.isPending ? 'Submitting…' : 'Submit Request'}
            </Button>
          </div>
        </form>
      </Modal>

      <Modal isOpen={selectedId !== null} onClose={() => { setSelectedId(null); setExtraFiles([]); }} title={open?.title ?? 'Budget Request'}>
        {!open ? <p className="py-6 text-center text-sm text-[#8A99B0]">Loading…</p> : (
          <div className="space-y-4 text-sm">
            <div className="flex flex-wrap items-center gap-2">
              <span className={`rounded-full px-2 py-0.5 text-xs font-medium ${STATUS_COLOR[open.status]}`}>{open.status}</span>
              <span className="text-lg font-semibold text-[#1E293B]">{money(open.requested_amount)}</span>
            </div>
            <p className="whitespace-pre-wrap text-[#36506C]">{open.description}</p>
            <dl className="grid grid-cols-2 gap-2 text-xs text-[#5B6E8C]">
              <div><dt className="text-[#8A99B0]">Requested by</dt><dd>{open.requested_by_name}</dd></div>
              <div><dt className="text-[#8A99B0]">Department</dt><dd>{open.department_name ?? '—'}</dd></div>
              <div><dt className="text-[#8A99B0]">Request date</dt><dd>{open.request_date}</dd></div>
              <div><dt className="text-[#8A99B0]">Required date</dt><dd>{open.required_date}</dd></div>
            </dl>
            {open.remarks && <p className="rounded bg-[#F5F8FC] p-2 text-xs text-[#36506C]">{open.remarks}</p>}
            {open.reviewed_by_name && (
              <p className="text-xs text-[#5B6E8C]">Reviewed by {open.reviewed_by_name}{open.review_note ? `: ${open.review_note}` : ''}</p>
            )}

            <div>
              <p className="mb-1 text-xs font-semibold uppercase text-[#8A99B0]">Quotations & documents ({open.attachments?.length ?? 0})</p>
              <AttachmentList
                files={open.attachments ?? []}
                onRemove={open.can_manage ? (f) => removeAttachment.mutate({ id: open.id, attachmentId: f.id }) : undefined}
              />
            </div>

            {open.can_manage && (
              <div className="space-y-2">
                <MultiFileUploader label="Add more files" files={extraFiles} onChange={setExtraFiles} />
                {extraFiles.length > 0 && (
                  <Button onClick={() => addMutation.mutate(open.id)} disabled={addMutation.isPending}>
                    {addMutation.isPending ? 'Uploading…' : `Upload ${extraFiles.length} file(s)`}
                  </Button>
                )}
              </div>
            )}

            {canReview && open.can_review && (
              <div className="space-y-2 border-t border-[#EFF2F6] pt-3">
                <textarea className={inputClass} rows={2} placeholder="Review note (required to reject)" value={reviewNote} onChange={(e) => setReviewNote(e.target.value)} />
                <div className="flex gap-2">
                  <Button onClick={() => reviewMutation.mutate({ id: open.id, status: 'APPROVED' })} disabled={reviewMutation.isPending}>Approve</Button>
                  <Button variant="danger" onClick={() => reviewMutation.mutate({ id: open.id, status: 'REJECTED' })} disabled={reviewMutation.isPending || !reviewNote.trim()}>Reject</Button>
                </div>
              </div>
            )}

            {open.can_manage && (
              <button type="button" className="text-xs text-red-600 hover:underline"
                onClick={() => { if (window.confirm('Delete this budget request and its files?')) deleteMutation.mutate(open.id); }}>
                Delete request
              </button>
            )}
          </div>
        )}
      </Modal>
    </PageContainer>
  );
};

export default BudgetRequestsPage;
