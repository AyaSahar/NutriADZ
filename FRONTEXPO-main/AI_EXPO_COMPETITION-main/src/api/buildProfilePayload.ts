/** Maps HealthScreen labels to backend-friendly French tokens understood by medical.py */
const CONDITION_TO_BACKEND: Record<string, string> = {
  Diabetes: 'diabète',
  Hypertension: 'hypertension',
  'High Cholesterol': 'cholestérol',
  'Celiac Disease': 'maladie coeliaque',
  'Food Allergies': 'allergies alimentaires',
  'Kidney Disease': 'insuffisance rénale',
  'Thyroid Issues': 'thyroïde',
  'IBS / Gut Issues': 'syndrome intestin irritable',
  Anemia: 'anémie',
};

const HEART_LABEL = 'Heart Disease';

export type OnboardingProfileInput = {
  nom: string;
  email?: string;
  age: number;
  poids: number;
  taille: number;
  sexe: 'homme' | 'femme';
  ville?: string;
  healthConditions: string[];
  otherConditions?: string;
  dietaryRestrictions?: string;
  foodPreferences?: string;
  monthlyBudget: number;
  familySize: number;
  additionalNotes?: string;
};

export function buildProfilePayload(input: OnboardingProfileInput): Record<string, unknown> {
  const maladies: string[] = [];
  const allergies: string[] = [];
  const antecedents: string[] = [];

  for (const label of input.healthConditions) {
    if (label === HEART_LABEL) {
      antecedents.push('cardiovasculaire');
      continue;
    }
    const mapped = CONDITION_TO_BACKEND[label] ?? label.toLowerCase();
    if (label === 'Food Allergies') {
      allergies.push(mapped);
    } else {
      maladies.push(mapped);
    }
  }

  if (input.otherConditions?.trim()) {
    maladies.push(input.otherConditions.trim());
  }

  const dietParts = (input.dietaryRestrictions ?? '')
    .split(',')
    .map((s) => s.trim())
    .filter(Boolean);

  const preferences = [
    ...(input.foodPreferences ?? '')
      .split(',')
      .map((s) => s.trim())
      .filter(Boolean),
    ...dietParts,
  ];

  const notes = input.additionalNotes?.trim();
  const travail = notes ? `${notes.slice(0, 200)}` : undefined;

  return {
    email: input.email?.trim(),
    nom: input.nom.trim() || 'Utilisateur',
    ville: input.ville?.trim() || 'Alger',
    age: input.age,
    poids: input.poids,
    taille: input.taille,
    sexe: input.sexe,
    activite: 'sedentaire',
    type_travail: 'bureau',
    travail: travail || undefined,
    maladies,
    antecedents,
    allergies,
    preferences,
    objectif: 'maintien',
    budget_mensuel: input.monthlyBudget,
    foyer_personnes: Math.min(12, Math.max(1, input.familySize)),
    temps_cuisine_minutes: 30,
    repas_par_jour: 3,
  };
}
