const windowMs = 60_000;
const limit = 10;

function check(request) {
    const windows = ngx.shared.request_windows;
    const key = request.remoteAddress;
    const now = Date.now();
    const timestamps = JSON.parse(windows.get(key) || "[]")
        .filter(timestamp => timestamp > now - windowMs);

    if (timestamps.length >= limit) {
        return "limited";
    }

    timestamps.push(now);
    try {
        if (!windows.set(key, JSON.stringify(timestamps))) {
            return "unavailable";
        }
    } catch (error) {
        request.error("Unable to record request in the rate-limit zone");
        return "unavailable";
    }

    return "allowed";
}

export default { check };
