-- lua/thermal_alert.lua
-- Thermal data processing and zone-based fever detection for PigPulse
-- Connects ESP32 telemetry to gateway-level alert processing
-- NOTE: MLX90640 has 32x24 resolution; individual pig ID not possible at distance.
-- Zone-level monitoring only: warm blob + relative thresholding.

local _M = {}

-- cjson: JSON encoding/decoding (standard OpenResty library; ensure lua_package_path includes it)
local cjson = require "cjson"

-- Configuration: zone definitions (BARN ZONES, not individual pigs)
-- These should be calibrated per barn layout
-- Zone: {name, x_range, y_range, temp_threshold_warning, temp_threshold_critical}
-- x_range and y_range are inclusive index ranges [min, max]
_M.zones = {
    zone_1 = {name = "Zone A", x_min = 1, x_max = 16, y_min = 1, y_max = 12,
              temp_warning = 38.5, temp_critical = 39.5},
    zone_2 = {name = "Zone B", x_min = 17, x_max = 32, y_min = 1, y_max = 12,
              temp_warning = 38.5, temp_critical = 39.5},
    zone_3 = {name = "Zone C", x_min = 1, x_max = 32, y_min = 13, y_max = 24,
              temp_warning = 38.5, temp_critical = 39.5},
}

-- Temperature smoothing buffer (per-zone, last N readings)
-- In production this would be in redis/valkey; here we use a simple circular buffer
local smoothing_buffer = {}
local buffer_size = 5

-- Internal: Get zone definition by name
local function get_zone(name)
    return _M.zones[name]
end

-- Internal: Get all zone names
local function get_zone_names()
    local names = {}
    for name in pairs(_M.zones) do
        table.insert(names, name)
    end
    return names
end

-- Internal: Extract ROI (Region of Interest) from MLX90640 frame for a zone
-- Returns average temperature of pixels in the zone
local function get_zone_avg_temp(frame, zone)
    local sum = 0
    local count = 0
    for y = zone.y_min, zone.y_max do
        for x = zone.x_min, zone.x_max do
            -- MLX90640 frame is 0-indexed: 32 columns × 24 rows
            -- Frame layout: row-major, y * 32 + x
            local idx = (y - 1) * 32 + (x - 1)  -- convert to 0-indexed
            if frame[idx + 1] then  -- Lua is 1-indexed, adjust
                local t = frame[idx + 1]
                if t and t > 20.0 and t < 45.0 then  -- valid temperature range
                    sum = sum + t
                    count = count + 1
                end
            end
        end
    end
    if count > 0 then
        return sum / count
    else
        return nil
    end
end

-- Internal: Apply exponential moving average smoothing
local function smooth_temp(prev_val, new_val, alpha)
    if not prev_val then
        return new_val
    end
    return alpha * new_val + (1 - alpha) * prev_val
end

-- Internal: Get or initialize smoothing buffer for a zone
local function get_smoothing_key(zone_name)
    return "thermal_smooth:" .. zone_name
end

-- [[ API ]]

-- POST /api/thermal - Receive thermal telemetry from ESP32
-- Body JSON: {"temperature": <max temp in frame>, "zone_averages": {"zone_name": <temp>, ...}, "frame": [<vals>]}
-- Also supports legacy: {"temperature": <float>, "pig_id": "<optional>", "timestamp": <unix_ms>}
function _M.process_thermal(nginx_ctx, body)
    local frame = body and body.frame
    local max_temp = body and body.temperature
    local zone_avgs = body and body.zone_averages

    if not max_temp or not frame then
        ngx.status = 400
        ngx.say('{"error":"Missing temperature or frame data"}')
        return
    end

    -- Build per-zone health status
    local zone_status = {}

    -- If zone_averages provided, use those; otherwise compute from full frame
    if zone_avgs then
        -- Use provided zone averages
        for zone_name, avg_temp in pairs(zone_avgs) do
            local zone = get_zone(zone_name)
            if zone then
                -- Apply smoothing
                local smooth_key = get_smoothing_key(zone_name)
                local prev_raw = ngx.shared.smooth_cache:get(smooth_key)
                if not prev_raw then
                    ngx.log(ngx.WARN, "thermal_alert: no prior smoothed value for zone ", zone_name, " – starting fresh (prev=25.0)")
                end
                local prev = prev_raw or 25.0
                local smoothed = smooth_temp(prev, avg_temp, 0.3)
                ngx.shared.smooth_cache:set(smooth_key, smoothed, 300)

                -- Determine health status
                local status = "NORMAL"
                if smoothed > zone.temp_critical then
                    status = "CRITICAL"
                elseif smoothed > zone.temp_warning then
                    status = "WARNING"
                end

                table.insert(zone_status, {
                    zone = zone_name,
                    avg_temp = string.format("%.2f", avg_temp),
                    smoothed_temp = string.format("%.2f", smoothed),
                    status = status,
                })
            end
        end
    else
        -- Compute zone averages from full frame (for backward compatibility)
        for zone_name, zone in pairs(_M.zones) do
            local avg = get_zone_avg_temp(frame, zone)
            if avg then
                -- Apply smoothing with persistence across requests
                local smooth_key = get_smoothing_key(zone_name)
                local prev_raw = ngx.shared.smooth_cache:get(smooth_key)
                if not prev_raw then
                    ngx.log(ngx.WARN, "thermal_alert: no prior smoothed value for zone ", zone_name, " – starting fresh (prev=25.0)")
                end
                local prev = prev_raw or 25.0
                local smoothed = smooth_temp(prev, avg, 0.3)
                ngx.shared.smooth_cache:set(smooth_key, smoothed, 300)

                -- Determine health status
                local status = "NORMAL"
                if smoothed > zone.temp_critical then
                    status = "CRITICAL"
                elseif smoothed > zone.temp_warning then
                    status = "WARNING"
                end

                table.insert(zone_status, {
                    zone = zone_name,
                    avg_temp = string.format("%.2f", avg),
                    smoothed_temp = string.format("%.2f", smoothed),
                    status = status,
                })
            end
        end
    end

    -- Determine overall status: CRITICAL always takes precedence over WARNING
    local overall = "NORMAL"
    local has_critical = false
    local has_warning = false
    for _, zs in ipairs(zone_status) do
        if zs.status == "CRITICAL" then
            has_critical = true
        elseif zs.status == "WARNING" then
            has_warning = true
        end
    end
    if has_critical then
        overall = "CRITICAL"
    elseif has_warning then
        overall = "WARNING"
    end

    -- Build response
    local payload = {
        timestamp = ngx.time() * 1000,
        max_temp = string.format("%.2f", max_temp),
        overall_status = overall,
        zones = zone_status,
    }

    -- Cache the result for real-time app consumption
    local cache_key = "thermal_last:" .. ngx.var.binary_remote_addr
    ngx.shared.telemetry_cache:set(cache_key, cjson.encode(payload), 30)

    ngx.header["Content-Type"] = "application/json"
    ngx.say(cjson.encode(payload))
end

-- GET /api/thermal/zone-health - Get current zone health status
function _M.zone_health()
    local result = {
        timestamp = os.time(),
        zones = {},
    }

    for zone_name, zone in pairs(_M.zones) do
        local smooth_key = get_smoothing_key(zone_name)
        local smoothed = ngx.shared.smooth_cache:get(smooth_key)

        local status = "NORMAL"
        if smoothed then
            if smoothed > zone.temp_critical then
                status = "CRITICAL"
            elseif smoothed > zone.temp_warning then
                status = "WARNING"
            end
        end

        table.insert(result.zones, {
            zone = zone_name,
            avg_temp = string.format("%.2f", smoothed or 25.0),
            status = status,
            threshold_warning = zone.temp_warning,
            threshold_critical = zone.temp_critical,
        })
    end

    ngx.header["Content-Type"] = "application/json"
    ngx.say(cjson.encode(result))
end

-- GET /api/thermal/stats - Get temperature statistics
function _M.stats()
    local all_temps = {}

    -- Collect all zone smoothed values
    for zone_name, zone in pairs(_M.zones) do
        local smooth_key = get_smoothing_key(zone_name)
        local smoothed = ngx.shared.smooth_cache:get(smooth_key)
        if smoothed then
            table.insert(all_temps, smoothed)
        end
    end

    table.sort(all_temps)

    local stats = {
        timestamp = os.time(),
        min_temp = all_temps[1] or 0,
        max_temp = all_temps[#all_temps] or 0,
        median_temp = all_temps[math.floor(#all_temps / 2)] or 0,
        zone_count = #_M.zones,
    }

    if #all_temps > 0 then
        -- Compute simple mean
        local sum = 0
        for _, t in ipairs(all_temps) do
            sum = sum + t
        end
        stats.avg_temp = string.format("%.2f", sum / #all_temps)
    else
        stats.avg_temp = "0.00"
    end

    ngx.header["Content-Type"] = "application/json"
    ngx.say(cjson.encode(stats))
end

-- Initialize shared dictionary accessor (lazy)
function _M.init_cache()
    if not ngx.shared.smooth_cache then
        ngx.log(ngx.ERR, "smooth_cache shared dict not configured")
    end
    if not ngx.shared.telemetry_cache then
        ngx.log(ngx.ERR, "telemetry_cache shared dict not configured")
    end
end

return _M