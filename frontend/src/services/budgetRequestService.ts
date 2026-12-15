import api from './api';
interface ApiResponse<T> {
  success: boolean;
  message: string;
  data: T;
}
import type { BudgetRequest, BudgetRequestPayload } from '../types/budgetRequest.types';

export const BUDGET_ENDPOINTS = {
  list: '/budget-requests',
  detail: (id: number) => `/budget-requests/${id}`,
  attachments: (id: number) => `/budget-requests/${id}/attachments`,
  attachment: (id: number, attachmentId: number) => `/budget-requests/${id}/attachments/${attachmentId}`,
  review: (id: number) => `/budget-requests/${id}/review`,
} as const;

export const getBudgetRequests = async (status?: string): Promise<BudgetRequest[]> => {
  const response = await api.get<ApiResponse<BudgetRequest[]>>(BUDGET_ENDPOINTS.list, {
    params: status && status !== 'ALL' ? { status } : undefined,
  });
  return response.data.data;
};

export const getBudgetRequest = async (id: number): Promise<BudgetRequest> => {
  const response = await api.get<ApiResponse<BudgetRequest>>(BUDGET_ENDPOINTS.detail(id));
  return response.data.data;
};

/** Creates and submits the request with all quotation files in ONE multipart request. */
export const createBudgetRequest = async (payload: BudgetRequestPayload, files: File[]): Promise<BudgetRequest> => {
  const formData = new FormData();
  Object.entries(payload).forEach(([key, value]) => formData.append(key, value));
  files.forEach((f) => formData.append('files', f));
  const response = await api.post<ApiResponse<BudgetRequest>>(BUDGET_ENDPOINTS.list, formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
  });
  return response.data.data;
};

export const addBudgetAttachments = async (id: number, files: File[]): Promise<BudgetRequest> => {
  const formData = new FormData();
  files.forEach((f) => formData.append('files', f));
  const response = await api.post<ApiResponse<BudgetRequest>>(BUDGET_ENDPOINTS.attachments(id), formData, {
    headers: { 'Content-Type': 'multipart/form-data' },
  });
  return response.data.data;
};

export const deleteBudgetAttachment = async (id: number, attachmentId: number): Promise<BudgetRequest> => {
  const response = await api.delete<ApiResponse<BudgetRequest>>(BUDGET_ENDPOINTS.attachment(id, attachmentId));
  return response.data.data;
};

export const deleteBudgetRequest = async (id: number): Promise<void> => {
  await api.delete(BUDGET_ENDPOINTS.detail(id));
};

export const reviewBudgetRequest = async (
  id: number, status: 'APPROVED' | 'REJECTED', review_note: string,
): Promise<BudgetRequest> => {
  const response = await api.put<ApiResponse<BudgetRequest>>(BUDGET_ENDPOINTS.review(id), { status, review_note });
  return response.data.data;
};
