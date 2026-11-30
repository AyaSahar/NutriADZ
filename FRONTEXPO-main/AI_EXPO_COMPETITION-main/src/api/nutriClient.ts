import { getApiBaseUrl } from '../config/api';

export type WeeklyPlanResponse = {
  user_id: string;
  mobile: Record<string, unknown>;
  analyse?: Record<string, unknown>;
  programme?: Record<string, unknown>;
};

export class NutriApiError extends Error {
  status: number;
  body: string;

  constructor(message: string, status: number, body: string) {
    super(message);
    this.name = 'NutriApiError';
    this.status = status;
    this.body = body;
  }
}

export async function postPlanSemaine(profile: Record<string, unknown>): Promise<WeeklyPlanResponse> {
  const base = getApiBaseUrl();
  const res = await fetch(`${base}/plan-semaine`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
    body: JSON.stringify(profile),
  });

  const text = await res.text();
  if (!res.ok) {
    throw new NutriApiError(`HTTP ${res.status}`, res.status, text);
  }

  try {
    return JSON.parse(text) as WeeklyPlanResponse;
  } catch {
    throw new NutriApiError('Invalid JSON from server', res.status, text);
  }
}

export async function getHealth(): Promise<{ status?: string }> {
  const base = getApiBaseUrl();
  const res = await fetch(`${base}/health`, { method: 'GET' });
  if (!res.ok) {
    return { status: 'error' };
  }
  return res.json() as Promise<{ status?: string }>;
}
