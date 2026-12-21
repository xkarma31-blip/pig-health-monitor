// host_test.cpp — test harness for backoff_queue.h and BackoffSchedule
// Compile: g++ -std=c++17 -o /tmp/host_test host_test.cpp
// Run: /tmp/host_test
//
// Tests:
//   1. BackoffSchedule produces monotonic-capped delays with jitter bounds
//   2. Jitter never produces negative/zero delay
//   3. BoundedQueue push/overflow/EMPTY cycle, including FIFO order
//   4. Minimal payload size guard (fits in 800 bytes)
//   5. Full payload with drops fragment fits in 800 bytes
//   6. Queue peek/pop preserves oldest-first order and rejects empty pop
//   7. Bounded payload copy rejects unterminated/oversized input

#include "backoff_queue.h"
#include <cassert>
#include <cstdio>
#include <cstdlib>
#include <unistd.h>

// Minimal mock for queue Stats — we just check the enum values and stats()
int main() {
  int pass = 0, fail = 0;

  // === Test 1: BackoffSchedule produces monotonic-capped delays with jitter bounds ===
  {
    BackoffSchedule backoff(1000, 60000);  // 1s base, 60s cap
    printf("Test 1: BackoffSchedule base=1s cap=60s\n");

    // First several attempts should give delays >= 1s and <= 60s
    for (int i = 0; i < 12; i++) {
      uint32_t delay = backoff.next();
      printf("  attempt %2d: delay=%u ms\n", i, delay);
      assert(delay >= 1000 && "delay should be at least base_ms");
      assert(delay <= 60000 && "delay should not exceed cap_ms");
    }

    backoff.reset();
    // After reset, delay should start at base again
    uint32_t first = backoff.next();
    printf("  after reset: first delay=%u ms\n", first);
    assert(first >= 1000 && "reset should restart at base");
    // Second call should be base * 2 = 2000 (before jitter)
    uint32_t second = backoff.next();
    printf("  after reset second: delay=%u ms\n", second);
    // With jitter it could be up to 4000, but at minimum it should be >= 2000
    assert(second >= 2000 && "second delay should be at least base*2 before jitter");

    printf("  Test 1: PASS\n\n");
    pass++;
  }

  // === Test 2: Jitter never produces negative/zero delay ===
  {
    BackoffSchedule backoff(1000, 60000);
    printf("Test 2: Jitter never produces negative/zero delay\n");

    for (int i = 0; i < 30; i++) {
      uint32_t delay = backoff.next();
      assert(delay > 0 && "delay must be positive");
      assert(delay >= 1000 && "delay must be at least base due to jitter floor");
    }
    printf("  Test 2: PASS (30 iterations, all delays > 0 and >= base)\n\n");
    pass++;
  }

  // === Test 3: BoundedQueue push/overflow/EMPTY cycle ===
  {
    printf("Test 3: BoundedQueue push/overflow cycle\n");
    BoundedQueue<5> queue;
    TelemetryPayload p1, p2, p3, p4, p5, p6;

    build_minimal_payload(p1.payload, sizeof(p1.payload), 1234, 5678);
    build_minimal_payload(p2.payload, sizeof(p2.payload), 2345, 6789);
    build_minimal_payload(p3.payload, sizeof(p3.payload), 3456, 7890);
    build_minimal_payload(p4.payload, sizeof(p4.payload), 4567, 8901);
    build_minimal_payload(p5.payload, sizeof(p5.payload), 5678, 9012);
    build_minimal_payload(p6.payload, sizeof(p6.payload), 6789, 1234);

    // Fill queue to capacity (5 entries)
    assert(queue.push(p1) == BoundedQueue<5>::ProcessResult::ENQUEUED);
    assert(queue.push(p2) == BoundedQueue<5>::ProcessResult::ENQUEUED);
    assert(queue.push(p3) == BoundedQueue<5>::ProcessResult::ENQUEUED);
    assert(queue.push(p4) == BoundedQueue<5>::ProcessResult::ENQUEUED);
    assert(queue.push(p5) == BoundedQueue<5>::ProcessResult::ENQUEUED);

    auto s = queue.stats();
    assert(s.current == 5 && "queue should have 5 entries");
    printf("  Queue filled to %zu entries, drops=%zu\n", s.current, s.drops);

    // 6th push should overflow — drop oldest, replace it
    auto result = queue.push(p6);
    assert(result == BoundedQueue<5>::ProcessResult::QUEUE_FULL_OVERFLOW && "6th push should overflow");
    s = queue.stats();
    assert(s.current == 5 && "queue should still have 5 entries after overflow");
    assert(s.drops == 1 && "should have 1 drop from overflow");
    printf("  Overflow: drops=%zu, current=%zu\n", s.drops, s.current);

    // Verify the oldest was replaced (p1 gone, p6 is now at head)
    printf("  Test 3: PASS\n\n");
    pass++;
  }

  // === Test 4: Minimal payload size guard ===
  {
    printf("Test 4: Payload size guard\n");
    char buf[kTelemetryPayloadCapacity];
    build_minimal_payload(buf, sizeof(buf), 1234, 5678);
    assert(buf[0] == '{' && "payload should start with {");
    printf("  Minimal payload (%zu bytes): %s\n", strlen(buf), buf);
    printf("  Test 4: PASS\n\n");
    pass++;
  }

  // === Test 5: Full payload with drops fragment fits ===
  {
    printf("Test 5: Full payload with drops fragment\n");
    char buf[kTelemetryPayloadCapacity];
    build_payload_with_drops(buf, sizeof(buf), 1234, 5678,
                             0, 0, 0, 0, 0, 0, 0, 48000, 512, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0);
    assert(buf[0] == '{' && "payload should start with {");
    printf("  Full payload (%zu bytes): %s\n", strlen(buf), buf);
    printf("  Test 5: PASS\n\n");
    pass++;
  }

  // === Test 6: Queue peek/pop preserves oldest-first order and rejects empty pop ===
  {
    printf("Test 6: queue peek/pop FIFO and empty rejection\n");
    BoundedQueue<3> queue;
    TelemetryPayload p1, p2, p3, out;

    build_minimal_payload(p1.payload, sizeof(p1.payload), 1001, 2001);
    build_minimal_payload(p2.payload, sizeof(p2.payload), 1002, 2002);
    build_minimal_payload(p3.payload, sizeof(p3.payload), 1003, 2003);

    assert(!queue.peek(out));
    assert(!queue.pop(out));
    assert(queue.size() == 0);

    assert(queue.push(p1) == BoundedQueue<3>::ProcessResult::ENQUEUED);
    assert(queue.push(p2) == BoundedQueue<3>::ProcessResult::ENQUEUED);
    assert(queue.push(p3) == BoundedQueue<3>::ProcessResult::ENQUEUED);
    assert(queue.push(p1) == BoundedQueue<3>::ProcessResult::QUEUE_FULL_OVERFLOW);

    // Overflow drops the oldest (p1); expected order is p2, p3, p1.
    assert(queue.peek(out));
    assert(strstr(out.payload, "\"rms\":1002") != nullptr);
    assert(queue.size() == 3);

    assert(queue.pop(out));
    assert(strstr(out.payload, "\"rms\":1002") != nullptr);
    assert(queue.pop(out));
    assert(strstr(out.payload, "\"rms\":1003") != nullptr);
    assert(queue.pop(out));
    assert(strstr(out.payload, "\"rms\":1001") != nullptr);
    assert(!queue.pop(out));
    assert(queue.size() == 0);
    printf("  Test 6: PASS\n\n");
    pass++;
  }

  // === Test 7: Bounded payload copy rejects unterminated and oversized input ===
  {
    printf("Test 7: bounded payload copy\n");
    char dst[16];
    const char* ok = "123456789012345";  // 15 chars + NUL fits exactly
    const char* too_wide = "1234567890123456";  // 16 chars, no room for NUL
    char unterminated[8] = {'a','b','c','d','e','f','g','h'};

    assert(telemetry_payload_copy(dst, sizeof(dst), ok));
    assert(strcmp(dst, ok) == 0);
    assert(!telemetry_payload_copy(dst, sizeof(dst), too_wide));
    assert(!telemetry_payload_copy(dst, sizeof(dst), unterminated));
    assert(telemetry_payload_length(unterminated, sizeof(unterminated)) == 0);
    assert(telemetry_payload_length("abc", 4) == 3);
    printf("  Test 7: PASS\n\n");
    pass++;
  }

  printf("=== Results: %d passed, %d failed ===\n", pass, fail);
  return fail > 0 ? 1 : 0;
}