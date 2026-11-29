# AGENTS.md — PigPulse mobile app (v3)

> **Rewritten 2026-11-28.** The previous version of this file described the
> **v2 Firebase build** at `~/PigHealthMonitor/v2-firebase` — a directory that
> no longer exists. Firebase was removed from this app on 2026-09-07. If you
> are reading an older copy, discard it.
>
> Authoritative project rules live in `/home/solrahk/pig-health-monitor/CANON.md`.
> This file only covers the app.

---

## Project

| | |
|---|---|
| **What** | PigPulse — TinyML acoustic + thermal monitoring for swine respiratory distress (capstone) |
| **Path** | `pig-health-monitor/v3-mqtt-pocketbase/frontend/mobile_app/` |
| **Stack** | Expo SDK ~57, React Native 0.86.3, React 19.1, expo-router ~57, TypeScript 6 |
| **Backend** | **PocketBase** (self-hosted, `:8090`) — *not* Firebase |
| **Targets** | Native (Android/iOS) + React Native Web, one codebase |
| **Deploy** | Web → `npx vercel --prod`; device → EAS `preview` profile |

---

## Layout

```
mobile_app/
├── src/
│   ├── app/              expo-router routes (file = screen)
│   │   ├── tabs/         native tab bar: index, live, history, events,
│   │   │                 feed, roster, edge-impulse, settings
│   │   ├── web/          desktop dashboard: dashboard, analytics, metrics,
│   │   │                 nodes, pigs, events, feed, research, settings,
│   │   │                 about, edge-impulse, edge-impulse-heavy
│   │   ├── login.tsx, setup.tsx, public-demo.tsx, thermal.tsx
│   │   └── _layout.tsx   root providers (theme, auth, error boundary)
│   ├── components/
│   │   ├── primitives/   design kit — compose these, don't reinvent
│   │   └── *.tsx         feature panels (thermal, alerts, cough, …)
│   ├── theme/            theme.ts (tokens), web-theme.ts, ThemeContext
│   ├── hooks/            data hooks (telemetry, auth, breakpoint, widget)
│   ├── constants/        copy strings, thresholds
│   ├── data/             static content
│   ├── types/
│   └── utils/            PocketBase client + 44 tested modules
├── assets/               icons, splash, fonts
├── plugins/              Expo config plugins (home-screen widget, cleartext)
├── api/                  Vercel server routes — web only, not UI
└── app.json / app.config.js
```

`app.config.js` wraps `app.json` to support two web targets: the Pi portal
(`/app` baseUrl, `single` output) and EAS Hosting (`server` output).

---

## Conventions

- **Colours only from `Theme.colors`** — no hardcoded hex.
- **Spacing only from `Theme.spacing`** — no magic numbers.
- **Typography only from `Theme.typography`** — current scale is 11–27 px;
  never go below 11 px. Master has low vision: readability beats density.
- **Touch targets ≥ 44×44 px.**
- **Every interactive element gets `accessibilityLabel`** (+ hint when the
  action is not obvious).
- **Light and dark must both work**, plus the `highContrastTheme` variant.
- **Errors render inline**, not via `Alert.alert` or `window.alert`.
- **Platform code is guarded** with `Platform.OS === 'web' | 'ios' | 'android'`.
- **Relative `/api/...` URLs do not work on native** — no web origin there.
- **Platform-specific files** (`Foo.web.tsx` next to `Foo.tsx`) are resolved by
  Metro. Change both or you get a silent split.
- **PocketBase silently drops unknown fields.** New fields need a migration;
  ask before touching the schema.
- Haptics + sound on interactive elements (`playSound`, `haptic`). Audio is
  `expo-audio` on native, Web Audio on web.

---

## Commands

```bash
npm install
npm run web            # fastest UI loop (http://localhost:8081)
npm start              # native dev client
npm run test:unit      # ~20 tsx suites + node --test
npm run test:bridge    # api/ bridge test

npx tsc --noEmit       # typecheck (strict)
npx eslint src/        # lint
```

There is **no `npm run lint`** in this package — use `npx eslint src/`.

Device builds: `eas build -p android --profile preview`.
**Never** `npx expo run:android` — the local Android toolchain is broken and
EAS is the supported path.

---

## Boundaries

**Always**
- Run `npx tsc --noEmit` and `npx eslint src/` before committing.
- Keep both light and dark themes working.
- Add accessibility labels on anything tappable.

**Ask first**
- Switching branches or force-pushing.
- Deploying (Vercel or EAS).
- Adding/removing npm dependencies.
- PocketBase schema or rule changes.

**Never**
- Commit `.env` — it holds PocketBase credentials and is gitignored.
- Hardcode the legacy palette (`#05050A`, `#00D4AA`, `#3FA8B8`).
- Reintroduce Firebase. It was removed 2026-09-07; the migration is complete.
- Write to PocketBase collections from the app during testing — it pollutes the
  ML corpus.

---

## Environment

`.env` (gitignored):

```
EXPO_PUBLIC_POCKETBASE_URL=http://192.168.69.1:8090
EXPO_PUBLIC_PB_EMAIL=...
EXPO_PUBLIC_PB_PASSWORD=...
# EXPO_PUBLIC_API_URL=        # optional; cloud advisor only
```

`192.168.69.1` is the Pi's hotspot gateway — it only resolves on the PigPulse
WiFi or through the Tailscale share. See
`pig-health-monitor/v3-mqtt-pocketbase/docs/TEAMMATE_SETUP.md`.

---

## Known issues

- `textMuted` / `tabInactive` fail WCAG AA contrast in a few places.
- `ThermalLiveView.tsx` types an `HTMLCanvasElement` — web-only, needs a guard.
- Android emulator package manager is broken — test on a physical device.
- `npm run test:unit` is slow (~20 suites); it is still the gate.
