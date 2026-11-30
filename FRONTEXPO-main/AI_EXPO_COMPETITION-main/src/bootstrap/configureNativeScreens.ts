import { Platform } from 'react-native';
import { enableScreens } from 'react-native-screens';

/** Call before any navigator imports. Prevents blank screens with native-stack on web. */
enableScreens(Platform.OS !== 'web');
