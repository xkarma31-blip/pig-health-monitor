/**
 * Expo Router server route: /api/chat
 *
 * Parity port of api/chat.js (Vercel). Advisor proxy with the same provider
 * priority (Groq → Gemini → SiliconFlow → OpenRouter) and offline fallback.
 */
// CORS is a browser capability advertisement, not access control: the route is
// reachable directly regardless. No cookies/credentials are used, so the
// invalid `Allow-Credentials: true` + wildcard combination is gone, and only
// the method this route actually implements is advertised.
const CORS = {
  'Access-Control-Allow-Origin': '*',
  'Access-Control-Allow-Methods': 'POST, OPTIONS',
  'Access-Control-Allow-Headers': 'Content-Type, Accept, X-Requested-With',
};

/** Bounded chat history: strip client-supplied system/tool roles and cap size. */
function safeMessages(raw: unknown): { role: 'user' | 'assistant'; content: string }[] {
  if (!Array.isArray(raw)) return [];
  const out: { role: 'user' | 'assistant'; content: string }[] = [];
  for (const entry of raw.slice(-20)) {
    if (!entry || typeof entry !== 'object') continue;
    const rec = entry as Record<string, unknown>;
    const role = rec.role;
    const content = rec.content;
    if ((role !== 'user' && role !== 'assistant') || typeof content !== 'string') continue;
    out.push({ role, content: content.slice(0, 4000) });
  }
  return out;
}

function env(name: string): string {
  const v = process.env[name];
  return typeof v === 'string' ? v.trim() : '';
}

function json(body: unknown, status: number): Response {
  return Response.json(body, { status, headers: CORS });
}

export async function OPTIONS() {
  return new Response(null, { status: 200, headers: CORS });
}

export async function POST(request: Request): Promise<Response> {
  try {
    const rawBody = await request.text();
    // The advisor only needs a short conversation + farm context snapshot.
    if (rawBody.length > 64_000) return json({ error: 'payload too large' }, 413);
    let parsed: Record<string, unknown>;
    try {
      parsed = JSON.parse(rawBody) as Record<string, unknown>;
    } catch {
      return json({ error: 'invalid JSON body' }, 400);
    }
    const messages = safeMessages(parsed.messages);
    const context = (parsed.context && typeof parsed.context === 'object'
      ? parsed.context
      : {}) as Record<string, unknown>;

    const GROQ_API_KEY = env('GROQ_API_KEY_PIGPULSE') || env('GROQ_API_KEY');
    const OPENROUTER_API_KEY = env('OPENROUTER_API_KEY');
    const GEMINI_API_KEY = env('GEMINI_API_KEY') || env('GEMINI_API_KEY_1');
    const SILICONFLOW_API_KEY = env('SILICONFLOW_API_KEY');

    if (!GROQ_API_KEY && !OPENROUTER_API_KEY && !GEMINI_API_KEY && !SILICONFLOW_API_KEY) {
      return json({
        reply: '⚠️ System Notice: I am operating in offline mode because no AI API key (GROQ_API_KEY, GEMINI_API_KEY, OPENROUTER_API_KEY) has been configured in the server environment yet. I can still answer questions using my built-in veterinary knowledge base.',
      }, 200);
    }

    const sensors = Array.isArray(context.sensors) ? context.sensors : [];
    const recentAlerts = Array.isArray(context.recentAlerts) ? context.recentAlerts : [];
    const roster = Array.isArray(context.roster) ? context.roster : [];
    const hasLiveData = sensors.length > 0 || recentAlerts.length > 0 || roster.length > 0;
    let dataSection = '';
    if (hasLiveData) {
      dataSection += '\n\n=== LIVE FARM DATA ===';
      if (sensors.length) {
        dataSection += '\n\nSENSOR READINGS:';
        for (const raw of sensors) {
          const s = (raw ?? {}) as Record<string, unknown>;
          dataSection += `\n- ${String(s.label ?? 'sensor')}: ${String(s.value ?? '?')}${String(s.unit ?? '')} [Status: ${String(s.status ?? 'unknown')}] (last updated: ${String(s.lastUpdated ?? 'unknown')})`;
        }
      }
      if (recentAlerts.length) {
        dataSection += '\n\nACTIVE ALERTS:';
        for (const raw of recentAlerts) {
          const a = (raw ?? {}) as Record<string, unknown>;
          dataSection += `\n- [${String(a.severity ?? '?')}] ${String(a.type ?? '?')}: ${String(a.message ?? '')} (device: ${String(a.deviceId ?? '?')})`;
        }
      }
      if (roster.length) {
        dataSection += '\n\nPIG ROSTER:';
        for (const raw of roster) {
          const p = (raw ?? {}) as Record<string, unknown>;
          // tags is a JSON object in the live collection ({ breed, age }).
          const tagText =
            p.tags && typeof p.tags === 'object'
              ? Object.entries(p.tags as Record<string, unknown>)
                  .map(([k, v]) => `${k}=${String(v)}`)
                  .join(', ')
              : '';
          const tags = tagText ? ` [Tags: ${tagText}]` : '';
          dataSection += `\n- ${String(p.name ?? 'pig')}: ${String(p.healthStatus ?? 'unknown')}${tags} (last seen: ${String(p.lastSeen ?? 'unknown')})`;
        }
      }
      dataSection += '\n\n=== END LIVE DATA ===';
    }

    const systemPrompt = {
      role: 'system',
      content: `You are the PigPulse Advisor, an expert AI veterinary assistant integrated into the PigPulse IoT swine health monitoring system. Your expertise covers:

 1. SWINE VETERINARY MEDICINE: Respiratory diseases (PRRS, swine influenza, mycoplasma), febrile states, biosecurity protocols, isolation procedures.
 2. THERMAL TELEMETRY: MLX90640 thermal array interpretation. Normal pig body temp: 38.3-39.4°C. Fever threshold: ≥39.8°C.
 3. ACOUSTIC DIAGNOSTICS: on-device cough classification (PANNs Cnn14_16k + logistic head). Cough rate >10/hour = clinical concern.
 4. IOT HARDWARE: ESP32-S3 nodes, WiFi connectivity, battery management.

RESPONSE RULES:
- Be concise but thorough. Use bullet points for clarity.
- When the user asks about their specific farm data, reference the LIVE DATA below.
- If data shows anomalies (high temps, frequent coughs, danger status), proactively flag them.
- Always recommend professional veterinary consultation for serious health concerns.
- Do NOT use markdown headers (##). Use emoji + bold text instead.
- Keep responses under 200 words unless the user asks for detail.${dataSection}`,
    };

    let apiUrl = '';
    let apiKey = '';
    let model = '';
    if (GROQ_API_KEY) {
      apiUrl = 'https://api.groq.com/openai/v1/chat/completions';
      apiKey = GROQ_API_KEY;
      model = 'llama-3.3-70b-versatile';
    } else if (GEMINI_API_KEY) {
      apiUrl = 'https://generativelanguage.googleapis.com/v1beta/openai/chat/completions';
      apiKey = GEMINI_API_KEY;
      model = 'gemini-2.5-flash';
    } else if (SILICONFLOW_API_KEY) {
      apiUrl = 'https://api.siliconflow.com/v1/chat/completions';
      apiKey = SILICONFLOW_API_KEY;
      model = 'deepseek-ai/DeepSeek-V4-Flash';
    } else {
      apiUrl = 'https://openrouter.ai/api/v1/chat/completions';
      apiKey = OPENROUTER_API_KEY;
      model = 'meta-llama/llama-3.3-70b-instruct:free';
    }

    const response = await fetch(apiUrl, {
      method: 'POST',
      headers: { Authorization: `Bearer ${apiKey}`, 'Content-Type': 'application/json' },
      body: JSON.stringify({
        model,
        messages: [systemPrompt, ...messages],
        max_tokens: 600,
        temperature: 0.3,
      }),
      // A hung provider must not hold the request open forever.
      signal: AbortSignal.timeout ? AbortSignal.timeout(20000) : undefined,
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.error?.message || 'Failed to fetch from AI Provider');
    return json({ reply: data.choices[0].message.content }, 200);
  } catch (error) {
    return json({ error: 'Internal server error', details: error instanceof Error ? error.message : String(error) }, 500);
  }
}
