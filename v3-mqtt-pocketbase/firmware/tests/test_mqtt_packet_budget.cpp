#include <cassert>
#include <cstring>

#include "MqttPacketBudget.h"

int main() {
  using namespace PigPulse;
  const char* const telemetryTopic = "pig/esp32-001/telemetry";
  const size_t topicBytes = std::strlen(telemetryTopic);
  const size_t maxPayload = kMqttPacketBufferBytes -
                            kMqttPacketSafetyMarginBytes -
                            kMqttPacketHeaderReserveBytes - 2 - topicBytes;

  // A 1,024-byte encoded MLX90640 frame plus normal metadata must fit.
  assert(canPublishMqtt(telemetryTopic, 1500));

  // The defined 64-byte safety margin is enforced at its exact boundary.
  assert(canPublishMqtt(telemetryTopic, maxPayload));
  assert(!canPublishMqtt(telemetryTopic, maxPayload + 1));

  // Do not hand PubSubClient an oversized payload; its buffer includes MQTT framing.
  assert(!canPublishMqtt(telemetryTopic, kMqttPacketBufferBytes));

  // Topic bytes, payload bytes, and a conservative 5-byte MQTT header are counted.
  assert(mqttPacketBytes(3, 10) == 20);
  assert(!canPublishMqtt(nullptr, 10));
  return 0;
}
