import { Redirect } from 'expo-router';

/** Legacy static sitemap; forward to the Dashboard. */
export default function WebSitemapRedirect() {
  return <Redirect href="/web/dashboard" />;
}
