export const FRENCH_DAYS = ['Lundi', 'Mardi', 'Mercredi', 'Jeudi', 'Vendredi', 'Samedi', 'Dimanche'] as const;

export const SHORT_DAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'] as const;

/** Monday = 0 … Sunday = 6 (ISO-style) */
export function getMondayFirstIndex(): number {
  const d = new Date().getDay();
  return d === 0 ? 6 : d - 1;
}

export const MEAL_KEY_LABELS: Record<string, string> = {
  petit_dejeuner: 'Breakfast',
  collation_matin: 'Morning snack',
  dejeuner: 'Lunch',
  collation_apres_midi: 'Afternoon snack',
  diner: 'Dinner',
  collation_soir: 'Evening snack',
};

export function mealKeyLabel(key: string): string {
  return MEAL_KEY_LABELS[key] ?? key.replace(/_/g, ' ');
}
