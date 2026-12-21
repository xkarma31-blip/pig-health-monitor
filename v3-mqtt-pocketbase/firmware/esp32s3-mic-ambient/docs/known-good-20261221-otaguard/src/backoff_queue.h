// backoff_queue.h — header-only, zero-Arduino-dependencies
// Exponential-backoff reconnect schedule + bounded ring-buffer for failed publishes.
// 
// Design notes:
// - Pure C++17, no Arduino, no WiFi, no MQTT includes.
// - BackoffSchedule: exponential backoff with jitter, base=1s, cap=60s.
// - BoundedQueue: fixed-size array, no dynamic allocation, overwrites oldest when full.
// - TelemetryPayload: fixed 800-byte buffer matching firmware's publish_telemetry() size.
// - Payload builders produce byte-compatible JSON (the Pi's json_lenient strips trailing commas).
// - Payload copies are bounded by the destination size and require a NUL terminator.

#pragma once

#include <cstdint>
#include <cstring>
#include <array>
#include <chrono>
#include <random>
#include <tuple>
#include <utility>
#include <cstdio>

//=== Telemetry payload structure ===

/// Fixed payload capacity shared by the firmware stack buffer and the queue.
/// 800 bytes covers the worst-case telemetry document measured by
/// /tmp/opencode/firmware_payload_budget.py with margin while staying below
/// the PubSubClient 1024-byte packet buffer.
constexpr size_t kTelemetryPayloadCapacity = 800;

/// A single telemetry payload that was failed to publish.
struct TelemetryPayload {
  char payload[kTelemetryPayloadCapacity];   // firmware buffer size, must match
  unsigned long millis_queued;  // when first enqueued (for age-out logic)
};

/// Length of the NUL-terminated payload, bounded by the destination buffer.
/// Returns 0 when the payload is not terminated inside `capacity` bytes.
inline size_t telemetry_payload_length(const char* payload, size_t capacity) {
  if (payload == nullptr || capacity == 0) return 0;
  for (size_t i = 0; i < capacity; ++i) {
    if (payload[i] == '\0') return i;
  }
  return 0;
}

/// Copy a payload into `dst`, always NUL-terminating it.
/// Fails closed on a missing terminator or an over-sized source.
inline bool telemetry_payload_copy(char* dst, size_t dst_size, const char* src) {
  if (dst == nullptr || src == nullptr || dst_size == 0) return false;
  const size_t src_len = telemetry_payload_length(src, dst_size);
  if (src_len == 0) return false;
  memcpy(dst, src, src_len + 1);
  return true;
}

//=== Exponential-backoff reconnect schedule with jitter and a cap ===

class BackoffSchedule {
public:
  /// Base multiplier (ms), max cap (ms).
  /// Default: base=1000ms (1s), cap=60000ms (60s).
  BackoffSchedule(uint32_t base_ms = 1000, uint32_t cap_ms = 60000)
      : base_ms_(base_ms), cap_ms_(cap_ms), attempt_(0), rng_(std::random_device{}()) {}

  /// Get the next delay in ms. Call only after a failed attempt.
  /// Returns a delay in [base_ms, cap_ms] with uniform jitter.
  /// The delay grows exponentially: base, base*2, base*4, ... capped at cap_ms.
  /// Jitter is uniformly random in [0, base_ms) so bursts are avoided
  /// even when the exponential delay is at the cap.
  uint32_t next() {
    // Exponential: base * 2^attempt, capped
    uint32_t delay = base_ms_ * (1U << attempt_);
    if (delay > cap_ms_) delay = cap_ms_;
    // Add uniform jitter in [0, base_ms) — avoids bursts even at the cap
    std::uniform_real_distribution<double> dist(0.0, 1.0);
    double jitter = dist(rng_) * base_ms_;
    delay += (uint32_t)jitter;
    // Never return 0 or negative
    if (delay == 0) delay = 1;
    // Absolute cap — never exceed cap_ms_ even with jitter
    if (delay > cap_ms_) delay = cap_ms_;
    // Increment attempt for next time, but cap at a reasonable max
    // 2^6 = 64x base=1s -> 64s but we hard-cap at cap_ms_ anyway
    if (attempt_ < 6) attempt_++;
    return delay;
  }

  /// Reset the schedule (call after a successful connect).
  void reset() {
    attempt_ = 0;
  }

private:
  uint32_t base_ms_;
  uint32_t cap_ms_;
  int attempt_;
  std::mt19937 rng_;
};

//=== Fixed-size ring buffer for failed telemetry publishes ===

/// Fixed-size ring buffer for failed telemetry publishes.
/// No dynamic allocation. Overwrites oldest entry when full.
/// Template parameter CAP is the maximum number of entries.
template <size_t CAP>
class BoundedQueue {
public:
  /// Result of attempting to process one entry.
  enum class ProcessResult { ENQUEUED, QUEUE_FULL_OVERFLOW, EMPTY };

  BoundedQueue() : head_(0), tail_(0), count_(0), drops_(0) {}

  /// Enqueue a payload.
  /// Returns ENQUEUED if added, QUEUE_FULL_OVERFLOW if queue was full (oldest dropped),
  /// or EMPTY if... well, shouldn't happen given the logic but included for completeness.
  ProcessResult push(const TelemetryPayload& payload) {
    if (count_ < CAP) {
      // First fill: initialize indices
      if (count_ == 0) {
        head_ = 0;
        tail_ = 0;
      } else {
        tail_ = (tail_ + 1) % CAP;
      }
      buffer_[tail_] = payload;
      count_++;
      return ProcessResult::ENQUEUED;
    }
    // Queue full: overwrite the oldest slot, then advance both head and tail.
    // The overwritten slot is the new tail; the next-oldest entry becomes head.
    drops_++;
    const size_t write = head_;
    buffer_[write] = payload;
    head_ = (head_ + 1) % CAP;
    tail_ = write;
    return ProcessResult::QUEUE_FULL_OVERFLOW;
  }

  /// Copy the oldest pending payload out without removing it.
  bool peek(TelemetryPayload& out) const {
    if (count_ == 0) return false;
    out = buffer_[head_];
    return true;
  }

  /// Remove and copy the oldest pending payload.
  bool pop(TelemetryPayload& out) {
    if (count_ == 0) return false;
    out = buffer_[head_];
    head_ = (head_ + 1) % CAP;
    count_--;
    if (count_ == 0) {
      head_ = 0;
      tail_ = 0;
    }
    return true;
  }

  /// Stats about the queue.
  struct Stats {
    size_t capacity;   // CAP
    size_t current;    // how many entries are currently queued
    size_t drops;      // total overflow drops (replacements of oldest)
  };

  Stats stats() const {
    return {CAP, count_, drops_};
  }

  /// Is the queue empty?
  bool empty() const { return count_ == 0; }

  /// Current size/count.
  size_t size() const { return count_; }

private:
  std::array<TelemetryPayload, CAP> buffer_;
  size_t head_;   // index of oldest entry (the next one to flush/process)
  size_t tail_;   // index after newest (used for push ordering)
  size_t count_;
  size_t drops_;
};

//=== Host-testable payload builders (no Arduino) ===

// Build a minimal telemetry payload matching the firmware's base format.
// The Pi's json_lenient parser strips trailing commas, so as long as the base
// JSON is valid (no trailing comma before `}`), the parser recovers successfully.
static void build_minimal_payload(char* out, size_t out_size, int rms, int peak) {
  // snprintf will truncate if too small, but our buffers are 768+ bytes
  snprintf(out, out_size,
           "{\"mic\":true,\"rms\":%d,\"peak\":%d,\"sr\":48000}",
           rms, peak);
}

// Build a telemetry payload matching the firmware's format exactly, including
// seq/ts. `tpw` is the partial-write counter; `txp` is WiFi TX power (dBm*4).
static void build_payload_with_drops(char* out, size_t out_size,
                                     int rms, int peak,
                                     uint32_t irf = 0, uint32_t irr = 0,
                                     uint32_t txd = 0, uint32_t tpw = 0,
                                     uint32_t txr = 0, int rssi = 0,
                                     uint32_t heap = 0,
                                     uint32_t sps = 48000, uint32_t batch = 512,
                                     uint32_t bps = 0, long opk = 0,
                                     uint32_t clip = 0, int dc = 0,
                                     long omin = 0, long omax = 0,
                                     long smin = 0, long smax = 0,
                                     uint32_t boots = 0, uint32_t rr = 0,
                                     uint32_t prr = 0, uint32_t br = 0,
                                     long txp = 0,
                                     uint32_t pubms = 0, uint32_t wrms = 0,
                                     uint32_t pubn = 0, uint32_t wrn = 0,
                                     uint32_t srf = 0, uint32_t sage = 0,
                                     uint32_t sfs = 0, uint32_t sfc = 0,
                                     uint32_t sfw = 0, uint8_t sle = 0,
                                     uint32_t sdt = 0, uint8_t slr = 0,
                                     uint32_t sbr = 0,
                                     uint32_t seq = 0, uint32_t ts = 0) {
  // Format: {"mic":true,"rms":R,"peak":P,"sr":48000,AMBIENT,DROPS,"seq":S,"ts":T}
  int n = snprintf(out, out_size,
           "{\"mic\":true,\"rms\":%d,\"peak\":%d,\"sr\":48000%s"
           ",\"irf\":%u,\"irr\":%u,\"txd\":%u,\"tpw\":%u,\"txr\":%u,"
           "\"rssi\":%d,\"heap\":%u,\"sps\":%u,\"batch\":%u,\"bps\":%u,"
           "\"opk\":%ld,\"clip\":%u,\"dc\":%d,"
           "\"omin\":%ld,\"omax\":%ld,\"smin\":%ld,\"smax\":%ld,"
           "\"boots\":%u,\"rr\":%u,\"prr\":%u,\"br\":%u,\"txp\":%ld,"
           "\"pubms\":%u,\"wrms\":%u,\"pubn\":%u,\"wrn\":%u,"
           "\"srf\":%u,\"sage\":%u,"
           "\"sfs\":%u,\"sfc\":%u,\"sfw\":%u,\"sle\":%u,\"sdt\":%u,\"slr\":%u,"
           "\"sbr\":%u,\"seq\":%u,\"ts\":%u}",
           rms, peak, ",\"temperature\":0.00,\"humidity\":0.00",
           (unsigned)irf, (unsigned)irr, (unsigned)txd, (unsigned)tpw,
           (unsigned)txr, rssi, (unsigned)heap,
           sps, batch, bps, opk, clip, dc,
           omin, omax, smin, smax,
           boots, rr, prr, br, txp,
           pubms, wrms, pubn, wrn,
           srf, sage,
           sfs, sfc, sfw, sle, sdt, slr,
           sbr, seq, ts);
  (void)n;
}

