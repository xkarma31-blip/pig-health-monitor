// Single authoritative narration manifest for the PigPulse landing page.
// Defense edition is the safe default; full edition changes edition-specific
// copy/assets without changing architectural truth.
(function () {
  "use strict";

  const routeOrder = [
    "tour_esp32",
    "tour_mlx",
    "tour_mic",
    "tour_tinyml",
    "tour_usb",
    "sim_thermal",
    "sim_acoustic",
    "sim_complete"
  ];

  const manifest = {
    tour_esp32: {
      match_predicates: [
        /esp32\s*-?\s*s3/i,
        /brain|meet/i
      ],
      mp3_filename: {
        defense: "tour_esp32-defense-20261219-v1.mp3",
        full: "tour_esp32-full-20261219-v1.mp3"
      },
      fallback: {
        defense: "Defense edition. The ESP32-S3 captures one INMP441 left channel at 48 kHz and publishes MQTT telemetry every 1000 milliseconds; it runs the mqttTask. Acoustic analysis runs on the Raspberry Pi. Does not estimate respiratory rate.",
        full: "Full edition. The ESP32-S3 captures one INMP441 left channel at 48 kHz and publishes MQTT telemetry every 1000 milliseconds; it runs the mqttTask. Acoustic analysis runs on the Raspberry Pi. Does not estimate respiratory rate."
      }
    },

    tour_mlx: {
      match_predicates: [
        /mlx/i
      ],
      mp3_filename: {
        defense: "tour_mlx-defense-20261219-v1.mp3",
        full: "tour_mlx-full-20261219-v1.mp3"
      },
      fallback: {
        defense: "Defense edition. The MLX90640 32 by 24 thermal array feeds the Raspberry Pi. Its internal thermal loop runs at 4 Hz and publishes telemetry every 10 seconds. The Pi alarm gate uses SUSPECT 38.5, FEVER 40.0 and HYPERTHERMIA 41.0 degrees Celsius. EMPTY_PEN never alarms. Does not estimate respiratory rate.",
        full: "Full edition. The MLX90640 32 by 24 thermal array feeds the Raspberry Pi. Its internal thermal loop runs at 4 Hz and publishes telemetry every 10 seconds. The Pi alarm gate uses SUSPECT 38.5, FEVER 40.0 and HYPERTHERMIA 41.0 degrees Celsius. EMPTY_PEN never alarms. Does not estimate respiratory rate."
      }
    },

    tour_mic: {
      match_predicates: [
        /inmp|four four one/i
      ],
      mp3_filename: {
        defense: "tour_mic-defense-20261219-v1.mp3",
        full: "tour_mic-full-20261219-v1.mp3"
      },
      fallback: {
        defense: "Defense edition. The ESP32-S3 captures the INMP441 left channel at 48 kHz. On the Raspberry Pi, audio is converted to 16 kHz and turned into numpy log-mel features for frozen ONNX PANNs Cnn14_16k and a logistic cough head. Does not estimate respiratory rate; there is no respiratory-rate classifier.",
        full: "Full edition. The ESP32-S3 captures the INMP441 left channel at 48 kHz. On the Raspberry Pi, audio is converted to 16 kHz and turned into numpy log-mel features for frozen ONNX PANNs Cnn14_16k and a logistic cough head. Does not estimate respiratory rate; there is no respiratory-rate classifier."
      }
    },

    tour_tinyml: {
      match_predicates: [
        /tinyml|scoring|pipeline/i
      ],
      mp3_filename: {
        defense: "tour_tinyml-defense-20261219-v1.mp3",
        full: "tour_tinyml-full-20261219-v1.mp3"
      },
      fallback: {
        defense: "Defense edition. Acoustic scoring runs on the Raspberry Pi: 48 kHz PCM is converted to 16 kHz numpy log-mel, passed through frozen ONNX PANNs Cnn14_16k, then a logistic head with deployed threshold 0.304. Holdout metrics: TP 67, FP 41, FN 136, TN 2024; precision 0.6204, recall 0.33, FPR 0.0199, F1 ~0.431. Does not estimate respiratory rate.",
        full: "Full edition. Acoustic scoring runs on the Raspberry Pi: 48 kHz PCM is converted to 16 kHz numpy log-mel, passed through frozen ONNX PANNs Cnn14_16k, then a logistic head with deployed threshold 0.304. Holdout metrics: TP 67, FP 41, FN 136, TN 2024; precision 0.6204, recall 0.33, FPR 0.0199, F1 ~0.431. Does not estimate respiratory rate."
      }
    },

    tour_usb: {
      match_predicates: [
        /usb-c/i
      ],
      mp3_filename: {
        defense: "tour_usb-defense-20261219-v1.mp3",
        full: "tour_usb-full-20261219-v1.mp3"
      },
      fallback: {
        defense: "Defense edition. USB-C powers the ESP32-S3 sensor rig. Telemetry moves over MQTT to the local bridge and PocketBase; inference decisions stay local, while stored telemetry, alerts and audio events are replicated to cloud PocketBase. The acoustic model does not estimate respiratory rate.",
        full: "Full edition. USB-C powers the ESP32-S3 sensor rig. Telemetry moves over MQTT to the local bridge and PocketBase; inference decisions stay local, while stored telemetry, alerts and audio events are replicated to cloud PocketBase. The acoustic model does not estimate respiratory rate."
      }
    },

    sim_thermal: {
      match_predicates: [
        /simulation start/i,
        /thermal/i
      ],
      mp3_filename: {
        defense: "sim_thermal-defense-20261219-v1.mp3",
        full: "sim_thermal-full-20261219-v1.mp3"
      },
      fallback: {
        defense: "Defense edition. Thermal simulation uses synthetic values and Math.random, not live inference. The pen-level verdict follows the worst occupied animal-sized blob; EMPTY_PEN never alarms. Thresholds are SUSPECT 38.5, FEVER 40.0 and HYPERTHERMIA 41.0 degrees Celsius. The Pi thermal loop runs at 4 Hz and publishes telemetry every 10 seconds. Does not estimate respiratory rate.",
        full: "Full edition. Thermal simulation uses synthetic values and Math.random, not live inference. The pen-level verdict follows the worst occupied animal-sized blob; EMPTY_PEN never alarms. Thresholds are SUSPECT 38.5, FEVER 40.0 and HYPERTHERMIA 41.0 degrees Celsius. The Pi thermal loop runs at 4 Hz and publishes telemetry every 10 seconds. Does not estimate respiratory rate."
      }
    },

    sim_acoustic: {
      match_predicates: [
        /simulation start/i,
        /acoustic/i
      ],
      mp3_filename: {
        defense: "sim_acoustic-defense-20261219-v1.mp3",
        full: "sim_acoustic-full-20261219-v1.mp3"
      },
      fallback: {
        defense: "Defense edition. Acoustic simulation uses synthetic values and Math.random, not live inference. The displayed cough probability uses one deployed boundary at 0.304 and is not a respiratory rate. The Raspberry Pi model scores cough probability from frozen ONNX PANNs Cnn14_16k log-mel features.",
        full: "Full edition. Acoustic simulation uses synthetic values and Math.random, not live inference. The displayed cough probability uses one deployed boundary at 0.304 and is not a respiratory rate. The Raspberry Pi model scores cough probability from frozen ONNX PANNs Cnn14_16k log-mel features."
      }
    },

    sim_complete: {
      match_predicates: [
        /returned to nominal|simulation complete/i
      ],
      mp3_filename: {
        defense: "sim_complete-defense-20261219-v1.mp3",
        full: "sim_complete-full-20261219-v1.mp3"
      },
      fallback: {
        defense: "Defense edition. Simulation complete: the synthetic pen has returned to nominal. The deployed cough head uses threshold 0.304 with holdout precision 0.6204, recall 0.33 and FPR 0.0199; thermal thresholds are SUSPECT 38.5, FEVER 40.0 and HYPERTHERMIA 41.0. Does not estimate respiratory rate.",
        full: "Full edition. Simulation complete: the synthetic pen has returned to nominal. The deployed cough head uses threshold 0.304 with holdout precision 0.6204, recall 0.33 and FPR 0.0199; thermal thresholds are SUSPECT 38.5, FEVER 40.0 and HYPERTHERMIA 41.0. Does not estimate respiratory rate."
      }
    }
  };

  function normalizeMode(mode) {
    return String(mode || "defense").toLowerCase() === "full" ? "full" : "defense";
  }

  function getMode() {
    const configured = window.PIGPULSE_CONFIG && window.PIGPULSE_CONFIG.edition;
    const declared = document.documentElement && document.documentElement.getAttribute("data-edition");
    return normalizeMode(configured || declared || "defense");
  }

  function resolve(text, mode) {
    const input = String(text || "");
    normalizeMode(mode);
    for (let i = 0; i < routeOrder.length; i += 1) {
      const entry = manifest[routeOrder[i]];
      const matches = entry.match_predicates.every(function (predicate) {
        predicate.lastIndex = 0;
        return predicate.test(input);
      });
      if (matches) return routeOrder[i];
    }
    return null;
  }

  function getAsset(route, mode) {
    const entry = manifest[route];
    if (!entry) return null;
    const assets = entry.mp3_filename;
    if (typeof assets === "string") return assets;
    const selected = normalizeMode(mode == null ? getMode() : mode);
    return assets[selected] || assets.defense || null;
  }

  function getFallback(route, mode) {
    const entry = manifest[route];
    if (!entry) return null;
    const selected = normalizeMode(mode == null ? getMode() : mode);
    return entry.fallback[selected] || entry.fallback.defense || null;
  }

  window.PigPulseNarrations = {
    manifest: manifest,
    routeOrder: routeOrder.slice(),
    resolve: resolve,
    getMode: getMode,
    getAsset: getAsset,
    getFallback: getFallback
  };

  // Backward-compatible alias for any existing inline references.
  window.contentMap = manifest;
})();
