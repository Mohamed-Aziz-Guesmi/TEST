import type { AppStatePayload, RawData, ValidationErrorItem } from "./types";

export class ApiValidationError extends Error {
  errors: ValidationErrorItem[];

  constructor(message: string, errors: ValidationErrorItem[] = []) {
    super(message);
    this.name = "ApiValidationError";
    this.errors = errors;
  }
}

async function parseJson<T>(res: Response): Promise<T> {
  const text = await res.text();
  if (!res.ok) {
    let parsed: { error?: string; errors?: ValidationErrorItem[] } | null = null;
    try {
      parsed = JSON.parse(text) as { error?: string; errors?: ValidationErrorItem[] };
    } catch {
      parsed = null;
    }
    if (parsed) {
      throw new ApiValidationError(
        parsed.error || `Erreur HTTP ${res.status}`,
        Array.isArray(parsed.errors) ? parsed.errors : []
      );
    }
    throw new ApiValidationError(text || `Erreur HTTP ${res.status}`);
  }
  return JSON.parse(text) as T;
}

export async function fetchState(): Promise<AppStatePayload> {
  const res = await fetch("/api/state", { cache: "no-store" });
  return parseJson<AppStatePayload>(res);
}

export async function postCreateBlank(): Promise<AppStatePayload> {
  const res = await fetch("/api/scenario/blank", { method: "POST" });
  return parseJson<AppStatePayload>(res);
}

export async function postMarkDirty(): Promise<AppStatePayload> {
  const res = await fetch("/api/data/mark-dirty", { method: "POST" });
  return parseJson<AppStatePayload>(res);
}

export async function postCalculate(): Promise<AppStatePayload> {
  const res = await fetch("/api/calculate", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
  });
  return parseJson<AppStatePayload>(res);
}

export async function postLoadExample(
  filename = "exemple_commun.json"
): Promise<AppStatePayload> {
  const res = await fetch("/api/import/example", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ filename }),
  });
  return parseJson<AppStatePayload>(res);
}

export async function postImportJson(
  content: string,
  filename = "import.json"
): Promise<AppStatePayload> {
  const res = await fetch("/api/import/json", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ content, filename }),
  });
  return parseJson<AppStatePayload>(res);
}

export async function postImportCsv(
  files: Record<string, string>,
  periodDurationHours: number
): Promise<AppStatePayload> {
  const res = await fetch("/api/import/csv", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ files, period_duration_hours: periodDurationHours }),
  });
  return parseJson<AppStatePayload>(res);
}

export async function postImportManual(
  data: RawData,
  name = ""
): Promise<AppStatePayload> {
  const res = await fetch("/api/import/manual", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ data, name }),
  });
  return parseJson<AppStatePayload>(res);
}

export async function postValidateVariant(
  variantData: RawData
): Promise<{ valid: boolean; errors: ValidationErrorItem[] }> {
  const res = await fetch("/api/variant/validate", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ variant_data: variantData }),
  });
  return parseJson<{ valid: boolean; errors: ValidationErrorItem[] }>(res);
}

export async function postCalculateVariant(
  variantData: RawData
): Promise<AppStatePayload> {
  const res = await fetch("/api/variant/calculate", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ variant_data: variantData }),
  });
  return parseJson<AppStatePayload>(res);
}

export async function postResetVariant(): Promise<AppStatePayload> {
  const res = await fetch("/api/variant/reset", { method: "POST" });
  return parseJson<AppStatePayload>(res);
}

export function triggerZipExport(kind: "reference" | "variante"): void {
  const link = document.createElement("a");
  link.href = `/api/export/${kind}`;
  link.download = `resultats_${kind}.zip`;
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
}
