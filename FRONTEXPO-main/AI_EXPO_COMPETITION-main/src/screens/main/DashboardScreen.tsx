import React, { useMemo } from 'react';
import {
  View, Text, StyleSheet, ScrollView,
  StatusBar, SafeAreaView,
} from 'react-native';
import { useAuth } from '../../context/AuthContext';
import { getMondayFirstIndex, mealKeyLabel } from '../../utils/mealLabels';

const COLORS = {
  greenDark: '#1B4332', greenMid: '#2D6A4F', greenSoft: '#74C69D',
  greenPale: '#D8F3DC', cream: '#F8F4EF', peach: '#F4A261',
  white: '#FFFFFF', textDark: '#1B2A22', textMuted: '#6B8C7A',
  border: 'rgba(27,67,50,0.07)',
};

function MetricCard({
  title, value, sub, accentColor, progress, iconBg,
}: {
  title: string; value: string; sub: string;
  accentColor: string; progress: number; iconBg: string;
}) {
  const pct = Math.min(100, Math.max(0, progress));
  return (
    <View style={[styles.metricCard, { borderLeftColor: accentColor }]}>
      <View style={[styles.metricIconWrap, { backgroundColor: iconBg }]}>
        <View style={[styles.metricDot, { backgroundColor: accentColor }]} />
      </View>
      <Text style={styles.metricTitle}>{title}</Text>
      <Text style={styles.metricVal}>{value}</Text>
      <Text style={styles.metricSub}>{sub}</Text>
      <View style={styles.progressBar}>
        <View style={[styles.progressFill, { width: `${pct}%` as any, backgroundColor: accentColor }]} />
      </View>
    </View>
  );
}

export default function DashboardScreen() {
  const { mobileDashboard } = useAuth();

  const { summary, todayCard, dateLabel, nextMeal } = useMemo(() => {
    const mobile = mobileDashboard as Record<string, unknown> | null;
    const profileSummary = (mobile?.profile_summary ?? {}) as Record<string, unknown>;
    const dailyCards = (mobile?.daily_cards ?? []) as Array<Record<string, unknown>>;
    const idx = getMondayFirstIndex();
    const card = dailyCards[idx];
    const repasList = (card?.repas ?? []) as Array<Record<string, unknown>>;
    const next = repasList[1] ?? repasList[0];
    const mealNames = (next?.labels as string[] | undefined)?.join(', ') ?? 'Your planned meal';
    const mealKcal = next?.calories != null ? `${next.calories} kcal` : '';
    const mealDa = next?.budget_da != null ? `${next.budget_da} DA` : '';

    const d = new Date();
    const dateLabelLocal = d.toLocaleDateString(undefined, { weekday: 'long', month: 'long', day: 'numeric', year: 'numeric' });

    return {
      summary: profileSummary,
      todayCard: card,
      dateLabel: dateLabelLocal,
      nextMeal: { title: mealKeyLabel(String(next?.meal_key ?? 'dejeuner')), name: mealNames, kcal: mealKcal, da: mealDa },
    };
  }, [mobileDashboard]);

  const goalKcal = Number(summary?.calories_cible_jour ?? 2200);
  const plannedKcal = Number(todayCard?.calories ?? 0);
  const kcalProgress = goalKcal > 0 ? Math.round((plannedKcal / goalKcal) * 100) : 0;

  const budgetGoal = Number(summary?.budget_journalier_da ?? 800);
  const budgetEst = Number(todayCard?.budget_estime_da ?? 0);
  const budgetProgress = budgetGoal > 0 ? Math.round((budgetEst / budgetGoal) * 100) : 0;

  const displayName = String(summary?.nom ?? 'there');
  const initial = displayName.trim().charAt(0).toUpperCase() || '?';

  const healthMessages = (mobileDashboard as Record<string, unknown> | null)?.health_messages as string[] | undefined;
  const insight =
    healthMessages?.[0] ??
    (todayCard?.budget_ok === false
      ? 'Today is slightly over the daily budget target — see the meal plan for swaps.'
      : 'You are on track with your personalized Algerian meal plan.');

  return (
    <SafeAreaView style={styles.safe}>
      <StatusBar barStyle="light-content" backgroundColor={COLORS.greenDark} />

      <View style={styles.header}>
        <View style={styles.headerTop}>
          <View>
            <Text style={styles.greetingName}>Sbah el Khir, {displayName}!</Text>
            <Text style={styles.greetingSub}>{dateLabel}</Text>
          </View>
          <View style={styles.avatar}>
            <Text style={styles.avatarText}>{initial}</Text>
          </View>
        </View>
        <View style={styles.statsPill}>
          {[
            { val: plannedKcal ? String(plannedKcal) : '—', lbl: 'kcal planned' },
            { val: String(goalKcal), lbl: 'kcal goal' },
            { val: budgetEst ? String(budgetEst) : '—', lbl: 'DA est.' },
            { val: String(budgetGoal), lbl: 'DA budget' },
          ].map((item, i, arr) => (
            <React.Fragment key={i}>
              {i > 0 && <View style={styles.statsDivider} />}
              <View style={styles.statsItem}>
                <Text style={styles.statsVal}>{item.val}</Text>
                <Text style={styles.statsLbl}>{item.lbl}</Text>
              </View>
            </React.Fragment>
          ))}
        </View>
      </View>

      <ScrollView
        style={styles.scroll}
        contentContainerStyle={styles.scrollContent}
        showsVerticalScrollIndicator={false}
      >
        <Text style={styles.sectionLabel}>{"Today's plan"}</Text>
        <View style={styles.cardsRow}>
          <MetricCard
            title="Calories (planned)"
            value={plannedKcal ? `${plannedKcal}` : '—'}
            sub={`of ${goalKcal} kcal goal`}
            accentColor={COLORS.greenMid}
            progress={kcalProgress}
            iconBg={COLORS.greenPale}
          />
          <MetricCard
            title="Daily budget"
            value={budgetEst ? `${budgetEst} DA` : '—'}
            sub={`of ${budgetGoal} DA`}
            accentColor={COLORS.peach}
            progress={budgetProgress}
            iconBg="#FEF3E2"
          />
        </View>

        <Text style={[styles.sectionLabel, { marginTop: 20 }]}>Up next: {String(nextMeal.title || '')}</Text>
        <View style={styles.mealCard}>
          <View style={styles.mealTop}>
            <View style={styles.mealBadge}>
              <Text style={styles.mealBadgeText}>{String(nextMeal.title || '')}</Text>
            </View>
          </View>
          <Text style={styles.mealName}>{String(nextMeal.name || '')}</Text>
          <View style={styles.mealMeta}>
            {[
              nextMeal.kcal ? { label: nextMeal.kcal, dot: COLORS.greenSoft } : null,
              nextMeal.da ? { label: nextMeal.da, dot: COLORS.peach } : null,
            ]
              .filter((c): c is { label: string; dot: string } => c != null)
              .map((chip, i) => (
                <View key={i} style={styles.metaChip}>
                  <View style={[styles.metaDot, { backgroundColor: chip.dot }]} />
                  <Text style={styles.metaChipText}>{chip.label}</Text>
                </View>
              ))}
          </View>
        </View>

        <Text style={[styles.sectionLabel, { marginTop: 20 }]}>Daily insights</Text>
        <View style={styles.insightCard}>
          <View style={styles.insightIcon}>
            <View style={styles.insightStar} />
          </View>
          <Text style={styles.insightText}>{String(insight || '')}</Text>
        </View>
      </ScrollView>

    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  safe:          { flex: 1, backgroundColor: COLORS.greenDark },
  header:        { backgroundColor: COLORS.greenDark, paddingHorizontal: 24, paddingBottom: 24, borderBottomLeftRadius: 32, borderBottomRightRadius: 32 },
  headerTop:     { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'flex-start', marginBottom: 18, paddingTop: 8 },
  greetingName:  { fontFamily: 'serif', fontSize: 22, fontWeight: '600', color: COLORS.white, lineHeight: 28 },
  greetingSub:   { fontSize: 13, color: COLORS.greenSoft, marginTop: 4 },
  avatar:        { width: 44, height: 44, borderRadius: 22, backgroundColor: COLORS.greenSoft, alignItems: 'center', justifyContent: 'center', borderWidth: 2, borderColor: 'rgba(255,255,255,0.3)' },
  avatarText:    { fontSize: 16, fontWeight: '600', color: COLORS.greenDark },

  statsPill:     { flexDirection: 'row', backgroundColor: 'rgba(255,255,255,0.1)', borderRadius: 50, paddingVertical: 10, paddingHorizontal: 18, borderWidth: 1, borderColor: 'rgba(255,255,255,0.15)', alignItems: 'center', justifyContent: 'space-between' },
  statsItem:     { alignItems: 'center', flex: 1 },
  statsVal:      { fontSize: 15, fontWeight: '600', color: COLORS.white },
  statsLbl:      { fontSize: 10, color: COLORS.greenSoft, marginTop: 2 },
  statsDivider:  { width: 1, height: 30, backgroundColor: 'rgba(255,255,255,0.2)' },

  scroll:        { flex: 1, backgroundColor: COLORS.cream },
  scrollContent: { padding: 20, paddingBottom: 32 },
  sectionLabel:  { fontSize: 11, fontWeight: '600', color: COLORS.textMuted, textTransform: 'uppercase', letterSpacing: 1, marginBottom: 10 },

  cardsRow:      { flexDirection: 'row', gap: 12 },
  metricCard:    { flex: 1, backgroundColor: COLORS.white, borderRadius: 20, padding: 16, borderLeftWidth: 4, borderWidth: 1, borderColor: COLORS.border },
  metricIconWrap:{ width: 32, height: 32, borderRadius: 10, alignItems: 'center', justifyContent: 'center', marginBottom: 10 },
  metricDot:     { width: 10, height: 10, borderRadius: 5 },
  metricTitle:   { fontSize: 12, color: COLORS.textMuted, fontWeight: '500', marginBottom: 4 },
  metricVal:     { fontSize: 17, fontWeight: '700', color: COLORS.textDark },
  metricSub:     { fontSize: 11, color: COLORS.textMuted, marginTop: 2 },
  progressBar:   { height: 5, backgroundColor: COLORS.greenPale, borderRadius: 3, marginTop: 10, overflow: 'hidden' },
  progressFill:  { height: '100%', borderRadius: 3 },

  mealCard:      { backgroundColor: COLORS.white, borderRadius: 20, padding: 18, borderWidth: 1, borderColor: COLORS.border },
  mealTop:       { flexDirection: 'row', justifyContent: 'space-between', marginBottom: 10 },
  mealBadge:     { backgroundColor: COLORS.greenPale, paddingHorizontal: 12, paddingVertical: 4, borderRadius: 50 },
  mealBadgeText: { fontSize: 11, fontWeight: '600', color: COLORS.greenMid },
  mealName:      { fontSize: 16, fontWeight: '600', color: COLORS.textDark, lineHeight: 22, marginBottom: 10 },
  mealMeta:      { flexDirection: 'row', flexWrap: 'wrap', gap: 8 },
  metaChip:      { flexDirection: 'row', alignItems: 'center', gap: 5, backgroundColor: COLORS.cream, paddingHorizontal: 10, paddingVertical: 4, borderRadius: 50 },
  metaDot:       { width: 6, height: 6, borderRadius: 3 },
  metaChipText:  { fontSize: 12, color: COLORS.textMuted },

  insightCard:   { backgroundColor: COLORS.greenDark, borderRadius: 20, padding: 18, flexDirection: 'row', gap: 14, alignItems: 'flex-start' },
  insightIcon:   { width: 38, height: 38, borderRadius: 12, backgroundColor: 'rgba(255,255,255,0.15)', alignItems: 'center', justifyContent: 'center', flexShrink: 0 },
  insightStar:   { width: 14, height: 14, backgroundColor: 'rgba(255,255,255,0.85)', borderRadius: 2, transform: [{ rotate: '45deg' }] },
  insightText:   { flex: 1, fontSize: 13, color: 'rgba(255,255,255,0.85)', lineHeight: 20 },
  insightBold:   { fontWeight: '700', color: COLORS.white },
});
