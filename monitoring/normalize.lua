local severities = { DEBUG = 7, INFO = 6, WARNING = 4, ERROR = 3, CRITICAL = 2 }

function normalize(tag, timestamp, record)
    local message = record.MESSAGE
    if type(message) ~= "string" then
        return -1, timestamp, record
    end

    local container_tag = record.CONTAINER_TAG or ""
    local unit = record._SYSTEMD_UNIT
    local identifier = record.SYSLOG_IDENTIFIER
    local component
    if container_tag:sub(1, 14) == "ticketservice/" then
        component = container_tag:sub(15)
    elseif identifier == "ticketservice-backup" or identifier == "ticketservice-load" then
        component = identifier
    elseif container_tag == "" and (unit == "docker.service" or unit == "systemd-journald.service") then
        component = unit
    else
        return -1, timestamp, record
    end

    -- Graylog prints its first-login instructions as a multiline block.
    if component == "ticketservice-logging-graylog-1" and not message:match("^%d%d%d%d%-%d%d%-%d%d") then
        return -1, timestamp, record
    end
    -- Exclude output errors to avoid feeding failed deliveries back into the agent.
    if component == "ticketservice-logging-fluent-bit-1" and not message:find("[input:systemd:", 1, true) then
        return -1, timestamp, record
    end
    local lower = message:lower()
    for _, secret in ipairs({"password", "authorization", "credential", "secret", "passphrase"}) do
        if lower:find(secret, 1, true) then
            return -1, timestamp, record
        end
    end

    local level = message:match('"level": "([A-Z]+)"')
    local output = {
        host = component,
        short_message = message,
        level = severities[level] or tonumber(record.PRIORITY) or 6,
    }
    output.event_type = message:match('"event": "([a-z_]+)"')
    output.client_ip = message:match('"client_ip": "([%x%.:]+)"')
    return 2, timestamp, output
end
