#pragma once

#include <stddef.h>

namespace PigPulse {

// PubSubClient owns one buffer for a complete MQTT packet: topic, payload, and
// variable-length MQTT framing. Keep a margin so future metadata cannot turn a
// successful JSON build into a silent publish failure.
constexpr size_t kMqttPacketBufferBytes = 4096;
constexpr size_t kMqttPacketHeaderReserveBytes = 5;
constexpr size_t kMqttPacketSafetyMarginBytes = 64;

constexpr size_t mqttPacketBytes(size_t topicBytes, size_t payloadBytes) {
  return kMqttPacketHeaderReserveBytes + 2 + topicBytes + payloadBytes;
}

inline bool canPublishMqtt(const char* topic, size_t payloadBytes) {
  if (topic == nullptr) return false;
  return mqttPacketBytes(__builtin_strlen(topic), payloadBytes) <=
         kMqttPacketBufferBytes - kMqttPacketSafetyMarginBytes;
}

}  // namespace PigPulse
