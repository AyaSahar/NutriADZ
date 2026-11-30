import React, { useMemo, useState } from 'react';
import {
  View, Text, StyleSheet, ScrollView,
  StatusBar, SafeAreaView, TouchableOpacity,
} from 'react-native';
import { useAuth } from '../../context/AuthContext';

const COLORS = {
  greenDark: '#1B4332', greenMid: '#2D6A4F', greenSoft: '#74C69D',
  greenPale: '#D8F3DC', cream: '#F8F4EF', peach: '#F4A261',
  peachPale: '#FEF3E2', white: '#FFFFFF', textDark: '#1B2A22',
  textMuted: '#6B8C7A', border: 'rgba(27,67,50,0.07)',
};

type GroceryItem = { name: string; qty: string; price: number; checked: boolean };
type Category = { title: string; emoji: string; accentColor: string; items: GroceryItem[] };

const GROUP_EMOJI: Record<string, string> = {
  marche: '🥦',
  epicerie: '🛒',
  produits_laitiers: '🥛',
  boissons: '🥤',
  autres: '📦',
};

const GROUP_ACCENT: Record<string, string> = {
  marche: COLORS.greenMid,
  epicerie: COLORS.peach,
  produits_laitiers: '#5E7CE2',
  boissons: '#0891B2',
  autres: '#7C3AED',
};

function buildCategoriesFromMobile(mobile: Record<string, unknown> | null): Category[] {
  const groups = (mobile?.shopping_groups ?? []) as Array<Record<string, unknown>>;
  if (!groups.length) {
    return [];
  }
  return groups.map((g) => {
    const key = String(g.group_key ?? 'autres');
    const items = (g.items ?? []) as Array<Record<string, unknown>>;
    return {
      title: String(g.label ?? key),
      emoji: GROUP_EMOJI[key] ?? '🛒',
      accentColor: GROUP_ACCENT[key] ?? COLORS.greenMid,
      items: items.map((it) => ({
        name: String(it.nom ?? 'Item'),
        qty: it.quantite != null ? String(it.quantite) : '',
        price: Number(it.prix_total_da ?? 0) || 0,
        checked: false,
      })),
    };
  });
}

export default function GroceryListScreen() {
  const { mobileDashboard } = useAuth();

  const initialCategories = useMemo(
    () => buildCategoriesFromMobile(mobileDashboard as Record<string, unknown> | null),
    [mobileDashboard]
  );

  const [categories, setCategories] = useState<Category[]>([]);

  React.useEffect(() => {
    setCategories(initialCategories);
  }, [initialCategories]);

  const toggleItem = (catIdx: number, itemIdx: number) => {
    setCategories((prev) =>
      prev.map((cat, ci) =>
        ci !== catIdx
          ? cat
          : {
              ...cat,
              items: cat.items.map((item, ii) =>
                ii !== itemIdx ? item : { ...item, checked: !item.checked }
              ),
            }
      )
    );
  };

  const allItems = categories.flatMap((c) => c.items);
  const totalItems = allItems.length;
  const checkedItems = allItems.filter((i) => i.checked).length;
  const totalCost = allItems.reduce((s, i) => s + i.price, 0);
  const spentCost = allItems.filter((i) => i.checked).reduce((s, i) => s + i.price, 0);

  const budgetSummaries = (mobileDashboard as Record<string, unknown> | null)?.budget_summaries as
    | Record<string, unknown>
    | undefined;
  const monthly = (budgetSummaries?.monthly ?? {}) as Record<string, unknown>;
  const budget = Number(monthly.target_da ?? 5000) || 5000;

  const budgetPct = budget > 0 ? Math.min((totalCost / budget) * 100, 100) : 0;
  const budgetColor = totalCost > budget * 0.9 ? COLORS.peach : COLORS.greenSoft;

  if (categories.length === 0) {
    return (
      <SafeAreaView style={styles.safe}>
        <StatusBar barStyle="light-content" backgroundColor={COLORS.greenDark} />
        <View style={[styles.header, { paddingHorizontal: 24, paddingTop: 16 }]}>
          <Text style={styles.headerTitle}>El Marché</Text>
          <Text style={styles.headerSub}>Generate a weekly plan to see your grocery list.</Text>
        </View>
        <View style={[styles.scroll, { padding: 24 }]}>
          <Text style={styles.emptyBody}>Complete signup and wait for the plan to load.</Text>
        </View>
      </SafeAreaView>
    );
  }

  return (
    <SafeAreaView style={styles.safe}>
      <StatusBar barStyle="light-content" backgroundColor={COLORS.greenDark} />

      <View style={styles.header}>
        <View style={styles.headerTop}>
          <View>
            <Text style={styles.headerTitle}>El Marché</Text>
            <Text style={styles.headerSub}>Weekly grocery list</Text>
          </View>
          <View style={styles.progressCircle}>
            <Text style={styles.progressCircleVal}>{checkedItems}</Text>
            <Text style={styles.progressCircleSub}>/ {totalItems}</Text>
          </View>
        </View>

        <View style={styles.budgetPill}>
          <View style={styles.budgetLabels}>
            <Text style={styles.budgetLabel}>Estimated total</Text>
            <Text style={[styles.budgetAmount, { color: budgetColor }]}>
              {totalCost.toLocaleString()} DA
              <Text style={styles.budgetTotal}> / {budget.toLocaleString()} DA</Text>
            </Text>
          </View>
          <View style={styles.budgetBar}>
            <View style={[styles.budgetFill, { width: `${budgetPct}%` as any, backgroundColor: budgetColor }]} />
          </View>
        </View>
      </View>

      <ScrollView
        style={styles.scroll}
        contentContainerStyle={styles.scrollContent}
        showsVerticalScrollIndicator={false}
      >
        <View style={styles.statsRow}>
          {[
            { val: `${checkedItems}/${totalItems}`, lbl: 'Checked', color: COLORS.greenMid },
            { val: `${spentCost} DA`, lbl: 'In cart', color: COLORS.peach },
            { val: `${Math.max(0, budget - totalCost)} DA`, lbl: 'Vs monthly ref.', color: '#5E7CE2' },
          ].map((s, i) => (
            <View key={i} style={[styles.statCard, { borderLeftColor: s.color }]}>
              <Text style={[styles.statVal, { color: s.color }]}>{s.val}</Text>
              <Text style={styles.statLbl}>{s.lbl}</Text>
            </View>
          ))}
        </View>

        {categories.map((cat, ci) => {
          const catChecked = cat.items.filter((i) => i.checked).length;
          const catDone = catChecked === cat.items.length;
          return (
            <View key={ci} style={styles.categoryBlock}>
              <View style={styles.catHeader}>
                <View style={[styles.catEmojiWrap, { backgroundColor: cat.accentColor + '18' }]}>
                  <Text style={styles.catEmoji}>{cat.emoji}</Text>
                </View>
                <Text style={styles.catTitle}>{String(cat.title || '')}</Text>
                <View style={[styles.catBadge, { backgroundColor: catDone ? COLORS.greenPale : COLORS.cream }]}>
                  <Text style={[styles.catBadgeText, { color: catDone ? COLORS.greenMid : COLORS.textMuted }]}>
                    {catChecked}/{cat.items.length}
                  </Text>
                </View>
              </View>

              {cat.items.map((item, ii) => (
                <TouchableOpacity
                  key={ii}
                  activeOpacity={0.7}
                  onPress={() => toggleItem(ci, ii)}
                  style={[styles.itemRow, item.checked && styles.itemRowChecked]}
                >
                  <View
                    style={[
                      styles.checkCircle,
                      { borderColor: item.checked ? cat.accentColor : 'rgba(27,67,50,0.2)' },
                      item.checked && { backgroundColor: cat.accentColor },
                    ]}
                  >
                    {item.checked && <Text style={styles.checkMark}>✓</Text>}
                  </View>
                  <View style={styles.itemInfo}>
                    <Text style={[styles.itemName, item.checked && styles.itemNameChecked]}>{item.name}</Text>
                    <Text style={styles.itemQty}>{item.qty}</Text>
                  </View>
                  <Text style={[styles.itemPrice, item.checked && styles.itemPriceChecked]}>
                    {item.price} DA
                  </Text>
                </TouchableOpacity>
              ))}
            </View>
          );
        })}

        <View style={styles.tipCard}>
          <View style={styles.tipIcon}>
            <View style={styles.tipStar} />
          </View>
          <Text style={styles.tipText}>
            <Text style={styles.tipBold}>From your plan: </Text>
            Prices are estimates for your city; adjust quantities at the market.
          </Text>
        </View>
      </ScrollView>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  safe: { flex: 1, backgroundColor: COLORS.greenDark },

  header: { backgroundColor: COLORS.greenDark, paddingHorizontal: 24, paddingBottom: 24, borderBottomLeftRadius: 32, borderBottomRightRadius: 32 },
  headerTop: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'flex-start', paddingTop: 8, marginBottom: 18 },
  headerTitle: { fontFamily: 'serif', fontSize: 22, fontWeight: '600', color: COLORS.white, lineHeight: 28 },
  headerSub: { fontSize: 13, color: COLORS.greenSoft, marginTop: 4 },
  emptyBody: { fontSize: 15, color: COLORS.textMuted },

  progressCircle: {
    width: 52,
    height: 52,
    borderRadius: 26,
    backgroundColor: 'rgba(255,255,255,0.12)',
    borderWidth: 2,
    borderColor: COLORS.greenSoft,
    alignItems: 'center',
    justifyContent: 'center',
  },
  progressCircleVal: { fontSize: 16, fontWeight: '700', color: COLORS.white },
  progressCircleSub: { fontSize: 10, color: COLORS.greenSoft },

  budgetPill: {
    backgroundColor: 'rgba(255,255,255,0.1)',
    borderRadius: 16,
    padding: 14,
    borderWidth: 1,
    borderColor: 'rgba(255,255,255,0.15)',
  },
  budgetLabels: { flexDirection: 'row', justifyContent: 'space-between', marginBottom: 8 },
  budgetLabel: { fontSize: 12, color: COLORS.greenSoft, fontWeight: '500' },
  budgetAmount: { fontSize: 13, fontWeight: '700' },
  budgetTotal: { fontWeight: '400', color: 'rgba(255,255,255,0.5)' },
  budgetBar: { height: 6, backgroundColor: 'rgba(255,255,255,0.15)', borderRadius: 3, overflow: 'hidden' },
  budgetFill: { height: '100%', borderRadius: 3 },

  scroll: { flex: 1, backgroundColor: COLORS.cream },
  scrollContent: { padding: 20, paddingBottom: 32 },

  statsRow: { flexDirection: 'row', gap: 10, marginBottom: 20 },
  statCard: { flex: 1, backgroundColor: COLORS.white, borderRadius: 16, padding: 12, borderLeftWidth: 3, borderWidth: 1, borderColor: COLORS.border },
  statVal: { fontSize: 14, fontWeight: '700' },
  statLbl: { fontSize: 10, color: COLORS.textMuted, marginTop: 3 },

  categoryBlock: { marginBottom: 16 },
  catHeader: { flexDirection: 'row', alignItems: 'center', gap: 10, marginBottom: 10 },
  catEmojiWrap: { width: 36, height: 36, borderRadius: 10, alignItems: 'center', justifyContent: 'center' },
  catEmoji: { fontSize: 18 },
  catTitle: { flex: 1, fontSize: 14, fontWeight: '700', color: COLORS.textDark, textTransform: 'uppercase', letterSpacing: 0.5 },
  catBadge: { paddingHorizontal: 10, paddingVertical: 3, borderRadius: 50 },
  catBadgeText: { fontSize: 11, fontWeight: '600' },

  itemRow: {
    flexDirection: 'row',
    alignItems: 'center',
    backgroundColor: COLORS.white,
    padding: 14,
    borderRadius: 16,
    marginBottom: 8,
    borderWidth: 1,
    borderColor: COLORS.border,
    gap: 12,
  },
  itemRowChecked: { opacity: 0.7 },
  checkCircle: {
    width: 26,
    height: 26,
    borderRadius: 13,
    borderWidth: 2,
    alignItems: 'center',
    justifyContent: 'center',
    flexShrink: 0,
  },
  checkMark: { fontSize: 13, color: COLORS.white, fontWeight: '700' },
  itemInfo: { flex: 1 },
  itemName: { fontSize: 15, fontWeight: '500', color: COLORS.textDark },
  itemNameChecked: { textDecorationLine: 'line-through', color: COLORS.textMuted },
  itemQty: { fontSize: 12, color: COLORS.textMuted, marginTop: 2 },
  itemPrice: { fontSize: 13, fontWeight: '600', color: COLORS.textDark },
  itemPriceChecked: { color: COLORS.textMuted },

  tipCard: {
    backgroundColor: COLORS.greenDark,
    borderRadius: 20,
    padding: 18,
    flexDirection: 'row',
    gap: 14,
    alignItems: 'flex-start',
    marginTop: 4,
  },
  tipIcon: {
    width: 38,
    height: 38,
    borderRadius: 12,
    backgroundColor: 'rgba(255,255,255,0.15)',
    alignItems: 'center',
    justifyContent: 'center',
    flexShrink: 0,
  },
  tipStar: {
    width: 14,
    height: 14,
    backgroundColor: 'rgba(255,255,255,0.85)',
    borderRadius: 2,
    transform: [{ rotate: '45deg' }],
  },
  tipText: { flex: 1, fontSize: 13, color: 'rgba(255,255,255,0.85)', lineHeight: 20 },
  tipBold: { fontWeight: '700', color: COLORS.white },
});
