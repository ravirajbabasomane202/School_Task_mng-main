import type { AttachmentRecord } from '../utils/attachments';

export type BudgetRequestStatus = 'PENDING' | 'APPROVED' | 'REJECTED';

export interface BudgetRequest {
  id: number;
  title: string;
  description: string;
  requested_amount: number;
  request_date: string;
  required_date: string;
  remarks: string | null;
  status: BudgetRequestStatus;
  department_id: number | null;
  department_name: string | null;
  requested_by: number;
  requested_by_name: string | null;
  requested_by_role: string | null;
  reviewed_by: number | null;
  reviewed_by_name: string | null;
  reviewed_at: string | null;
  review_note: string | null;
  attachment_count: number;
  attachments?: AttachmentRecord[];
  can_manage?: boolean;
  can_review?: boolean;
  created_at: string | null;
}

export interface BudgetRequestPayload {
  title: string;
  description: string;
  requested_amount: string;
  request_date: string;
  required_date: string;
  remarks: string;
}
