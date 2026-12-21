import { Redirect } from 'expo-router';
import { LEGACY_LIVE_REDIRECT_HREF } from '../../utils/history-navigation';

/**
 * Retired legacy Edge Impulse mock screen. The real cough-classifier status is
 * shown in the live thermal panel, so old links forward there.
 */
export default function LegacyEdgeImpulseRedirect() {
  return <Redirect href={LEGACY_LIVE_REDIRECT_HREF} />;
}
