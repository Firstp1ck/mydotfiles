# Super + Space launcher

**Super + Space** opens one launcher for applications, fuzzy file/directory
search, web search, math, conversions, clipboard history, repositories, and
quick actions. Press the shortcut again to close it.
The live frontend uses GTK and Wayland layer shell with the existing Wofi CSS
and layer namespace.

Desktop applications marked `Terminal=true` open in `$TERMINAL` (Kitty when
unset). The frontend explicitly selects the terminal because Gio's built-in
fallback ignores `$TERMINAL` and can choose Konsole instead. Wofi's native
`term` setting does not apply to this GTK frontend. Graphical applications
still launch normally; desktop-entry arguments and working directories are
preserved. Reopen the launcher after changes; no session restart is needed.

Terminal-launch regression tests use fake executables without opening windows:

```sh
python3 -B -m unittest discover -s .config/hypr/tests -v
```

The main menu shows seven submenus at the top, followed by all visible desktop
applications in alphabetical order.
Submenus sort by most recently opened, and their order persists across launcher
openings and logins. Conversion and quick-action categories also follow this order. Returning
with Back/Escape does not count as another use.
Typing here hides the submenu entries and fuzzy-filters only applications.
Clear the input to show the submenus again. File matches and calculation
results stay inside their submenus.

Select a submenu with Enter or a click. Results inside it update while you type,
after a short debounce:

- **Find files and directories:** type `report` to see fuzzy suggestions. fzf
  ranks matches, including abbreviations and non-adjacent letters. Directories
  open in Dolphin; files open in their default application.
  With an empty search field, the submenu shows up to 100 recently opened
  files/directories, newest first. It combines launcher history (including opened
  repositories) with existing desktop recent-file history. Duplicate paths are
  merged and deleted paths are hidden. Opening a path moves it to the top, and
  the history persists across logins. Clear the search to return to history.
- **Search the web:** type a question for DuckDuckGo search in the default browser.
- **Calculate:** type `6*10`, `(6+4)/2`, `2^10`, `sqrt(81)`, or `sin(pi/2)`
  to see the result immediately.
- **Clipboard history:** fuzzy-search the text stored by the existing
  `wl-clipboard-history` tracker. Enter copies the selected entry, preserving
  the stored whitespace and line breaks. Previews display plain text. The
  database at `~/.clipboard.sqlite` is opened read-only; the existing tracker
  continues to record new entries. Non-UTF-8 binary entries from this text
  tracker are skipped so they cannot hide the text history.
- **Repositories:** fuzzy-search Git repositories and open the selected project
  in Kitty running `nvim .`, matching the previous repository picker. Discovery
  searches `/` to depth six (override with `REPOS_WOFI_MAX_DEPTH`) with the same
  excluded system/cache directories. Git worktrees are included. Both cached
  results and fresh discovery exclude `.codex`, `.pub-cache`, and `.fzf`.
  Cached results appear immediately while a fresh scan runs when this submenu
  is first opened.
  **Super + Ctrl + Space** has been removed; use this submenu instead.
- **Quick actions:** choose **Screenshots**, **Desktop**, **Audio**, or
  **Session & power**. Screenshots contains region/window/monitor captures with
  Satty; Desktop contains color picking, notifications, and Waybar; Audio contains
  speaker and microphone mute; Session & power contains lock, suspend, hibernate,
  logout, restart, and shutdown. Search the parent menu to find any action across
  all types, or search within a type. Back/Escape returns to the parent menu.
  Screenshots run after the launcher closes. Session actions use the existing
  `power_action.sh` behavior, including its three-second delay.
- **Convert currencies and units:** choose **Currency**, **Weight**, **Length**,
  **Temperature**, **Volume**, **Time**, **Area**, **Speed**, or **Data size**.
  Searching this menu searches all categories, currency names/codes, unit names,
  symbols, and aliases. For example, `franc`, `kg`, `pounds`, or `temperature`.
  Select a matching source to open its category with the source already filled.
  Typing `10 CHF` or `10 kg` here directly shows every supported target, with
  no result-count cap. Typing only an amount shows all available source choices.
  Each category lists every supported source currency/unit. Type a name, symbol,
  or amount (for example `10`) to filter or prepare the source choice, then
  select a row with Enter, Tab, or a click. Selection fills `1 CHF to ` or
  `10 kg to `, and lists every other target in that category with live values.
  Edit the amount freely. Typing a target name or symbol filters the list;
  Tab completes a target, and Enter on a result copies its value.
  For example: **Currency → CHF → EUR**, or **Weight → kg → lb**.
  A source selected without an amount defaults to `1`. Currency codes are case
  insensitive. The date and source of the rate appear below each result.
  If a rate is missing, select its fetch row and press **Enter** or **Tab** to
  download and cache rates in the background. The result then updates in place.
  Unknown codes offer corrections (for example, `CHR` suggests `CHF`).
  You can also type a complete conversion directly in the conversion menu.
  Type `10 kg`, `10 km`, or `32 degF` for suggested unit conversions, or finish
  the conversion directly: `10 kg to lb`, `10 km to miles`, `32 degF to degC`.
- **Up/Down** selects a result, **Tab** completes its file path or conversion,
  **Enter** opens/launches or copies the selected result. **Escape** or **Back**
  returns to the previous menu (a category returns to conversions, then the
  main menu); Escape in the main menu closes it.
  Math copies the value; conversions copy the value with its unit/currency.
  Keyboard navigation keeps the list still until the selection reaches the
  middle of the visible area, then scrolls to keep it near the middle.

The file index searches directories in `search-roots` (your home by default),
including hidden files. Add an absolute directory there to include another disk.
Git metadata, caches, dependencies (`node_modules`, `.venv`), and trash are
skipped. The index refreshes at desktop startup, and on opening the launcher if
it is older than five minutes. Searches show up to 20 fuzzy file matches; type
more letters or path components to narrow them. This searches paths, not file
contents. Labels display plain text, without interpreting filename markup.

Math and units use Qalculate (`qalc`) locally with isolated settings/history.
Incomplete or invalid expressions show a message while typing. Previous results
are cleared as soon as input changes, so Enter cannot activate a stale result.

Currency data comes from the daily [Currency API](https://github.com/fawazahmed0/exchange-api),
with its secondary endpoint and the [ECB feed](https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml)
as fallbacks. All 154 supported fiat currencies are fetched together, including
CHF, EUR, USD, GBP, JPY, CAD, AUD, CNY, INR, KRW, AED, SAR, TWD, VND, RUB, UAH,
PKR, BDT, NGN, EGP, ARS,
CLP, COP, PEN, QAR, KWD, BHD, OMR, MAD, and KZT. Only currencies with an available
rate produce conversion results; missing rates offer a fetch action.
Rate publication dates and cache status stay visible; results display two
decimal places.

At **every Hyprland startup/login**, `wofi_launcher.py --refresh-data` refreshes
all rates and the file index in parallel without opening a window. There is no reboot or session
restart needed to use the launcher. A manual refresh is:

```sh
~/.config/hypr/scripts/wofi_launcher.py --refresh-data
```

Caches live in `$XDG_CACHE_HOME/wofi` (normally `~/.cache/wofi`). Rate refreshes
also run in the background on opening the launcher if the cache is older than
one hour or the cache is incomplete. If the network is unavailable, cached rates
remain usable and are labelled **offline cache** with their original date. The first currency lookup
requires internet access. Typing never makes network requests; Enter/Tab on a
fetch action explicitly retries the download.

Submenu usage is saved in `$XDG_STATE_HOME/wofi/submenu-usage.json` (normally
`~/.local/state/wofi/submenu-usage.json`). No clipboard contents are stored there.
Opened paths are saved alongside it in `path-history.json`. Existing desktop
history is read from `$XDG_DATA_HOME/recently-used.xbel` without modifying it.

Dependencies: Python 3/PyGObject, GTK 3, gtk-layer-shell, `fzf`, `fd` (or
`fdfind`), `qalc`, `dolphin`, `xdg-open`, and `wl-copy`. These are installed on this system.
Clipboard history uses Python's SQLite support. Repositories use Kitty and
Neovim; quick actions reuse the installed Hyprland and Waybar tools/scripts.
