on run argv
    set address to item 1 of argv
    tell application "Google Chrome"
        activate
        if (count of windows) = 0 then make new window
        set foundTab to false
        repeat with w in windows
            set n to 0
            repeat with t in tabs of w
                set n to n + 1
                if URL of t is address or URL of t starts with (address & "#") then
                    set active tab index of w to n
                    set index of w to 1
                    set foundTab to true
                    exit repeat
                end if
            end repeat
            if foundTab then exit repeat
        end repeat
        if not foundTab then make new tab at end of tabs of front window with properties {URL:address}
    end tell
    -- Chrome restores native pinned tabs. Login only reopens the reader.
    if (count of argv) < 2 then return
    tell application "System Events" to tell process "Google Chrome"
        set frontmost to true
        set tabMenu to missing value
        repeat with itemName in {"标签页", "Tab"}
            if exists menu bar item (contents of itemName) of menu bar 1 then
                click menu bar item (contents of itemName) of menu bar 1
                delay 0.15
                set tabMenu to menu 1 of menu bar item (contents of itemName) of menu bar 1
                exit repeat
            end if
        end repeat
        if tabMenu is missing value then error "Tab menu unavailable"
        repeat with actionName in {"固定标签页", "Pin Tab"}
            if exists menu item (contents of actionName) of tabMenu then
                if enabled of menu item (contents of actionName) of tabMenu then click menu item (contents of actionName) of tabMenu
                return
            end if
        end repeat
        key code 53
    end tell
end run
