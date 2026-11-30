import React, { useMemo, useState } from 'react';
import {
  View, Text, StyleSheet, ScrollView,
  StatusBar, SafeAreaView, TouchableOpacity,
} from 'react-native';
import { useAuth } from '../../context/AuthContext';
import { FRENCH_DAYS, SHORT_DAYS, mealKeyLabel, getMondayFirstIndex } from '../../utils/mealLabels';

const COLORS = {
  greenDark: '#1B4332', greenMid: '#2D6A4F', greenSoft: '#74C69D',
  greenPale: '#D8F3DC', cream: '#F8F4EF', peach: '#F4A261',
  peachPale: '#FEF3E2', white: '#FFFFFF', textDark: '#1B2A22',
  textMuted: '#6B8C7A', border: 'rgba(27,67,50,0.07)',
};

const TAG_PLANNED = { bg: COLORS.peachPale, text: '#C1550A' };

const TIME_COLORS: Record<string, string> = {
  petit_dejeuner: COLORS.peach,
  dejeuner: COLORS.greenMid,
  diner: '#5E7CE2',
  collation_matin: '#8B5CF6',
  collation_apres_midi: '#0891B2',
  collation_soir: '#DB2777',
};

type RepasRow = { meal_key: string; labels: string[]; budget_da?: number; calories?: number };

function MealCard({ meal }: { meal: RepasRow }) {
  const tag = TAG_PLANNED;
  const accent = TIME_COLORS[meal.meal_key] ?? COLORS.greenMid;
  const name = meal.labels?.join(', ') ?? 'Meal';
  const kcal = meal.calories != null ? `${meal.calories} kcal` : '';
  const cost = meal.budget_da != null ? `${meal.budget_da} DA` : '';

  return (
    <View style={[styles.mealCard, { borderLeftColor: accent }]}>
      <View style={styles.mealCardTop}>
        <View style={[styles.timeBadge, { backgroundColor: accent + '18' }]}>
          <Text style={[styles.timeBadgeText, { color: accent }]}>{mealKeyLabel(meal.meal_key)}</Text>
        </View>
        <View style={[styles.tagBadge, { backgroundColor: tag.bg }]}>
          <Text style={[styles.tagText, { color: tag.text }]}>Planned</Text>
        </View>
      </View>
      <Text style={styles.mealName}>{name}</Text>
      <View style={styles.mealFooter}>
        {kcal ? (
          <View style={styles.mealChip}>
            <View style={[styles.chipDot, { backgroundColor: COLORS.greenSoft }]} />
            <Text style={styles.chipText}>{kcal}</Text>
          </View>
        ) : null}
        {cost ? (
          <View style={styles.mealChip}>
            <View style={[styles.chipDot, { backgroundColor: COLORS.peach }]} />
            <Text style={styles.chipText}>{cost}</Text>
          </View>
        ) : null}
      </View>
    </View>
  );
}

export default function MealPlanScreen() {
  const { mobileDashboard } = useAuth();
  const [activeDay, setActiveDay] = useState(getMondayFirstIndex());

  const { dailyCards, weeklyTip } = useMemo(() => {
    const mobile = mobileDashboard as Record<string, unknown> | null;
    const cards = (mobile?.daily_cards ?? []) as Array<Record<string, unknown>>;
    const weekly = (mobile?.weekly_summary ?? {}) as Record<string, unknown>;
    const tip = typeof weekly.resume === 'string' ? weekly.resume : 'Follow your plan and adjust portions to hunger.';
    return { dailyCards: cards, weeklyTip: tip };
  }, [mobileDashboard]);

  const dayCard = dailyCards[activeDay] ?? {};
  const jour = String(dayCard.jour ?? FRENCH_DAYS[activeDay] ?? '');
  const repas = (dayCard.repas ?? []) as RepasRow[];
  const totalCost = repas.reduce((sum, m) => sum + (Number(m.budget_da) || 0), 0);
  const totalKcal = repas.reduce((sum, m) => sum + (Number(m.calories) || 0), 0);

  return (
    <SafeAreaView style={styles.safe}>
      <StatusBar barStyle="light-content" backgroundColor={COLORS.greenDark} />

      <View style={styles.header}>
        <View style={styles.headerTop}>
          <View>
            <Text style={styles.headerTitle}>Weekly Plan</Text>
            <Text style={styles.headerSub}>From your NutriAlgérie profile</Text>
          </View>
          <View style={styles.weekBadge}>
            <Text style={styles.weekBadgeText}>7 days</Text>
          </View>
        </View>

        <ScrollView
          horizontal
          showsHorizontalScrollIndicator={false}
          contentContainerStyle={styles.daysRow}
        >
          {SHORT_DAYS.map((d, i) => (
            <TouchableOpacity
              key={d}
              onPress={() => setActiveDay(i)}
              activeOpacity={0.8}
              style={[styles.dayBtn, i === activeDay && styles.dayBtnActive]}
            >
              <Text style={[styles.dayLabel, i === activeDay && styles.dayLabelActive]}>{d}</Text>
              <Text style={[styles.dayNum, i === activeDay && styles.dayNumActive]}>{i + 1}</Text>
            </TouchableOpacity>
          ))}
        </ScrollView>
      </View>

      <ScrollView
        style={styles.scroll}
        contentContainerStyle={styles.scrollContent}
        showsVerticalScrollIndicator={false}
      >
        <View style={styles.summaryRow}>
          <View style={[styles.summaryCard, { borderLeftColor: COLORS.greenMid }]}>
            <Text style={styles.summaryVal}>{totalKcal || '—'}</Text>
            <Text style={styles.summaryLbl}>Total kcal</Text>
          </View>
          <View style={[styles.summaryCard, { borderLeftColor: COLORS.peach }]}>
            <Text style={styles.summaryVal}>{totalCost ? `${totalCost} DA` : '—'}</Text>
            <Text style={styles.summaryLbl}>Est. cost</Text>
          </View>
          <View style={[styles.summaryCard, { borderLeftColor: '#5E7CE2' }]}>
            <Text style={styles.summaryVal}>{repas.length}</Text>
            <Text style={styles.summaryLbl}>Meals</Text>
          </View>
        </View>

        <Text style={styles.sectionLabel}>{`${jour} — meals`}</Text>

        {repas.length === 0 ? (
          <Text style={styles.emptyText}>No meals for this day. Complete onboarding to generate a plan.</Text>
        ) : (
          repas.map((meal, i) => <MealCard key={`${meal.meal_key}-${i}`} meal={meal} />)
        )}

        <View style={styles.tipCard}>
          <View style={styles.tipIcon}>
            <View style={styles.tipStar} />
          </View>
          <Text style={styles.tipText}>
            <Text style={styles.tipBold}>Tip: </Text>
            {weeklyTip}
          </Text>
        </View>
      </ScrollView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  safe:           { flex: 1, backgroundColor: COLORS.greenDark },

  header:         { backgroundColor: COLORS.greenDark, paddingBottom: 20, borderBottomLeftRadius: 32, borderBottomRightRadius: 32 },
  headerTop:      { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'flex-start', paddingHorizontal: 24, paddingTop: 8, marginBottom: 20 },
  headerTitle:    { fontFamily: 'serif', fontSize: 22, fontWeight: '600', color: COLORS.white, lineHeight: 28 },
  headerSub:      { fontSize: 13, color: COLORS.greenSoft, marginTop: 4 },
  weekBadge:      { backgroundColor: 'rgba(255,255,255,0.12)', paddingHorizontal: 14, paddingVertical: 6, borderRadius: 50, borderWidth: 1, borderColor: 'rgba(255,255,255,0.2)' },
  weekBadgeText:  { fontSize: 12, fontWeight: '600', color: COLORS.white },

  daysRow:        { paddingHorizontal: 18, gap: 8 },
  dayBtn:         { alignItems: 'center', paddingVertical: 8, paddingHorizontal: 12, borderRadius: 16, backgroundColor: 'rgba(255,255,255,0.08)', minWidth: 48 },
  dayBtnActive:   { backgroundColor: COLORS.greenSoft },
  dayLabel:       { fontSize: 10, fontWeight: '600', color: 'rgba(255,255,255,0.6)', textTransform: 'uppercase', letterSpacing: 0.5 },
  dayLabelActive: { color: COLORS.greenDark },
  dayNum:         { fontSize: 16, fontWeight: '700', color: COLORS.white, marginTop: 2 },
  dayNumActive:   { color: COLORS.greenDark },

  scroll:         { flex: 1, backgroundColor: COLORS.cream },
  scrollContent:  { padding: 20, paddingBottom: 32 },
  sectionLabel:   { fontSize: 11, fontWeight: '600', color: COLORS.textMuted, textTransform: 'uppercase', letterSpacing: 1, marginBottom: 12 },
  emptyText:      { fontSize: 14, color: COLORS.textMuted, marginBottom: 16 },

  summaryRow:     { flexDirection: 'row', gap: 10, marginBottom: 20 },
  summaryCard:    { flex: 1, backgroundColor: COLORS.white, borderRadius: 16, padding: 14, borderLeftWidth: 4, borderWidth: 1, borderColor: COLORS.border },
  summaryVal:     { fontSize: 15, fontWeight: '700', color: COLORS.textDark },
  summaryLbl:     { fontSize: 11, color: COLORS.textMuted, marginTop: 3 },

  mealCard:       { backgroundColor: COLORS.white, borderRadius: 20, padding: 16, borderLeftWidth: 4, borderWidth: 1, borderColor: COLORS.border, marginBottom: 12 },
  mealCardTop:    { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', marginBottom: 10 },
  timeBadge:      { paddingHorizontal: 10, paddingVertical: 4, borderRadius: 50 },
  timeBadgeText:  { fontSize: 11, fontWeight: '700' },
  tagBadge:       { paddingHorizontal: 10, paddingVertical: 4, borderRadius: 50 },
  tagText:        { fontSize: 10, fontWeight: '600' },
  mealName:       { fontSize: 16, fontWeight: '600', color: COLORS.textDark, lineHeight: 22, marginBottom: 10 },
  mealFooter:     { flexDirection: 'row', gap: 8 },
  mealChip:       { flexDirection: 'row', alignItems: 'center', gap: 5, backgroundColor: COLORS.cream, paddingHorizontal: 10, paddingVertical: 4, borderRadius: 50 },
  chipDot:        { width: 6, height: 6, borderRadius: 3 },
  chipText:       { fontSize: 12, color: COLORS.textMuted },

  tipCard:        { backgroundColor: COLORS.greenDark, borderRadius: 20, padding: 18, flexDirection: 'row', gap: 14, alignItems: 'flex-start', marginTop: 8 },
  tipIcon:        { width: 38, height: 38, borderRadius: 12, backgroundColor: 'rgba(255,255,255,0.15)', alignItems: 'center', justifyContent: 'center', flexShrink: 0 },
  tipStar:        { width: 14, height: 14, backgroundColor: 'rgba(255,255,255,0.85)', borderRadius: 2, transform: [{ rotate: '45deg' }] },
  tipText:        { flex: 1, fontSize: 13, color: 'rgba(255,255,255,0.85)', lineHeight: 20 },
  tipBold:        { fontWeight: '700', color: COLORS.white },
});
