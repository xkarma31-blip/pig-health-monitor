import { Redirect } from 'expo-router';
import { LEGACY_LIVE_REDIRECT_HREF } from '../utils/history-navigation';

/**
 * Retired legacy thermal feed. Deep links now land on the live section of the
 * History tab, which hosts the real Pi-backed LiveThermalPanel.
 */
export default function LegacyFeedRedirect() {
  return <Redirect href={LEGACY_LIVE_REDIRECT_HREF} />;
}
