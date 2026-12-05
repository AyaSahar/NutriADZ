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

async function postJson<T>(path: string, body: Record<string, unknown>): Promise<T> {
  const base = getApiBaseUrl();
  const res = await fetch(`${base}${path}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', Accept: 'application/json' },
    body: JSON.stringify(body),
  });
  const text = await res.text();
  if (!res.ok) {
    throw new NutriApiError(`HTTP ${res.status}`, res.status, text);
  }
  return JSON.parse(text) as T;
}

export type FeedbackSignal = 'like' | 'dislike' | 'eaten' | 'swapped_out';

/** Teaches the planner what the user likes; used for the next weekly plans. */
export function postFeedback(userId: string, optionId: string, signal: FeedbackSignal, jour?: number, repas?: string) {
  return postJson<Record<string, unknown>>('/feedback', { user_id: userId, option_id: optionId, signal, jour, repas });
}

export type SwapResponse = {
  user_id: string;
  avant: string[];
  apres: string[];
  mobile: Record<string, unknown>;
};

/** Re-optimises one meal of the latest plan; the rest of the week is unchanged. */
export function postSwapMeal(userId: string, jour: number, repas: string) {
  return postJson<SwapResponse>(`/plans/${encodeURIComponent(userId)}/swap`, { jour, repas });
}
