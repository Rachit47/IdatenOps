export interface ApiErrorDetail {
  code: string;
  message: string;
  request_id: string | null;
  details: unknown;
}

export interface ApiErrorEnvelope {
  error: ApiErrorDetail;
  detail?: unknown;
}

export interface FieldValidationIssue {
  field: string;
  message: string;
}

export interface AppClientError {
  status: number;
  code: string;
  title: string;
  message: string;
  requestId: string | null;
  retryAfterSeconds: number | null;
  fieldErrors: FieldValidationIssue[];
  isNetworkError: boolean;
}

export interface PaginatedResponse<TItem> {
  items: TItem[];
  total: number;
  page: number;
  page_size: number;
}
