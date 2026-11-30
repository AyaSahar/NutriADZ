import { Platform } from 'react-native';

/**
 * Set EXPO_PUBLIC_API_BASE_URL in a .env file (Expo loads EXPO_PUBLIC_* at build time),
 * e.g. EXPO_PUBLIC_API_BASE_URL=http://192.168.1.20:8000 for a physical device.
 */
export function getApiBaseUrl(): string {
  const fromEnv = process.env.EXPO_PUBLIC_API_BASE_URL?.replace(/\/$/, '').trim();
  if (fromEnv) {
    return fromEnv;
  }
  if (Platform.OS === 'android') {
    return 'http://10.0.2.2:8000';
  }
  return 'http://localhost:8000';
}
