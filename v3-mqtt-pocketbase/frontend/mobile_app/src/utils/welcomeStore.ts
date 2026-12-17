/**
 * First-launch flag for the opening (welcome) page.
 *
 * Stored with AsyncStorage like the rest of the farmer setup. A read/write
 * failure is non-fatal: worst case the welcome page shows again.
 */
import AsyncStorage from '@react-native-async-storage/async-storage';

const KEY = '@pigpulse/welcomeSeen';

export async function hasSeenWelcome(): Promise<boolean> {
  try {
    return (await AsyncStorage.getItem(KEY)) === '1';
  } catch {
    return false;
  }
}

export async function markWelcomeSeen(): Promise<void> {
  try {
    await AsyncStorage.setItem(KEY, '1');
  } catch {
    /* non-fatal */
  }
}
