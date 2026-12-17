import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...values: ClassValue[]) { return twMerge(clsx(values)); }

export const statuses = ["Pending", "Review", "Duplicate", "Approved", "Failed"] as const;
export type Status = typeof statuses[number];
export const keys = ["supplier", "invoice_number", "invoice_date", "currency", "subtotal", "tax", "total"] as const;
export type Field = typeof keys[number];
export type Values = Partial<Record<Field, string | null>>;
export type Issue = { code: string; field: Field | null };

export type Invoice = {
  id: number;
  batch_id: string;
  name: string;
  status: Status;
  stage: "queued" | "processing" | "done";
  version: number;
  method: "text" | "ocr" | null;
  layout: "en" | "ar" | null;
  fields: Values;
  errors: Issue[];
  duplicate_of: number | null;
  preview: boolean;
};

export type Detail = Invoice & {
  inputs: Values;
  original: Values;
  raw_values: Values;
  raw_text: string;
  history: { at: string; changes: { field: Field; before: string | null; after: string | null }[] }[];
};

export type BatchInfo = { id: string; name: string; demo: boolean; created_at: string; count: number };
export type Batch = Pick<BatchInfo, "id" | "name" | "demo"> & {
  counts: Record<Status, number>;
  totals: Record<"SAR" | "AED", string>;
  documents: Invoice[];
};

export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch("/api" + path, { ...init, cache: "no-store" });
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    throw new Error(typeof data.detail === "string" ? data.detail : "request_failed");
  }
  return response.json();
}

export function formattedAmount(value: string) {
  return new Intl.NumberFormat("en", { minimumFractionDigits: 2, maximumFractionDigits: 2 }).format(Number(value));
}

export function errorKey(error: unknown) {
  return error instanceof Error ? error.message : "request_failed";
}
