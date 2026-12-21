import { Redirect } from 'expo-router';

/**
 * Legacy admin events page (local-only acknowledge, no error state). The
 * polished Alerts screen persists resolution to PocketBase and supports
 * filters, search, export, and detail views.
 */
export default function WebEventsRedirect() {
  return <Redirect href="/tabs/events" />;
}
