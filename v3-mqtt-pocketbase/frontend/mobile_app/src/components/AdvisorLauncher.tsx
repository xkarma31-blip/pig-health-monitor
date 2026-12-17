import { createContext, useContext, useEffect } from 'react';

type AdvisorLauncher = {
  /** Opens the advisor assistant. */
  open: () => void;
  /** A bar that draws its own advisor button calls this so the floating one steps aside. */
  setDocked: (docked: boolean) => void;
};

const AdvisorLauncherContext = createContext<AdvisorLauncher | null>(null);

export const AdvisorLauncherProvider = AdvisorLauncherContext.Provider;

/**
 * Use inside a navigation bar that renders its own advisor button. While the
 * bar is mounted, the root's floating button is hidden so nothing covers
 * content. Returns null outside the provider.
 */
export function useAdvisorDock(): AdvisorLauncher | null {
  const ctx = useContext(AdvisorLauncherContext);
  useEffect(() => {
    ctx?.setDocked(true);
    return () => ctx?.setDocked(false);
  }, [ctx]);
  return ctx;
}
