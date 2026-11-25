-- hl.exec_cmd runs its string through `sh -c`, so a path from $HOME or
-- $XDG_CONFIG_HOME that contains a space would split into several words.
local M = {}

--- Quote a value as one POSIX shell word.
-- @param value string or value convertible with tostring
-- @return the value wrapped in single quotes, with embedded quotes escaped
function M.quote(value)
    return "'" .. (tostring(value):gsub("'", [['\'']])) .. "'"
end

return M
