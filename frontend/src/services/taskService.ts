import { API_ENDPOINTS } from '../constants/apiEndpoints';
import type {
  CreateTaskPayload,
  TaskCatalogHeadline,
  Task,
  TaskFilters,
  UpdateTaskPayload
} from '../types/task.types';
import api from './api';

interface ApiResponse<T> {
  data: T;
  message: string;
  success: boolean;
}

const appendTaskPayload = (formData: FormData, payload: CreateTaskPayload | UpdateTaskPayload) => {
  Object.entries(payload).forEach(([key, value]) => {
    if (value === undefined || value === null || value === '') {
      return;
    }

    formData.append(key, String(value));
  });
};

const buildTaskFilters = (filters?: TaskFilters) => {
  if (!filters) {
    return undefined;
  }

  const params = new URLSearchParams();

  if (filters.status && filters.status !== 'ALL') {
    params.set('status', filters.status);
  }

  if (filters.priority && filters.priority !== 'ALL') {
    params.set('priority', filters.priority);
  }

  if (filters.department_id) {
    params.set('department_id', String(filters.department_id));
  }

  if (filters.assigned_to) {
    params.set('assigned_to', String(filters.assigned_to));
  }

  if (filters.from) {
    params.set('from', filters.from);
  }

  if (filters.to) {
    params.set('to', filters.to);
  }

  if (filters.search) {
    params.set('search', filters.search);
  }

  return params;
};

export const getTaskCatalog = async () => {
  const response = await api.get<ApiResponse<TaskCatalogHeadline[]>>(API_ENDPOINTS.tasks.catalog);
  return response.data.data;
};

/** `roles` scopes the headline to those user roles; omit or pass [] for global. */
export const createTaskHeadline = async (name: string, roles: string[] = []) => {
  const response = await api.post<ApiResponse<TaskCatalogHeadline>>(
    API_ENDPOINTS.tasks.createHeadline,
    { name, roles }
  );
  return response.data.data;
};

export const updateTaskHeadlineRoles = async (headlineId: number, roles: string[]) => {
  const response = await api.put<ApiResponse<TaskCatalogHeadline>>(
    API_ENDPOINTS.tasks.headlineRoles(headlineId),
    { roles }
  );
  return response.data.data;
};

export const createTaskSubTask = async (headlineId: number, name: string) => {
  const response = await api.post<ApiResponse<{ id: number; name: string }>>(
    API_ENDPOINTS.tasks.createSubTask(headlineId),
    { name }
  );
  return response.data.data;
};

export const deleteTaskHeadline = async (headlineId: number) => {
  await api.delete(API_ENDPOINTS.tasks.deleteHeadline(headlineId));
};

export const deleteTaskSubTask = async (headlineId: number, subtaskId: number) => {
  await api.delete(API_ENDPOINTS.tasks.deleteSubTask(headlineId, subtaskId));
};

export const createTask = async (payload: CreateTaskPayload, file?: File) => {
  const formData = new FormData();
  appendTaskPayload(formData, payload);

  if (file) {
    formData.append('attachment', file);
  }

  const response = await api.post<ApiResponse<Task>>(API_ENDPOINTS.tasks.create, formData, {
    headers: {
      'Content-Type': 'multipart/form-data'
    }
  });

  return response.data.data;
};

export const getAllTasks = async (filters?: TaskFilters) => {
  const response = await api.get<ApiResponse<Task[]>>(API_ENDPOINTS.tasks.list, {
    params: buildTaskFilters(filters)
  });

  return response.data.data;
};

export const getMyTasks = async () => {
  const response = await api.get<ApiResponse<Task[]>>(API_ENDPOINTS.tasks.myTasks);
  return response.data.data;
};

/**
 * `file` as a single File replaces the task brief attachment (unchanged behaviour); `file` as an
 * array is proof of completion (any number of files, sent as `proof_files`).
 */
export const updateTask = async (id: number, payload: UpdateTaskPayload, file?: File | File[]) => {
  const files = Array.isArray(file) ? file : file ? [file] : [];
  const hasFile = files.length > 0;

  if (hasFile) {
    const formData = new FormData();
    appendTaskPayload(formData, payload);
    if (Array.isArray(file)) files.forEach((f) => formData.append('proof_files', f));
    else formData.append('attachment', files[0]);

    const response = await api.put<ApiResponse<Task>>(API_ENDPOINTS.tasks.update(id), formData, {
      headers: {
        'Content-Type': 'multipart/form-data'
      }
    });

    return response.data.data;
  }

  const response = await api.put<ApiResponse<Task>>(API_ENDPOINTS.tasks.update(id), payload);
  return response.data.data;
};

export const getTaskById = async (id: number) => {
  const response = await api.get<ApiResponse<Task>>(API_ENDPOINTS.tasks.detail(id));
  return response.data.data;
};

export const getTasksByDept = async (deptId: number) => {
  const response = await api.get<ApiResponse<Task[]>>(API_ENDPOINTS.tasks.byDept(deptId));
  return response.data.data;
};

export const deleteTask = async (id: number): Promise<void> => {
  await api.delete(API_ENDPOINTS.tasks.detail(id));
};

export const updateTaskStatus = async (
  id: number,
  status: import('../types/task.types').TaskStatus,
  proofFiles?: File | File[],
  comment?: string
): Promise<Task> => {
  const files = Array.isArray(proofFiles) ? proofFiles : proofFiles ? [proofFiles] : [];
  // With proof: multipart PUT to /tasks/{id} (handles both status + proof files in one request)
  if (files.length > 0) {
    const formData = new FormData();
    formData.append('status', status);
    files.forEach((f) => formData.append('proof_files', f));
    if (comment) formData.append('comment', comment);
    const response = await api.put<ApiResponse<Task>>(API_ENDPOINTS.tasks.update(id), formData, {
      headers: { 'Content-Type': 'multipart/form-data' }
    });
    return response.data.data;
  }
  // Status-only: use dedicated /tasks/{id}/status endpoint
  const body: Record<string, string> = { status };
  if (comment) body.comment = comment;
  const response = await api.put<ApiResponse<Task>>(API_ENDPOINTS.tasks.status(id), body);
  return response.data.data;
};

/** Add more proof-of-completion files to an existing task. */
export const uploadTaskProof = async (id: number, files: File[]): Promise<Task> => {
  const formData = new FormData();
  files.forEach((f) => formData.append('files', f));
  const response = await api.post<ApiResponse<Task>>(`/tasks/${id}/proof`, formData, {
    headers: { 'Content-Type': 'multipart/form-data' }
  });
  return response.data.data;
};

export const deleteTaskProofFile = async (id: number, fileId: number): Promise<Task> => {
  const response = await api.delete<ApiResponse<Task>>(`/tasks/${id}/proof/${fileId}`);
  return response.data.data;
};
