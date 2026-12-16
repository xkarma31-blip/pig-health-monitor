-- zone_guard.lua -- PigPulse v3 gateway zone-fever screening layer.
--
-- Sits in front of the telemetry collector/bridge and applies the project's
-- honest rule set: zone-level, sustained, relative-to-7-day-baseline fever
-- screening.  It does NOT identify individual pigs (MLX90640 is 32x24 and has
-- no ear ROI) and it does NOT diagnose.  It answers one question per zone:
-- "is this zone sustained-above-baseline enough that a human should look?"
--
-- Design notes
-- * Stateful admission control (dedup, per-device sequence, zone state,
--   alert cooldown) lives in ValKey, not in Lua worker memory, so every
--   worker agrees and a restart does not invent alerts.
-- * Every read-modify-write of zone state is serialized with a per-zone
--   resty.lock, so concurrent elevated readings produce exactly one alert.
-- * OpenResty 1.31.9.1 added atomic ownership checks to shdict locks; this
--   module relies on that (an expired lock owner cannot clear a successor's
--   lock).
-- * HMAC-SHA256 binds the token to the device id.  TLS is mandatory in any
--   non-loopback deployment; this is a policy layer, not a transport.

local cjson_ok, cjson = pcall(require, "cjson.safe")
if not cjson_ok then
    cjson = require "cjson"
end

local redis = require "resty.redis"
local limit_req = require "resty.limit.req"
local resty_lock = require "resty.lock"
local hmac = require "resty.openssl.hmac"
local rstring = require "resty.string"

local _M = {}

local function env_num(name, default)
    local raw = os.getenv(name)
    if not raw or raw == "" then
        local g = _G[name]
        if g ~= nil and g ~= "" then
            local n = tonumber(g)
            if n then return n end
        end
        return default
    end
    local n = tonumber(raw)
    if not n then return default end
    return n
end

local cfg = {
    host = os.getenv("ZP_REDIS_HOST") or _G.ZP_REDIS_HOST or "127.0.0.1",
    port = env_num("ZP_REDIS_PORT", 6379),
    db = env_num("ZP_REDIS_DB", 0),
    timeout = env_num("ZP_REDIS_TIMEOUT_MS", 1500),

    secret = os.getenv("ZP_SECRET") or _G.ZP_SECRET or "dev-only-secret-change-me",

    -- 7-day baseline, 1 sample/min = 10,080 samples per zone.
    window_sec = env_num("ZP_WINDOW_SEC", 7 * 24 * 60 * 60),
    max_samples = env_num("ZP_MAX_SAMPLES", 10080),
    min_baseline = env_num("ZP_MIN_BASELINE", 20),

    -- Fever = sustained elevation against the zone baseline, plus a floor so a
    -- cold baseline cannot be dragged down by a permanently cool zone.
    fever_z = env_num("ZP_FEVER_Z", 2.0),
    fever_delta = env_num("ZP_FEVER_DELTA", 0.8),
    fever_floor = env_num("ZP_FEVER_FLOOR", 39.5),
    clear_z = env_num("ZP_CLEAR_Z", 1.0),
    clear_delta = env_num("ZP_CLEAR_DELTA", 0.4),
    min_streak = env_num("ZP_MIN_STREAK", 3),
    clear_streak = env_num("ZP_CLEAR_STREAK", 3),
    alert_cooldown = env_num("ZP_ALERT_COOLDOWN", 300),

    -- Per-device ingest limit (leaky bucket).  Global volume is the bridge's
    -- responsibility; this prevents one device from monopolizing the gateway.
    ingest_rate = env_num("ZP_INGEST_RATE", 120),
    ingest_burst = env_num("ZP_INGEST_BURST", 30),

    dedup_ttl = 600,
}

local lim

local function respond(code, obj)
    ngx.status = code
    ngx.header["Content-Type"] = "application/json"
    ngx.header["X-PigPulse-Gateway"] = "zone_guard/1.0"
    ngx.say(cjson.encode(obj))
end

local function r3(x)
    if type(x) ~= "number" or x ~= x then return 0 end
    return math.floor(x * 1000 + 0.5) / 1000
end

local function ct_eq(a, b)
    if type(a) ~= "string" or type(b) ~= "string" then return false end
    if #a ~= #b then return false end
    local diff = 0
    for i = 1, #a do
        diff = diff + math.abs(a:byte(i) - b:byte(i))
    end
    return diff == 0
end

local function hmac_hex(secret, msg)
    local h = hmac.new(secret, "sha256")
    h:update(msg)
    return rstring.to_hex(h:final())
end

local function active_secret()
    if ngx.var.zp_secret and ngx.var.zp_secret ~= "" then
        return ngx.var.zp_secret
    end
    return cfg.secret
end

local function ensure_ready()
    if lim then return true end
    local ok, err = pcall(function()
        lim = limit_req.new("zp_gate_store", cfg.ingest_rate, cfg.ingest_burst)
    end)
    if not lim then
        ngx.log(ngx.ERR, "zone_guard init failed: ", tostring(err))
        return false
    end
    ngx.log(ngx.ERR, "ensure_ready: lim=", tostring(lim ~= nil), " rate=", cfg.ingest_rate, " burst=", cfg.ingest_burst)
    return true
end

_M.init_worker = ensure_ready

local function authorized()
    local headers = ngx.req.get_headers()
    local raw = headers["authorization"] or headers["Authorization"]
        or headers["x-pigpulse-token"] or headers["X-PigPulse-Token"]
    if type(raw) ~= "string" then
        ngx.log(ngx.ERR, "zone_guard auth: no usable token header")
        return nil
    end
    local token = raw:match("^Bearer%s+(.+)$") or raw
    local device, sig = token:match("^([^:]+):(%x+)$")
    if not device or not sig then return nil end
    if not ct_eq(sig, hmac_hex(active_secret(), device)) then return nil end
    return device
end

local function connect()
    local red = redis:new()
    red:set_timeout(cfg.timeout)
    local ok, err = red:connect(cfg.host, cfg.port)
    if not ok then return nil, err end
    ok, err = red:select(cfg.db)
    if not ok then
        red:close()
        return nil, err
    end
    local pong, perr = red:ping()
    if not pong then
        red:close()
        return nil, perr
    end
    return red
end

local function validate(d, now)
    local device = d.device_id
    if type(device) ~= "string" or #device < 1 or #device > 64
        or not device:match("^[%w_%-]+$") then
        return "invalid_device_id"
    end

    local zone = d.zone_id
    if type(zone) ~= "string" or #zone < 1 or #zone > 64
        or not zone:match("^[%w_%-]+$") then
        return "invalid_zone_id"
    end

    local ts = tonumber(d.ts)
    if not ts or ts ~= ts then return "invalid_ts" end
    if ts > 1e11 then ts = ts / 1000 end
    if ts > now + 120 then
        return "future_ts"
    end
    if ts < now - cfg.window_sec * 2 then
        return "stale_ts"
    end

    local temp = tonumber(d.temp)
    if not temp or temp ~= temp or temp < -40 or temp > 60 then
        return "invalid_temp"
    end

    local seq = tonumber(d.seq)
    if not seq or seq ~= math.floor(seq) or seq < 0 then return "invalid_seq" end

    local boots = tonumber(d.boots) or 0
    if boots ~= math.floor(boots) or boots < 0 then return "invalid_boots" end

    local event_id = d.event_id
    if type(event_id) ~= "string" or #event_id < 1 or #event_id > 128
        or not event_id:match("^[%w_%.:%-]+$") then
        return "invalid_event_id"
    end

    return nil, {
        device_id = device,
        zone_id = zone,
        ts = ts,
        temp = temp,
        seq = seq,
        boots = boots,
        event_id = event_id,
    }
end

local function compute_stats(samples)
    local n = #samples
    if n == 0 then return 0, 0, 0, 0 end
    local sum = 0
    for i = 1, n do
        sum = sum + tonumber(samples[i])
    end
    local mean = sum / n
    local var = 0
    for i = 1, n do
        local d = tonumber(samples[i]) - mean
        var = var + d * d
    end
    local std = math.sqrt(var / n)
    local minv, maxv = tonumber(samples[1]), tonumber(samples[1])
    for i = 2, n do
        local v = tonumber(samples[i])
        if v < minv then minv = v end
        if v > maxv then maxv = v end
    end
    return mean, std, minv, maxv
end

local function ingest_inner(red, ev)
    local now = ngx.time()

    -- Dedup first: the collector is at-least-once, so the same event id can
    -- legitimately arrive twice.  A duplicate is a successful no-op.
    local evt_key = "zp:evt:" .. ngx.md5(ev.event_id)
    local set_ok, set_err = red:eval(
        "if redis.call('SET', KEYS[1], '1', 'NX', 'EX', ARGV[1]) then return 1 else return 0 end",
        1,
        evt_key,
        tostring(cfg.dedup_ttl)
    )
    if set_ok == false then
        if set_err then return nil, { error = "store_unavailable", detail = set_err } end
        return { status = "duplicate", event_id = ev.event_id }
    end
    if set_ok == 0 then return { status = "duplicate", event_id = ev.event_id } end
    if set_ok ~= 1 then return nil, { error = "store_unavailable", detail = "dedup" } end

    local dev_key = "zp:dev:" .. ev.device_id .. ":last"
    local last_seq = tonumber(red:hget(dev_key, "seq")) or -1
    local last_boots = tonumber(red:hget(dev_key, "boots")) or -1
    if last_boots == ev.boots and ev.seq < last_seq then
        red:del(evt_key)
        return { status = "stale", event_id = ev.event_id, seq = ev.seq }
    end
    if last_boots == ev.boots and ev.seq == last_seq then
        red:del(evt_key)
        return nil, { error = "seq_conflict", event_id = ev.event_id, seq = ev.seq }
    end

    local zkey = "zp:zone:" .. ev.zone_id .. ":samples"
    local trim = red:zremrangebyscore(zkey, "-inf", tostring(now - cfg.window_sec))
    if trim == false then return nil, { error = "store_unavailable", detail = "trim" } end

    local oldest = tostring(now - cfg.window_sec)
    local samples = red:zrevrangebyscore(zkey, tostring(now), oldest, "LIMIT", 0, cfg.max_samples)
    if samples == false then return nil, { error = "store_unavailable", detail = "baseline" } end
    local temps = {}
    for _, s in ipairs(samples) do
        local t = tonumber(s:match("^(%-?[%d%.]+):"))
        if t then temps[#temps + 1] = t end
    end
    local n = #temps
    if n >= cfg.max_samples then
        local excess = red:zremrangebyrank(zkey, 0, n - cfg.max_samples - 1)
        if excess == false then return nil, { error = "store_unavailable", detail = "trim_rank" } end
        n = cfg.max_samples
    end

    local mean, std, minv, maxv = compute_stats(temps)
    local baseline_ready = n >= cfg.min_baseline
    local delta, z = 0, 0
    local fever, clear = false, false

    if baseline_ready then
        delta = ev.temp - mean
        local sigma = std
        if sigma < 0.05 then sigma = 0.5 end -- sensor noise floor
        z = delta / sigma
        fever = delta >= cfg.fever_delta
            and z >= cfg.fever_z
            and ev.temp >= cfg.fever_floor
        clear = (not fever) and delta <= cfg.clear_delta and z <= cfg.clear_z
    end

    local state_key = "zp:zone:" .. ev.zone_id .. ":state"
    local raw = red:get(state_key)
    local st = {}
    if raw then
        local pok, decoded = pcall(cjson.decode, raw)
        if pok and type(decoded) == "table" then st = decoded end
    end
    local state = st.state or "WARMING_UP"
    local fever_streak = tonumber(st.fever_streak) or 0
    local clear_streak = tonumber(st.clear_streak) or 0

    if not baseline_ready then
        fever_streak, clear_streak = 0, 0
        state = "WARMING_UP"
    else
        if fever then
            fever_streak = fever_streak + 1
            clear_streak = 0
        elseif clear then
            clear_streak = clear_streak + 1
            fever_streak = 0
        else
            fever_streak, clear_streak = 0, 0
        end

        if fever_streak >= cfg.min_streak then
            state = "FEVER"
        elseif clear_streak >= cfg.clear_streak then
            state = "NORMAL"
        elseif fever_streak > 0 and (state == "NORMAL" or state == "WARMING_UP") then
            state = "ELEVATED"
        elseif clear_streak > 0 and state == "FEVER" then
            state = "ELEVATED"
        end
    end

    -- Persist the sample and the device cursor after the state decision.
    local added = red:zadd(zkey, tostring(now), string.format("%.2f", ev.temp) .. ":" .. ev.event_id)
    if added == false then return nil, { error = "store_unavailable", detail = "zadd" } end
    red:hset(dev_key, "seq", ev.seq, "boots", ev.boots, "zone", ev.zone_id,
        "temp", string.format("%.2f", ev.temp), "ts", ev.ts)

    local alert, held, retry_after = false, false, 0
    if state == "FEVER" and fever_streak >= cfg.min_streak then
        local alert_key = "zp:zone:" .. ev.zone_id .. ":alert_ts"
        local last_alert = tonumber(red:get(alert_key)) or 0
        if now - last_alert >= cfg.alert_cooldown then
            alert = true
            red:set(alert_key, tostring(now))
            local record = cjson.encode({
                rule = "zone_fever",
                zone = ev.zone_id,
                device = ev.device_id,
                event_id = ev.event_id,
                seq = ev.seq,
                boots = ev.boots,
                temp = r3(ev.temp),
                baseline_mean = r3(mean),
                baseline_std = r3(std),
                baseline_n = n,
                z = r3(z),
                delta = r3(delta),
                state = "FEVER",
                threshold_z = cfg.fever_z,
                threshold_floor = cfg.fever_floor,
                ts = ev.ts,
                ingested_at = now,
            })
            red:lpush("zp:alerts", record)
            red:ltrim("zp:alerts", 0, 199)
        else
            held = true
            retry_after = cfg.alert_cooldown - (now - last_alert)
        end
    elseif state == "NORMAL" and fever_streak == 0 then
        -- no-op; keep the clear streak for the next ambiguous reading
    end

    red:expire(zkey, cfg.window_sec * 2 + 3600)
    red:expire(evt_key, cfg.dedup_ttl)
    red:expire(dev_key, cfg.window_sec * 2 + 3600)
    red:sadd("zp:zones", ev.zone_id)

    local out_state = {
        zone = ev.zone_id,
        device = ev.device_id,
        event_id = ev.event_id,
        seq = ev.seq,
        boots = ev.boots,
        temp = r3(ev.temp),
        baseline_mean = r3(mean),
        baseline_std = r3(std),
        baseline_min = r3(minv),
        baseline_max = r3(maxv),
        baseline_n = n,
        baseline_ready = baseline_ready,
        z = r3(z),
        delta = r3(delta),
        state = state,
        fever_streak = fever_streak,
        clear_streak = clear_streak,
        alert = alert,
        alert_held = held,
        retry_after = retry_after,
        updated = now,
    }
    red:set(state_key, cjson.encode(out_state))

    return {
        status = "accepted",
        state = state,
        zone = ev.zone_id,
        device = ev.device_id,
        temp = r3(ev.temp),
        baseline = {
            mean = r3(mean),
            std = r3(std),
            n = n,
            ready = baseline_ready,
        },
        z = r3(z),
        delta = r3(delta),
        fever_streak = fever_streak,
        clear_streak = clear_streak,
        alert = alert,
        alert_held = held,
        retry_after = retry_after,
        event_id = ev.event_id,
        seq = ev.seq,
        ts = ev.ts,
    }
end

-- Serialize the read-modify-write of zone state.  A single lock object is
-- stateful, so each request gets its own; sharing one across concurrent
-- light threads is unsafe (lua-resty-lock docs).
local function handle_ingest(ev, red)
    local lock = resty_lock:new("zp_gate_locks", { exptime = 5, timeout = 2 })
    if not lock then
        return nil, { error = "lock_unavailable" }
    end
    local got, lerr = lock:lock("zone:" .. ev.zone_id)
    if not got then
        red:del("zp:evt:" .. ngx.md5(ev.event_id))
        return nil, { error = "busy", detail = tostring(lerr) }
    end

    local ok, res, dbg = pcall(ingest_inner, red, ev)
    lock:unlock()

    if not ok then
        red:del("zp:evt:" .. ngx.md5(ev.event_id))
        return nil, { error = "processing_failed", detail = tostring(res) }
    end
    if dbg then
        red:del("zp:evt:" .. ngx.md5(ev.event_id))
        return nil, dbg
    end
    return res
end

local function handle_ingest_request()
    if ngx.req.get_method() ~= "POST" then
        return respond(405, { error = "method_not_allowed" })
    end

    ngx.req.read_body()
    local body = ngx.req.get_body_data()
    if not body or #body == 0 then return respond(400, { error = "empty_body" }) end
    if #body > 65536 then return respond(413, { error = "body_too_large" }) end

    local ok, data = pcall(cjson.decode, body)
    if not ok or type(data) ~= "table" then
        return respond(400, { error = "invalid_json" })
    end

    local device = ngx.ctx.device
    if data.device_id ~= device then
        return respond(401, { error = "device_mismatch" })
    end

    if lim then
        local delay, lerr = lim:incoming("dev:" .. device, true)
        if not delay then
            if lerr == "rejected" then
                ngx.header["Retry-After"] = "1"
                return respond(429, { error = "rate_limited", retry_after = 1 })
            end
            ngx.log(ngx.ERR, "zone_guard limiter: ", tostring(lerr))
            return respond(503, { error = "rate_limiter_unavailable" })
        end
        if delay >= 0.001 then ngx.sleep(delay) end
        ngx.log(ngx.ERR, "limiter key=", "dev:", device, " delay=", tostring(delay), " err=", tostring(lerr))
    end

    local now = ngx.time()
    local verr, ev = validate(data, now)
    if verr then
        if verr == "stale_ts" then
            return respond(200, { status = "stale", reason = verr })
        end
        return respond(400, { error = verr })
    end

    local red, rerr = connect()
    if not red then
        ngx.log(ngx.ERR, "zone_guard redis connect: ", tostring(rerr))
        return respond(503, { error = "store_unavailable" })
    end

    local ok, res, dbg = pcall(handle_ingest, ev, red)
    red:close()
    if not ok then
        ngx.log(ngx.ERR, "zone_guard ingest: pcall false ", tostring(res))
        return respond(503, { error = "processing_failed" })
    end
    ngx.log(ngx.ERR, "zone_guard request: ok=", tostring(ok), " res_type=", type(res), " dbg_type=", type(dbg))
    if dbg then
        if dbg.error == "seq_conflict" then
            return respond(409, dbg)
        end
        return respond(503, dbg)
    end
    return respond(200, res)
end

local function handle_zones()
    local red, err = connect()
    if not red then return respond(503, { error = "store_unavailable", detail = tostring(err) }) end

    local zones = red:smembers("zp:zones")
    red:close()
    if zones == false then return respond(503, { error = "store_unavailable" }) end
    table.sort(zones)

    local out = {}
    local red2, err2 = connect()
    if not red2 then return respond(503, { error = "store_unavailable" }) end
    for i = 1, math.min(#zones, 200) do
        local raw = red2:get("zp:zone:" .. zones[i] .. ":state")
        if raw then
            local pok, decoded = pcall(cjson.decode, raw)
            if pok and type(decoded) == "table" then
                decoded.zone = zones[i]
                out[#out + 1] = decoded
            end
        end
    end
    red2:close()

    return respond(200, { count = #out, zones = out, truncated = #zones > 200 })
end

local function handle_alerts()
    local limit = tonumber(ngx.var.arg_limit or "20")
    if not limit or limit < 1 then limit = 20 end
    if limit > 100 then limit = 100 end

    local red, err = connect()
    if not red then return respond(503, { error = "store_unavailable", detail = tostring(err) }) end
    local items = red:lrange("zp:alerts", 0, limit - 1)
    red:close()
    if items == false then return respond(503, { error = "store_unavailable" }) end

    local out = {}
    for i = 1, #items do
        local pok, decoded = pcall(cjson.decode, items[i])
        if pok and type(decoded) == "table" then
            out[#out + 1] = decoded
        else
            out[#out + 1] = { raw = items[i] }
        end
    end
    return respond(200, { count = #out, alerts = out })
end

function _M.handle()
    ensure_ready()

    local uri = ngx.var.uri
    if uri == "/health" then
        ngx.header["Content-Type"] = "application/json"
        ngx.say(cjson.encode({
            status = "ok",
            service = "zone_guard/1.0",
            ts = ngx.time(),
        }))
        return
    end

    local device = authorized()
    if not device then
        ngx.log(ngx.WARN, "zone_guard auth denied: ", ngx.var.remote_addr, " ", uri)
        return respond(401, { error = "unauthorized" })
    end
    ngx.ctx.device = device

    if uri == "/api/gate/ingest" then
        return handle_ingest_request()
    elseif uri == "/api/gate/zones" then
        return handle_zones()
    elseif uri == "/api/gate/alerts" then
        return handle_alerts()
    end

    return respond(404, { error = "not_found" })
end

return _M