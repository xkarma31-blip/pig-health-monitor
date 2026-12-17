/**
 * Where the opening (welcome) screen sends a farmer next.
 *
 * Setup already done → the dashboard; otherwise → the setup wizard.
 *
 * Kept out of the screen so the rule can be tested without a renderer.
 */

export type WelcomeDestination = '/tabs' | '/setup';

export function welcomeDestination(setupDone: boolean): WelcomeDestination {
  return setupDone ? '/tabs' : '/setup';
}
