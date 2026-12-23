// Owner: Ahnaf Zakaria
export type Subject = { id: string; label: string };
export type RecordItem = {
  id: string; subject_id: string; label: string; version: number; field_count: number; field_names: string[];
  status: "pending" | "failed" | "synced" | "superseded"; attempts: number; synced_at: string | null;
};
export type Receipt = {
  sequence: number; subject_hint: string; purpose: string; granted: boolean;
  notice_version: string; occurred_at: string;
};
export type ChainCheck = { anchored_through?: number; valid: boolean; checked: number; broken_at: number | null };
export type Notice = { name: string; demo: boolean; acknowledged: boolean };
export type Erasure = {
  account_reference?: string | null;
  id: string; subject_hint: string; status: string; requested_at: string; approved_at: string | null;
  completed_at: string | null; hold_reference?: string | null; hold_review_on?: string | null; source_pending?: boolean; failure: string | null; notices: Notice[];
};
export type Archived = {
  id: string; invoice_ref: string; legal_basis: string; expires_on: string;
  hold_reference: string | null; hold_review_on: string | null;
};
