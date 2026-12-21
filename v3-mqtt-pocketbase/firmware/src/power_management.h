/**
 * PigPulse v3 — ESP32-S3 Power Management Module
 * With ULP FSM Coprocessor Integration
 * 
 * Features:
 *  - Dynamic light/deep sleep transitions
 *  - External SPI flash leakage reduction
 *  - GPIO pin isolation to minimize static current
 *  - INT8-quantized TinyML model energy optimization tracking
 *  - ULP FSM coprocessor for always-on sensor monitoring during deep sleep
 */

#ifndef POWER_MANAGEMENT_H
#define POWER_MANAGEMENT_H

#include "Arduino.h"

// ============================================================
// ESP32-S3 RTC Slow Memory Macros
// ============================================================
// RTC slow memory starts at address 0x50000200 on ESP32-S3
// These macros provide safe access to RTC_SLOW_MEM

#ifndef RTC_SLOW_REG
#define RTC_SLOW_REG(reg) (*(volatile uint32_t *)(0x50000200 + (reg)))
#endif

#ifndef RTC_SLOW_ADDR
#define RTC_SLOW_ADDR(reg) (*(volatile uint32_t *)(0x50000200 + (reg)))
#endif

// ============================================================
// RTC SLOW MEMORY LAYOUT (16 KB total, accessed by both CPU and ULP)
// ============================================================
// We use the first 16 bytes for ULP-to-CPU communication

// Offset 0: ULP wakeup flag
//   Bit 31: Temperature threshold exceeded
//   Bit 30: Audio energy threshold exceeded  
//   Bits 29:0: Reserved
#define RTC_FLAG_OFFSET 0
#define RTC_FLAG_TEMP (1U << 31)
#define RTC_FLAG_AUDIO (1U << 30)

// Offset 4: Last MLX90640 measured temperature (°C * 100, so 37.5°C = 3750)
#define RTC_TEMP_OFFSET 4

// Offset 8: Last audio energy reading (ADC counts, scaled)
#define RTC_AUDIO_OFFSET 8

// Offset 12: ULP program status/debug
#define RTC_STATUS_OFFSET 12

// ============================================================
// Power mode enumeration
// ============================================================
typedef enum {
    POWER_MODE_ACTIVE,       // Full operation, both cores running
    POWER_MODE_LIGHT_SLEEP, // CPU clock-gated, RAM retained, peripherals off
    POWER_MODE_DEEP_SLEEP,  // CPU and most peripherals powered off, RTC only
    POWER_MODE_ULP_RUNNING  // ULP coprocessor running, main CPU asleep
} power_mode_t;

// ============================================================
// ULP FSM coprocessor configuration
// ============================================================
typedef struct {
    float fever_threshold_celsius;    // Fever detection threshold (e.g., 39.5)
    float audio_energy_threshold;     // Audio energy threshold (ADC counts above baseline)
    uint32_t sleep_duration_ms;       // Max deep sleep duration before timer wakeup
    bool enable_temperature_monitoring;  // Whether to monitor MLX90640 via ULP I2C
    bool enable_audio_monitoring;       // Whether to monitor audio via SAR ADC
} ulp_config_t;

// ============================================================
// Power state snapshot for reporting
// ============================================================
typedef struct {
    power_mode_t current_mode;
    uint32_t uptime_ms;
    float battery_pct;
    float battery_v;
    int32_t rssi;
    uint32_t free_heap;
    uint32_t rtc_memory;  // RTC retention value
    bool flash_powered_down;
    bool ulp_running;
    uint32_t ulp_flags;       // ULP-triggered flags (temp/audio thresholds)
    int32_t last_ulp_temp;    // Last temperature read by ULP (°C * 100)
    uint32_t last_ulp_audio;  // Last audio energy reading by ULP
} power_state_t;

// ============================================================
// ULP sensor sampling configuration
// ============================================================
typedef struct {
    uint32_t sleep_ms;            // Target deep sleep duration
    bool use_ulp;                 // Whether ULP coprocessor is active
    uint16_t sensor_samples;      // Number of samples ULP collects per cycle
    uint16_t sample_interval_us;  // Interval between ULP samples (µs)
} ulp_sensor_config_t;

// ============================================================
// Forward declaration for ULP FSM monitor class
// ============================================================
class UlpFsmMonitor;

// ============================================================
// Power Manager API Declarations
// ============================================================

/** 
 * @brief Initialize power management subsystem
 * - Configure GPIO isolation
 * - Apply flash leakage reduction
 * - Initialize RTC memory retention
 * - Setup ULP FSM coprocessor (if enabled)
 */
void power_manager_init(void);

/** 
 * @brief Set the current power mode
 * @param mode Target power mode
 * @return true if mode change succeeded
 */
bool power_manager_set_mode(power_mode_t mode);

/** 
 * @brief Get current power state snapshot
 * @param state Output structure filled with current state
 * @return true if state retrieved successfully
 */
bool power_manager_get_state(power_state_t *state);

/** 
 * @brief Configure ULP sensor sampling parameters
 * @param config ULP configuration structure
 * @return true if configuration applied
 */
bool power_manager_config_ulp(const ulp_config_t *config);

/** 
 * @brief Enter deep sleep with optional RTC memory retention
 * @param ms Deep sleep duration in milliseconds
 * @param rtc_val Value to retain in RTC memory (0 = retain uptime counter)
 * @return Never returns (chip resets after deep sleep)
 */
void power_manager_enter_deep_sleep(uint32_t ms, uint32_t rtc_val);

/** 
 * @brief Enter light sleep for a specified duration
 * @param ms Light sleep duration in milliseconds
 * @return true if light sleep entered
 */
bool power_manager_enter_light_sleep(uint32_t me);

/** 
 * @brief Power down external SPI flash to reduce light-sleep current
 * @param enable true = power down flash, false = keep powered
 * @return true if operation succeeded
 */
bool power_manager_set_flash_power(bool enable);

/** 
 * @brief Isolate GPIO pins with default pullups to reduce leakage
 * @param pin GPIO number to isolate, or -1 to isolate all applicable pins
 * @return true if isolation applied
 */
bool power_manager_isolate_gpio(int pin);

/** 
 * @brief Write a value to RTC slow memory (retains across deep sleep)
 * @param reg RTC register offset (RTC_SLOW_MEM start)
 * @param value 32-bit value to write
 */
static inline void power_manager_rtc_write(uint32_t reg, uint32_t value) {
    RTC_SLOW_REG(reg) = value;
}

/** 
 * @brief Read a value from RTC slow memory
 * @param reg RTC register offset (RTC_SLOW_MEM start)
 * @return 32-bit value read
 */
static inline uint32_t power_manager_rtc_read(uint32_t reg) {
    return RTC_SLOW_REG(reg);
}

/** 
 * @brief Verify that the TinyML model is INT8 quantized for minimum energy per inference
 * @param model_size_bytes Size of the model binary
 * @return true if model is quantized and optimized
 */
bool power_manager_verify_model_quantization(size_t model_size_bytes);

/** 
 * @brief Calculate estimated energy per inference on ESP32-S3
 * @param model_size_kb Model size in KB (INT8 quantized)
 * @param core_id Which core runs inference (0 or 1)
 * @return Estimated energy in microjoules per inference
 */
float power_manager_estimate_inference_energy(uint32_t model_size_kb, int core_id);

/** 
 * @brief Enter optimized sleep cycle for battery-powered pig sensor node
 * \n
 * Sequence:
 * 1. If ULP config provided, ULP runs sensor sampling during deep sleep
 * 2. If threshold exceeded, stay awake and report (ULP sets RTC flag)
 * 3. If no threshold, enter deep sleep until next cycle
 * 
 * @param sleep_ms Target deep sleep duration (ms)
 * @param ulp_config ULP configuration (can be NULL if not using ULP)
 * @param fever_threshold Temperature threshold in Celsius for wake-on-alert
 * @return true if sleep cycle initiated
 */
bool power_manager_sleep_cycle(uint32_t sleep_ms, const ulp_config_t *ulp_config, float fever_threshold);

/** 
 * @class UlpFsmMonitor
 * @brief ULP FSM coprocessor management class
 * 
 * Handles loading, starting, and communicating with the ULP FSM coprocessor.
 * The ULP program runs while the main CPU is in deep sleep, monitoring
 * sensors (MLX90640 thermal, INMP441 audio energy) and triggering wakeup
 * if thresholds are exceeded.
 */
class UlpFsmMonitor {
public:
    UlpFsmMonitor();
    ~UlpFsmMonitor();
    
    /** Initialize the ULP FSM monitor with configuration */
    bool init(const ulp_config_t *config);
    
    /** Start the ULP FSM program */
    bool start();
    
    /** Check if ULP triggered a wakeup due to threshold exceedance */
    bool check_wakeup_flag();
    
    /** Get the last temperature reading from ULP (°C * 100) */
    int32_t get_last_temp() const;
    
    /** Get the last audio energy reading from ULP (ADC counts) */
    uint32_t get_last_audio() const;
    
    /** Get the ULP program status code */
    uint32_t get_status() const;
    
    /** Reset the ULP flags and readings */
    void reset();

private:
    ulp_config_t config_;
    bool initialized_;
    uint32_t last_flags_;
    int32_t last_temp_;
    uint32_t last_audio_;
    uint32_t status_code_;
};

// ============================================================
// End of Power Manager Declaration
// ============================================================

#endif // POWER_MANAGEMENT_H