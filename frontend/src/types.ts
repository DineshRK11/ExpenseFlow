export type Role = 'EMPLOYEE' | 'MANAGER' | 'SENIOR_MANAGER' | 'FINANCE';

export type ClaimStatus =
  | 'DRAFT'
  | 'PENDING_MANAGER'
  | 'PENDING_FINANCE'
  | 'APPROVED'
  | 'REJECTED';

export interface User {
  id: number;
  company_id: number;
  company_name: string;
  email: string;
  full_name: string;
  role: Role;
}

export interface AuditLog {
  id: number;
  actor_id: number;
  actor_name: string;
  actor_role: string;
  action: string;
  from_status: string | null;
  to_status: string | null;
  details: string | null;
  created_at: string;
}

export interface ExpenseClaim {
  id: number;
  company_id: number;
  submitter_id: number;
  submitter_name: string;
  amount: string | null;
  expense_date: string | null;
  vendor: string | null;
  category: string | null;
  notes: string | null;
  receipt_filename: string;
  ai_status: 'SUCCESS' | 'PARTIAL' | 'FAILED';
  ai_low_confidence_fields: string[];
  status: ClaimStatus;
  rejection_reason: string | null;
  created_at: string;
  updated_at: string;
  audit_logs: AuditLog[];
}

export interface LoginResponse {
  access_token: string;
  token_type: string;
  user: User;
}

export interface ClaimSubmitPayload {
  amount: number;
  expense_date: string;
  vendor: string;
  category: string;
  notes?: string;
}

export type ApprovalAction = 'APPROVE' | 'REJECT';

export interface ApprovalDecisionPayload {
  action: ApprovalAction;
  reason?: string;
}
