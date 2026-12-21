import { Redirect } from 'expo-router';

/** Legacy admin landing page; Dashboard is the real web home. */
export default function WebIndexRedirect() {
  return <Redirect href="/web/dashboard" />;
}
