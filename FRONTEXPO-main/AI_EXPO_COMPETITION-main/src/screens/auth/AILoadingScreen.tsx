// screens/auth/AILoadingScreen.tsx
import React, { useEffect, useRef, useState } from 'react';
import {
  View,
  Text,
  StyleSheet,
  Animated,
  Easing,
  Dimensions,
  SafeAreaView,
  StatusBar,
  Alert,
} from 'react-native';
import { NativeStackNavigationProp } from '@react-navigation/native-stack';
import { AuthStackParamList } from '../../navigation/AuthNavigator';
import { Ionicons } from '@expo/vector-icons';
import { useAuth } from '../../context/AuthContext';
import { LinearGradient } from 'expo-linear-gradient';
import { colors, spacing } from '../../theme/theme';
import { postPlanSemaine, NutriApiError } from '../../api/nutriClient';
import { getApiBaseUrl } from '../../config/api';

const { width } = Dimensions.get('window');

type Props = {
  navigation: NativeStackNavigationProp<AuthStackParamList, 'AILoading'>;
};

export default function AILoadingScreen({ navigation }: Props) {
  const { planRequestBody, signInFromPlan } = useAuth();
  const spinValue = useRef(new Animated.Value(0)).current;
  const pulseValue = useRef(new Animated.Value(1)).current;
  const progressValue = useRef(new Animated.Value(0)).current;
  const fadeValue = useRef(new Animated.Value(0)).current;
  const [currentMessageIndex, setCurrentMessageIndex] = useState(0);
  const ranRef = useRef(false);

  const messages = [
    'Analyzing your profile...',
    'Calculating nutritional needs...',
    'Considering Algerian cuisine...',
    'Optimizing for your budget...',
    'Creating personalized meal plan...',
  ];

  useEffect(() => {
    Animated.loop(
      Animated.timing(spinValue, { toValue: 1, duration: 2000, easing: Easing.linear, useNativeDriver: true })
    ).start();

    Animated.loop(
      Animated.sequence([
        Animated.timing(pulseValue, { toValue: 1.2, duration: 1000, useNativeDriver: true }),
        Animated.timing(pulseValue, { toValue: 1, duration: 1000, useNativeDriver: true }),
      ])
    ).start();

    Animated.timing(fadeValue, { toValue: 1, duration: 800, useNativeDriver: true }).start();

    const totalDuration = messages.length * 2000;
    Animated.timing(progressValue, { toValue: 1, duration: totalDuration, useNativeDriver: false }).start();

    const messageInterval = setInterval(() => {
      fadeValue.setValue(0);
      setCurrentMessageIndex((prev) => (prev + 1) % messages.length);
      Animated.timing(fadeValue, { toValue: 1, duration: 800, useNativeDriver: true }).start();
    }, 2000);

    return () => {
      clearInterval(messageInterval);
    };
  }, []);

  useEffect(() => {
    if (ranRef.current) return;
    ranRef.current = true;

    const run = async () => {
      if (!planRequestBody) {
        Alert.alert(
          'No profile data',
          'Start from Create Account and complete health & budget steps, or check that you did not skip the flow.',
          [{ text: 'OK', onPress: () => navigation.replace('Signup') }]
        );
        return;
      }

      try {
        const result = await postPlanSemaine(planRequestBody);
        if (!result.user_id || !result.mobile) {
          throw new Error('Unexpected response from server');
        }
        signInFromPlan(result.user_id, result.mobile as Record<string, unknown>);
      } catch (e) {
        const base = getApiBaseUrl();
        let detail = e instanceof Error ? e.message : String(e);
        if (e instanceof NutriApiError && e.body.length < 400) {
          try {
            const j = JSON.parse(e.body) as { detail?: unknown };
            if (j.detail) {
              detail = typeof j.detail === 'string' ? j.detail : JSON.stringify(j.detail);
            }
          } catch {
            detail = e.body || detail;
          }
        }
        Alert.alert(
          'Could not reach the server',
          `Check that the backend is running (e.g. uvicorn on port 8000) and that EXPO_PUBLIC_API_BASE_URL matches your setup.\n\nAPI: ${base}\n\n${detail}`,
          [{ text: 'Start over', onPress: () => navigation.replace('Signup') }]
        );
      }
    };

    run();
  }, [navigation, planRequestBody, signInFromPlan]);

  const spin = spinValue.interpolate({ inputRange: [0, 1], outputRange: ['0deg', '360deg'] });
  const progressWidth = progressValue.interpolate({ inputRange: [0, 1], outputRange: ['0%', '100%'] });

  return (
    <SafeAreaView style={styles.container}>
      <StatusBar barStyle="light-content" backgroundColor="#2D4A3E" />

      <LinearGradient colors={['#2D4A3E', '#3D6354']} style={StyleSheet.absoluteFill} />

      <View style={styles.content}>
        <Animated.View style={[styles.iconContainer, { transform: [{ scale: pulseValue }] }]}>
          <LinearGradient colors={['#E07A4D', '#F5C490']} style={styles.iconGradient}>
            <Animated.View style={{ transform: [{ rotate: spin }] }}>
              <Ionicons name="nutrition-outline" size={80} color="#fff" />
            </Animated.View>
          </LinearGradient>
        </Animated.View>

        <Text style={styles.title}>Creating Your Personalized Plan</Text>

        <View style={styles.progressContainer}>
          <LinearGradient
            colors={['#E07A4D', '#F5C490']}
            start={{ x: 0, y: 0 }}
            end={{ x: 1, y: 0 }}
            style={[styles.progressBar, { width: progressWidth }]}
          />
        </View>

        <Animated.Text style={[styles.message, { opacity: fadeValue }]}>
          {messages[currentMessageIndex]}
        </Animated.Text>

        <View style={styles.featuresContainer}>
          <View style={styles.featureItem}>
            <Ionicons name="checkmark-circle" size={20} color="#F5C490" />
            <Text style={styles.featureText}>Algerian local ingredients</Text>
          </View>
          <View style={styles.featureItem}>
            <Ionicons name="checkmark-circle" size={20} color="#F5C490" />
            <Text style={styles.featureText}>Budget-optimized meals</Text>
          </View>
          <View style={styles.featureItem}>
            <Ionicons name="checkmark-circle" size={20} color="#F5C490" />
            <Text style={styles.featureText}>Health-conscious recipes</Text>
          </View>
        </View>
      </View>
    </SafeAreaView>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1 },
  content: { flex: 1, justifyContent: 'center', alignItems: 'center', padding: spacing.xl },
  iconContainer: {
    width: 160,
    height: 160,
    borderRadius: 80,
    justifyContent: 'center',
    alignItems: 'center',
    marginBottom: spacing.xxl,
    shadowColor: '#F5C490',
    shadowOffset: { width: 0, height: 0 },
    shadowOpacity: 0.8,
    shadowRadius: 20,
    elevation: 15,
  },
  iconGradient: { flex: 1, width: '100%', height: '100%', borderRadius: 80, justifyContent: 'center', alignItems: 'center' },
  title: { fontSize: 26, fontWeight: 'bold', color: '#fff', textAlign: 'center', marginBottom: spacing.xl },
  progressContainer: { width: width - spacing.xxl * 2, height: 6, backgroundColor: 'rgba(255,255,255,0.2)', borderRadius: 3, marginBottom: spacing.xl },
  progressBar: { height: '100%', borderRadius: 3 },
  message: { fontSize: 18, color: '#F5C490', textAlign: 'center', marginBottom: spacing.xxl, fontStyle: 'italic' },
  featuresContainer: { gap: spacing.md, marginTop: spacing.xxl },
  featureItem: { flexDirection: 'row', alignItems: 'center', gap: spacing.sm },
  featureText: { fontSize: 15, color: '#fff' },
});
