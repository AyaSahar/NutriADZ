// screens/main/ProfileScreen.tsx
import React, { useState, useEffect } from 'react';
import {
  View, Text, StyleSheet, ScrollView,
  StatusBar, SafeAreaView, TouchableOpacity, Image, Alert,
  Platform, TextInput,
} from 'react-native';
import { useAuth } from '../../context/AuthContext';

const COLORS = {
  greenDark: '#1B4332', greenMid: '#2D6A4F', greenSoft: '#74C69D',
  greenPale: '#D8F3DC', cream: '#F8F4EF', peach: '#F4A261',
  peachPale: '#FEF3E2', white: '#FFFFFF', textDark: '#1B2A22',
  textMuted: '#6B8C7A', border: 'rgba(27,67,50,0.07)',
  red: '#E63946', redPale: '#FDECEA',
};

// ── Info Row (affichage statique) ─────────────────────
function InfoRow({ label, value }: { label: string; value: string }) {
  return (
    <View style={styles.infoRow}>
      <Text style={styles.infoLabel}>{label}</Text>
      <Text style={styles.infoValue}>{value}</Text>
    </View>
  );
}

// ── Editable Row (avec TextInput) ─────────────────────
function EditableInputRow({ label, value, onChange, keyboardType = 'default' }: { 
  label: string; 
  value: string; 
  onChange: (text: string) => void;
  keyboardType?: 'default' | 'numeric' | 'email-address';
}) {
  return (
    <View style={styles.infoRow}>
      <Text style={styles.infoLabel}>{label}</Text>
      <TextInput
        style={styles.editableInput}
        value={value}
        onChangeText={onChange}
        keyboardType={keyboardType}
        placeholderTextColor={COLORS.textMuted}
      />
    </View>
  );
}

// ── Section Card ───────────────────────────────────────
function SectionCard({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <View style={styles.sectionCard}>
      <Text style={styles.sectionTitle}>{title}</Text>
      <View style={styles.sectionDivider} />
      {children}
    </View>
  );
}

// ── Profile Screen ─────────────────────────────────────
export default function ProfileScreen() {
  const { signOut, mobileDashboard, userId } = useAuth();
  const [avatar, setAvatar] = useState<string | null>(null);
  const [name, setName] = useState('');
  const [age, setAge] = useState('');
  const [weight, setWeight] = useState('');
  const [height, setHeight] = useState('');
  const [editMode, setEditMode] = useState(false);

  const hasPlan = Boolean(userId && mobileDashboard);

  useEffect(() => {
    if (!mobileDashboard) {
      setName('');
      setAge('');
      setWeight('');
      setHeight('');
      return;
    }
    const mobile = mobileDashboard as Record<string, unknown>;
    const summary = mobile.profile_summary as Record<string, unknown> | undefined;
    if (!summary) {
      setName('');
      setAge('');
      setWeight('');
      setHeight('');
      return;
    }
    setName(summary.nom != null ? String(summary.nom) : '');
    setAge(summary.age != null ? String(summary.age) : '');
    setWeight('');
    setHeight('');
  }, [mobileDashboard]);

  const wn = Number(weight);
  const hn = Number(height);
  const bmi =
    weight && height && wn > 0 && hn > 0
      ? (wn / ((hn / 100) ** 2)).toFixed(1)
      : '—';

  const mobile = mobileDashboard as Record<string, unknown> | null;
  const summary = (mobile?.profile_summary ?? {}) as Record<string, unknown>;
  const rec = (mobile?.recommendations ?? {}) as { a_favoriser?: string[]; a_eviter?: string[] };
  const healthMessages = (mobile?.health_messages ?? []) as string[];

  const activityLabel = formatActivite(String(summary.activite ?? ''));
  const goalLabel = formatObjectif(String(summary.objectif ?? ''));
  const dailyKcal =
    summary.calories_cible_jour != null ? `${summary.calories_cible_jour} kcal` : '—';
  const repasJour =
    summary.repas_par_jour != null ? String(summary.repas_par_jour) : '—';
  const ville = summary.ville != null ? String(summary.ville) : '—';

  const favoriser =
    rec.a_favoriser?.filter(Boolean).join(', ') || '—';
  const eviter =
    rec.a_eviter?.filter(Boolean).join(', ') || '—';

  const budgetDaily =
    summary.budget_journalier_da != null ? `${summary.budget_journalier_da} DA` : '—';
  const budgetMonthly =
    summary.budget_mensuel_da != null ? `${summary.budget_mensuel_da} DA` : '—';

  const handlePickAvatar = () => {
    Alert.alert('Coming Soon', 'Avatar picker will be available in the next version!');
  };

  const handleLogout = () => {
    if (Platform.OS === 'web') {
      const confirmLogout = window.confirm('Are you sure you want to log out?');
      if (confirmLogout) {
        signOut();
      }
    } else {
      Alert.alert(
        'Log Out',
        'Are you sure you want to log out?',
        [
          { text: 'Cancel', style: 'cancel' },
          { text: 'Yes, Log Out', style: 'destructive', onPress: () => signOut() },
        ]
      );
    }
  };

  const handleSave = () => {
    // Ici vous pouvez sauvegarder les modifications
    console.log('Saving profile:', JSON.stringify({ name, age, weight, height }));
    setEditMode(false);
    Alert.alert('Local Changes', 'Changes are local for now. Regenerate a plan from onboarding to update the server profile.');
  };

  return (
    <SafeAreaView style={styles.safe}>
      <StatusBar barStyle="light-content" backgroundColor={COLORS.greenDark} />

      {/* Header */}
      <View style={styles.header}>
        <View style={styles.headerTop}>
          <View>
            <Text style={styles.greetingName}>My Profile</Text>
            <Text style={styles.greetingSub}>Your personal information</Text>
          </View>
          {hasPlan ? (
            <TouchableOpacity
              style={[styles.editBtn, editMode && styles.editBtnActive]}
              onPress={editMode ? handleSave : () => setEditMode(true)}
            >
              <Text style={[styles.editBtnText, editMode && styles.editBtnTextActive]}>
                {editMode ? 'Save' : 'Edit'}
              </Text>
            </TouchableOpacity>
          ) : null}
        </View>

        {/* Avatar */}
        <View style={styles.avatarSection}>
          <View style={styles.avatarWrap}>
            {avatar ? (
              <Image source={{ uri: avatar }} style={styles.avatarImg} />
            ) : (
              <View style={styles.avatarFallback}>
                <Text style={styles.avatarInitials}>
                  {name.trim()
                    ? name.split(/\s+/).map((n) => n[0]).join('').slice(0, 2).toUpperCase()
                    : '?'}
                </Text>
              </View>
            )}
            <TouchableOpacity style={styles.avatarEditBtn} onPress={handlePickAvatar}>
              <Text style={styles.avatarEditIcon}>✎</Text>
            </TouchableOpacity>
          </View>
          <Text style={styles.avatarName}>{hasPlan ? name || 'Your profile' : 'No profile yet'}</Text>
          <Text style={styles.avatarSub}>
            {userId ? `ID: ${userId}` : hasPlan ? 'NutriAlgérie' : 'Use Create account to add health & allergies'}
          </Text>
        </View>

        {/* Quick Stats */}
        <View style={styles.statsPill}>
          {[
            { val: weight ? `${weight} kg` : '—', lbl: 'Weight' },
            { val: height ? `${height} cm` : '—', lbl: 'Height' },
            { val: bmi, lbl: 'BMI' },
            { val: age ? `${age} yr` : '—', lbl: 'Age' },
          ].map((item, i) => (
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

      <ScrollView style={styles.scroll} contentContainerStyle={styles.scrollContent}
        showsVerticalScrollIndicator={false}>

        {!hasPlan && (
          <View style={styles.setupBanner}>
            <Text style={styles.setupBannerTitle}>You have not completed setup</Text>
            <Text style={styles.setupBannerText}>
              Log in with the green button was only a demo before — it did not save your health, allergies, or budget.
              Log out below, then tap Create account on the welcome screen and go through Health and Budget so your real
              data appears here.
            </Text>
            <TouchableOpacity style={styles.setupBannerBtn} onPress={handleLogout} activeOpacity={0.8}>
              <Text style={styles.setupBannerBtnText}>Log out and create my profile</Text>
            </TouchableOpacity>
          </View>
        )}

        {/* Personal Info */}
        <Text style={styles.sectionLabel}>Personal Information</Text>
        <SectionCard title="Basic Info">
          {editMode && hasPlan ? (
            <>
              <EditableInputRow label="Full Name" value={name} onChange={setName} />
              <EditableInputRow label="Age" value={age} onChange={setAge} keyboardType="numeric" />
              <EditableInputRow label="Weight (kg)" value={weight} onChange={setWeight} keyboardType="numeric" />
              <EditableInputRow label="Height (cm)" value={height} onChange={setHeight} keyboardType="numeric" />
            </>
          ) : (
            <>
              <InfoRow label="Full Name" value={name || '—'} />
              <InfoRow label="City" value={ville} />
              <InfoRow label="Age" value={age ? `${age} years` : '—'} />
              <InfoRow label="Weight" value={weight ? `${weight} kg` : '—'} />
              <InfoRow label="Height" value={height ? `${height} cm` : '—'} />
              <InfoRow
                label="BMI"
                value={
                  bmi === '—' ? '—' : `${bmi} — ${getBMICategory(parseFloat(bmi))}`
                }
              />
            </>
          )}
        </SectionCard>

        {/* Diet & Health */}
        <Text style={[styles.sectionLabel, { marginTop: 20 }]}>Diet & Health</Text>
        <SectionCard title="Health profile (from your plan)">
          <InfoRow label="Activity" value={hasPlan ? activityLabel : '—'} />
          <InfoRow label="Goal" value={hasPlan ? goalLabel : '—'} />
          <InfoRow label="Meals per day" value={hasPlan ? repasJour : '—'} />
          <InfoRow label="Daily calorie target" value={hasPlan ? dailyKcal : '—'} />
          <InfoRow label="Foods to favour" value={favoriser} />
          <InfoRow label="Foods to limit" value={eviter} />
        </SectionCard>

        {hasPlan && healthMessages.length > 0 ? (
          <>
            <Text style={[styles.sectionLabel, { marginTop: 20 }]}>Health notes</Text>
            <SectionCard title="From your medical profile">
              {healthMessages.map((msg, i) => (
                <Text key={i} style={styles.healthMessageLine}>
                  • {msg}
                </Text>
              ))}
            </SectionCard>
          </>
        ) : null}

        {/* Budget */}
        <Text style={[styles.sectionLabel, { marginTop: 20 }]}>Budget</Text>
        <SectionCard title="Plan budgets">
          <InfoRow label="Daily budget" value={hasPlan ? budgetDaily : '—'} />
          <InfoRow label="Monthly budget" value={hasPlan ? budgetMonthly : '—'} />
        </SectionCard>

        {/* Logout Button */}
        <TouchableOpacity 
          style={styles.logoutBtn} 
          onPress={handleLogout}
          activeOpacity={0.7}
        >
          <Text style={styles.logoutText}>Log Out</Text>
        </TouchableOpacity>

        <View style={{ height: 40 }} />
      </ScrollView>
    </SafeAreaView>
  );
}

function formatActivite(raw: string): string {
  const m: Record<string, string> = {
    sedentaire: 'Sedentary',
    leger: 'Light',
    modere: 'Moderate',
    actif: 'Active',
    tres_actif: 'Very active',
  };
  const k = raw.toLowerCase().replace('é', 'e');
  return m[k] ?? (raw ? raw : '—');
}

function formatObjectif(raw: string): string {
  const n = raw.toLowerCase().replace(/\s+/g, '_');
  if (n.includes('perte') || n.includes('maigrir')) return 'Weight loss';
  if (n.includes('prise') || n.includes('masse')) return 'Muscle / weight gain';
  if (n.includes('maintien')) return 'Maintenance';
  return raw ? raw : '—';
}

function getBMICategory(bmi: number): string {
  if (Number.isNaN(bmi)) return '—';
  if (bmi < 18.5) return 'Underweight';
  if (bmi < 25) return 'Normal';
  if (bmi < 30) return 'Overweight';
  return 'Obese';
}

// ── Styles ─────────────────────────────────────────────
const styles = StyleSheet.create({
  setupBanner: {
    backgroundColor: COLORS.peachPale,
    borderRadius: 16,
    padding: 16,
    marginBottom: 20,
    borderWidth: 1,
    borderColor: COLORS.peach,
  },
  setupBannerTitle: {
    fontSize: 16,
    fontWeight: '700',
    color: COLORS.textDark,
    marginBottom: 8,
  },
  setupBannerText: {
    fontSize: 13,
    color: COLORS.textDark,
    lineHeight: 19,
    marginBottom: 14,
  },
  setupBannerBtn: {
    backgroundColor: COLORS.greenMid,
    paddingVertical: 12,
    borderRadius: 12,
    alignItems: 'center',
  },
  setupBannerBtnText: {
    color: COLORS.white,
    fontSize: 14,
    fontWeight: '700',
  },
  healthMessageLine: {
    fontSize: 14,
    color: COLORS.textDark,
    lineHeight: 20,
    marginBottom: 8,
  },
  safe: { flex: 1, backgroundColor: COLORS.greenDark },
  
  header: { 
    backgroundColor: COLORS.greenDark, 
    paddingHorizontal: 24, 
    paddingBottom: 28, 
    borderBottomLeftRadius: 32, 
    borderBottomRightRadius: 32 
  },
  
  headerTop: { 
    flexDirection: 'row', 
    justifyContent: 'space-between', 
    alignItems: 'flex-start', 
    paddingTop: 8, 
    marginBottom: 20 
  },
  
  greetingName: { 
    fontFamily: 'serif', 
    fontSize: 22, 
    fontWeight: '600', 
    color: COLORS.white, 
    lineHeight: 28 
  },
  
  greetingSub: { 
    fontSize: 13, 
    color: COLORS.greenSoft, 
    marginTop: 4 
  },
  
  editBtn: { 
    backgroundColor: 'rgba(255,255,255,0.15)', 
    paddingHorizontal: 18, 
    paddingVertical: 7, 
    borderRadius: 50, 
    borderWidth: 1, 
    borderColor: 'rgba(255,255,255,0.2)' 
  },
  
  editBtnActive: { 
    backgroundColor: COLORS.greenSoft, 
    borderColor: COLORS.greenSoft 
  },
  
  editBtnText: { 
    fontSize: 13, 
    fontWeight: '600', 
    color: COLORS.white 
  },
  
  editBtnTextActive: { 
    color: COLORS.greenDark 
  },

  avatarSection: { 
    alignItems: 'center', 
    marginBottom: 20 
  },
  
  avatarWrap: { 
    position: 'relative', 
    marginBottom: 10 
  },
  
  avatarImg: { 
    width: 80, 
    height: 80, 
    borderRadius: 40, 
    borderWidth: 3, 
    borderColor: 'rgba(255,255,255,0.3)' 
  },
  
  avatarFallback: { 
    width: 80, 
    height: 80, 
    borderRadius: 40, 
    backgroundColor: COLORS.greenSoft, 
    alignItems: 'center', 
    justifyContent: 'center', 
    borderWidth: 3, 
    borderColor: 'rgba(255,255,255,0.25)' 
  },
  
  avatarInitials: { 
    fontSize: 26, 
    fontWeight: '700', 
    color: COLORS.greenDark 
  },
  
  avatarEditBtn: { 
    position: 'absolute', 
    bottom: 0, 
    right: 0, 
    width: 26, 
    height: 26, 
    borderRadius: 13, 
    backgroundColor: COLORS.white, 
    alignItems: 'center', 
    justifyContent: 'center', 
    borderWidth: 2, 
    borderColor: COLORS.greenDark 
  },
  
  avatarEditIcon: { 
    fontSize: 12, 
    color: COLORS.greenDark 
  },
  
  avatarName: { 
    fontSize: 18, 
    fontWeight: '700', 
    color: COLORS.white 
  },
  
  avatarSub: { 
    fontSize: 13, 
    color: COLORS.greenSoft, 
    marginTop: 2 
  },

  statsPill: { 
    flexDirection: 'row', 
    backgroundColor: 'rgba(255,255,255,0.1)', 
    borderRadius: 50, 
    paddingVertical: 10, 
    paddingHorizontal: 18, 
    borderWidth: 1, 
    borderColor: 'rgba(255,255,255,0.15)', 
    alignItems: 'center', 
    justifyContent: 'space-between' 
  },
  
  statsItem: { 
    alignItems: 'center', 
    flex: 1 
  },
  
  statsVal: { 
    fontSize: 14, 
    fontWeight: '600', 
    color: COLORS.white 
  },
  
  statsLbl: { 
    fontSize: 10, 
    color: COLORS.greenSoft, 
    marginTop: 2 
  },
  
  statsDivider: { 
    width: 1, 
    height: 30, 
    backgroundColor: 'rgba(255,255,255,0.2)' 
  },

  scroll: { 
    flex: 1, 
    backgroundColor: COLORS.cream 
  },
  
  scrollContent: { 
    padding: 20, 
    paddingBottom: 32 
  },
  
  sectionLabel: { 
    fontSize: 11, 
    fontWeight: '600', 
    color: COLORS.textMuted, 
    textTransform: 'uppercase', 
    letterSpacing: 1, 
    marginBottom: 10 
  },

  sectionCard: { 
    backgroundColor: COLORS.white, 
    borderRadius: 20, 
    padding: 18, 
    borderWidth: 1, 
    borderColor: COLORS.border 
  },
  
  sectionTitle: { 
    fontSize: 15, 
    fontWeight: '600', 
    color: COLORS.textDark, 
    marginBottom: 12 
  },
  
  sectionDivider: { 
    height: 1, 
    backgroundColor: COLORS.border, 
    marginBottom: 4 
  },

  infoRow: { 
    flexDirection: 'row', 
    justifyContent: 'space-between', 
    alignItems: 'center', 
    paddingVertical: 11, 
    borderBottomWidth: 1, 
    borderBottomColor: COLORS.border 
  },
  
  infoLabel: { 
    fontSize: 14, 
    color: COLORS.textMuted, 
    fontWeight: '500' 
  },
  
  infoValue: { 
    fontSize: 14, 
    fontWeight: '600', 
    color: COLORS.textDark 
  },

  editableInput: {
    fontSize: 14,
    fontWeight: '600',
    color: COLORS.greenMid,
    backgroundColor: COLORS.greenPale,
    paddingHorizontal: 10,
    paddingVertical: 6,
    borderRadius: 8,
    minWidth: 100,
    textAlign: 'right',
  },
  
  editableValue: { 
    color: COLORS.greenMid 
  },

  logoutBtn: { 
    marginTop: 24, 
    alignItems: 'center', 
    paddingVertical: 14, 
    borderRadius: 20, 
    borderWidth: 1, 
    borderColor: 'rgba(230,57,70,0.2)', 
    backgroundColor: COLORS.redPale 
  },
  
  logoutText: { 
    fontSize: 15, 
    fontWeight: '600', 
    color: COLORS.red 
  },
});