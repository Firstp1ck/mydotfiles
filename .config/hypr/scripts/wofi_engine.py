#!/usr/bin/env python3
"""Search, conversion, clipboard, repository, and desktop-action helpers."""

import ast
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from difflib import get_close_matches
import json
import os
from pathlib import Path
import re
import selectors
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import threading
from urllib.parse import urlencode
from urllib.request import urlopen
import xml.etree.ElementTree as ET


CONFIG = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config")) / "wofi"
RATE_URLS = (
    "https://cdn.jsdelivr.net/npm/@fawazahmed0/currency-api@latest/v1/currencies/eur.json",
    "https://latest.currency-api.pages.dev/v1/currencies/eur.json",
)
ECB_URL = "https://www.ecb.europa.eu/stats/eurofxref/eurofxref-daily.xml"
CACHE = Path(os.environ.get("XDG_CACHE_HOME", Path.home() / ".cache")) / "wofi"
RATE_CACHE = CACHE / "exchange-rates.json"
FILE_INDEX = CACHE / "files.index"
STATE = Path(os.environ.get("XDG_STATE_HOME", Path.home() / ".local/state")) / "wofi"
SUBMENU_USAGE = STATE / "submenu-usage.json"
PATH_HISTORY = STATE / "path-history.json"
DESKTOP_RECENTS = Path(os.environ.get("XDG_DATA_HOME", Path.home() / ".local/share")) / "recently-used.xbel"
CLIPBOARD_DB = Path.home() / ".clipboard.sqlite"
REPO_CACHE = CACHE / "repositories.json"
REPO_EXCLUDES = (".cache", ".claude", ".cargo", ".local", ".codex", ".pub-cache", ".fzf",
                 "proc", "sys", "dev", "run", "tmp", "System_BackUp")
CURRENCY_NAMES = {
    "CHF": "Swiss franc", "EUR": "Euro", "USD": "US dollar", "GBP": "British pound",
    "JPY": "Japanese yen", "CAD": "Canadian dollar", "AUD": "Australian dollar",
    "CNY": "Chinese yuan", "INR": "Indian rupee", "KRW": "South Korean won",
    "AED": "UAE dirham", "SAR": "Saudi riyal", "TWD": "Taiwan dollar",
    "VND": "Vietnamese dong", "RUB": "Russian ruble", "UAH": "Ukrainian hryvnia",
    "PKR": "Pakistani rupee", "BDT": "Bangladeshi taka", "NGN": "Nigerian naira",
    "EGP": "Egyptian pound", "ARS": "Argentine peso", "CLP": "Chilean peso",
    "COP": "Colombian peso", "PEN": "Peruvian sol", "QAR": "Qatari riyal",
    "KWD": "Kuwaiti dinar", "BHD": "Bahraini dinar", "OMR": "Omani rial",
    "MAD": "Moroccan dirham", "KZT": "Kazakhstani tenge", "NZD": "New Zealand dollar",
    "HKD": "Hong Kong dollar", "SGD": "Singapore dollar", "THB": "Thai baht",
    "MYR": "Malaysian ringgit", "IDR": "Indonesian rupiah", "PHP": "Philippine peso",
    "BRL": "Brazilian real", "MXN": "Mexican peso", "ZAR": "South African rand",
    "SEK": "Swedish krona", "NOK": "Norwegian krone", "DKK": "Danish krone",
    "PLN": "Polish zloty", "CZK": "Czech koruna", "HUF": "Hungarian forint",
    "RON": "Romanian leu", "TRY": "Turkish lira", "ISK": "Icelandic krona",
    "ILS": "Israeli shekel", "LKR": "Sri Lankan rupee", "NPR": "Nepalese rupee",
    "DZD": "Algerian dinar", "TND": "Tunisian dinar", "KES": "Kenyan shilling",
    "GHS": "Ghanaian cedi", "TZS": "Tanzanian shilling", "UGX": "Ugandan shilling",
    "AFN": "Afghan Afghani",
    "ALL": "Albanian Lek",
    "AMD": "Armenian Dram",
    "AOA": "Angolan Kwanza",
    "AWG": "Aruban Florin",
    "AZN": "Azerbaijani Manat",
    "BAM": "Bosnia-Herzegovina Convertible Mark",
    "BBD": "Barbadian Dollar",
    "BGN": "Bulgarian Lev",
    "BIF": "Burundian Franc",
    "BMD": "Bermudan Dollar",
    "BND": "Brunei Dollar",
    "BOB": "Bolivian Boliviano",
    "BSD": "Bahamian Dollar",
    "BTN": "Bhutanese Ngultrum",
    "BWP": "Botswanan Pula",
    "BYN": "Belarusian Ruble",
    "BZD": "Belize Dollar",
    "CDF": "Congolese Franc",
    "CRC": "Costa Rican Colón",
    "CUP": "Cuban Peso",
    "CVE": "Cape Verdean Escudo",
    "DJF": "Djiboutian Franc",
    "DOP": "Dominican Peso",
    "ERN": "Eritrean Nakfa",
    "ETB": "Ethiopian Birr",
    "FJD": "Fijian Dollar",
    "FKP": "Falkland Islands Pound",
    "GEL": "Georgian Lari",
    "GIP": "Gibraltar Pound",
    "GMD": "Gambian Dalasi",
    "GNF": "Guinean Franc",
    "GTQ": "Guatemalan Quetzal",
    "GYD": "Guyanaese Dollar",
    "HNL": "Honduran Lempira",
    "HTG": "Haitian Gourde",
    "IQD": "Iraqi Dinar",
    "IRR": "Iranian Rial",
    "JMD": "Jamaican Dollar",
    "JOD": "Jordanian Dinar",
    "KGS": "Kyrgystani Som",
    "KHR": "Cambodian Riel",
    "KMF": "Comorian Franc",
    "KPW": "North Korean Won",
    "KYD": "Cayman Islands Dollar",
    "LAK": "Laotian Kip",
    "LBP": "Lebanese Pound",
    "LRD": "Liberian Dollar",
    "LSL": "Lesotho Loti",
    "LYD": "Libyan Dinar",
    "MDL": "Moldovan Leu",
    "MGA": "Malagasy Ariary",
    "MKD": "Macedonian Denar",
    "MMK": "Myanmar Kyat",
    "MNT": "Mongolian Tugrik",
    "MOP": "Macanese Pataca",
    "MRU": "Mauritanian Ouguiya",
    "MUR": "Mauritian Rupee",
    "MVR": "Maldivian Rufiyaa",
    "MWK": "Malawian Kwacha",
    "MZN": "Mozambican Metical",
    "NAD": "Namibian Dollar",
    "NIO": "Nicaraguan Córdoba",
    "PAB": "Panamanian Balboa",
    "PGK": "Papua New Guinean Kina",
    "PYG": "Paraguayan Guarani",
    "RSD": "Serbian Dinar",
    "RWF": "Rwandan Franc",
    "SBD": "Solomon Islands Dollar",
    "SCR": "Seychellois Rupee",
    "SDG": "Sudanese Pound",
    "SHP": "St. Helena Pound",
    "SLE": "Sierra Leonean Leone",
    "SOS": "Somali Shilling",
    "SRD": "Surinamese Dollar",
    "SSP": "South Sudanese Pound",
    "STN": "São Tomé & Príncipe Dobra",
    "SYP": "Syrian Pound",
    "SZL": "Swazi Lilangeni",
    "TJS": "Tajikistani Somoni",
    "TMT": "Turkmenistani Manat",
    "TOP": "Tongan Paʻanga",
    "TTD": "Trinidad & Tobago Dollar",
    "UYU": "Uruguayan Peso",
    "UZS": "Uzbekistani Som",
    "VES": "Venezuelan Bolívar",
    "VUV": "Vanuatu Vatu",
    "WST": "Samoan Tala",
    "XAF": "Central African CFA Franc",
    "XCD": "East Caribbean Dollar",
    "XCG": "Caribbean guilder",
    "XOF": "West African CFA Franc",
    "XPF": "CFP Franc",
    "YER": "Yemeni Rial",
    "ZMW": "Zambian Kwacha",
    "ZWG": "Zimbabwean Gold",
}
CURRENCIES = set(CURRENCY_NAMES)
POPULAR = ("CHF", "EUR", "USD", "GBP", "JPY", "CAD", "AUD", "CNY", "INR",
           "AED", "SAR", "TWD", "KRW", "VND", "RUB", "SGD")
FUNCTIONS = set("sqrt cbrt abs sin cos tan asin acos atan ln log log10 exp floor ceil round factorial".split())
NUMBER = r"[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?"
CONVERSION = re.compile(rf"^\s*({NUMBER})\s*([A-Za-zµμ°][A-Za-z0-9µμ°/*^ .-]*?)\s+(?:to|in|->)\s+([A-Za-zµμ°][A-Za-z0-9µμ°/*^ .-]*?)\s*$", re.IGNORECASE)


def qalc(expression):
    if not shutil.which("qalc"):
        raise ValueError("Math and unit conversions require qalc (Qalculate)")
    # Isolate settings/history and user definitions from the desktop calculator.
    with tempfile.TemporaryDirectory(prefix="wofi-qalc-") as config:
        env = {**os.environ, "LC_ALL": "C.UTF-8", "HOME": config,
               "XDG_CONFIG_HOME": config, "XDG_DATA_HOME": config,
               "XDG_CACHE_HOME": config}
        args = ["qalc", "--defaults", "--nocurrencies", "--nodatasets",
                "--color=never", "--time", "1500"]
        for setting in ("precision 12", "approximation approximate",
                        "update exchange rates 0", "save config no",
                        "save definitions no"):
            args += ["--set", setting]
        response = subprocess.run([*args, "--", expression], input="", text=True,
                                  capture_output=True, timeout=3, env=env)
    lines = response.stdout.strip().splitlines()
    if (response.returncode or response.stderr.strip() or not lines
            or len(response.stdout) > 4096
            or any(re.match(r"(?:warning|error):", line, re.IGNORECASE) for line in lines)):
        raise ValueError("Could not calculate this expression; check the syntax and units")
    parts = re.split(r"\s[=≈]\s", lines[-1])
    if len(parts) < 2:
        raise ValueError("No calculation result returned")
    return parts[-1]


def arithmetic(expression):
    if len(expression) > 256:
        raise ValueError("Calculation is too long")
    # Validate the expression, then let Qalculate compute it. Never use eval or
    # pass expressions to a shell. Only arithmetic and named math functions pass.
    validation = expression.replace("^", "**").replace("π", "pi")
    validation = re.sub(r"(?<=[\d)])%(?=\s*(?:$|[+*/)-]))", "/100", validation)
    try:
        tree = ast.parse(validation, mode="eval")
    except SyntaxError as error:
        raise ValueError("Invalid arithmetic expression") from error
    nodes = list(ast.walk(tree))
    allowed = (ast.Expression, ast.BinOp, ast.UnaryOp, ast.Constant, ast.Name,
               ast.Load, ast.Call, ast.Add, ast.Sub, ast.Mult, ast.Div,
               ast.FloorDiv, ast.Mod, ast.Pow, ast.UAdd, ast.USub)
    if len(nodes) > 100 or any(not isinstance(node, allowed) for node in nodes):
        raise ValueError("Unsupported arithmetic expression")
    for node in nodes:
        if isinstance(node, ast.Constant) and (type(node.value) not in (int, float)
                                              or not abs(node.value) < 1e100):
            raise ValueError("Only finite numbers below 1e100 are supported")
        if isinstance(node, ast.Name) and node.id not in FUNCTIONS | {"pi", "e", "tau"}:
            raise ValueError(f"Unknown math function or constant: {node.id}")
        if isinstance(node, ast.Call) and (not isinstance(node.func, ast.Name)
                                          or node.func.id not in FUNCTIONS or node.keywords):
            raise ValueError("Unsupported math function")
    return qalc(re.sub(r"\btau\b", "(2*pi)", expression))


def validate_rates(data):
    if not isinstance(data, dict) or not isinstance(data.get("rates"), dict):
        raise ValueError("Invalid exchange-rate data")
    if date.fromisoformat(data["date"]) > date.today():
        raise ValueError("Exchange-rate date is in the future")
    rates = {code: Decimal(value) for code, value in data["rates"].items()}
    if rates.get("EUR") != 1 or "CHF" not in rates:
        raise ValueError("Incomplete exchange-rate data")
    if any(not re.fullmatch(r"[A-Z]{3}", code) or not value.is_finite() or value <= 0
           for code, value in rates.items()):
        raise ValueError("Invalid exchange-rate data")
    return rates


def read_rate_cache():
    try:
        data = json.loads(RATE_CACHE.read_text())
        validate_rates(data)
        return data
    except (OSError, ValueError, KeyError, TypeError, InvalidOperation):
        return None


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", dir=path.parent, delete=False) as output:
        temporary = Path(output.name)
        try:
            json.dump(data, output)
        except Exception:
            temporary.unlink(missing_ok=True)
            raise
    try:
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def exchange_rates(*, force=False):
    cached = read_rate_cache()
    if (cached and CURRENCIES.issubset(cached["rates"]) and not force
            and 0 <= time.time() - float(cached.get("fetched_at", 0)) < 3600):
        return cached, "cached"
    data = None
    for url in RATE_URLS:
        try:
            with urlopen(url, timeout=5) as response:
                raw = json.loads(response.read(65536), parse_float=str)
            data = {"date": raw["date"], "fetched_at": time.time(), "source": "Currency API",
                    "rates": {code.upper(): str(value) for code, value in raw["eur"].items()
                              if code.upper() in CURRENCIES}}
            validate_rates(data)
            break
        except (OSError, ValueError, KeyError, TypeError, InvalidOperation):
            data = None
    if data is None and cached:
        return cached, "offline cache"
    if data is None:
        try:
            with urlopen(ECB_URL, timeout=5) as response:
                document = ET.fromstring(response.read(65536))
            observation = next(cube for cube in document.iter() if "time" in cube.attrib)
            data = {"date": observation.attrib["time"], "fetched_at": time.time(), "source": "ECB",
                    "rates": {"EUR": "1", **{cube.attrib["currency"]: cube.attrib["rate"]
                               for cube in observation if "currency" in cube.attrib}}}
            validate_rates(data)
        except (OSError, ValueError, KeyError, TypeError, StopIteration, ET.ParseError, InvalidOperation) as error:
            raise ValueError("Exchange rates unavailable; connect to the internet to refresh") from error
    write_json(RATE_CACHE, data)
    return data, ""


def currency_conversion(amount, base, quote, *, data=None, cache_status=""):
    value = Decimal(amount)
    if not value.is_finite() or abs(value) >= Decimal("1e20"):
        raise ValueError("Currency amount must be finite and below 1e20")
    if base == quote:
        return f"{value:.2f} {quote}", "Currency conversion (same currency)"
    if data is None:
        raise ValueError("Exchange rates are loading; try again in a moment")
    rates = validate_rates(data)
    if base not in rates or quote not in rates:
        raise ValueError(f"No cached rate for {base} to {quote}")
    converted = value * rates[quote] / rates[base]
    detail = f"{amount} {base} → {quote} | {data.get('source', 'ECB')} {data['date']}"
    if cache_status:
        detail += f" | {cache_status}"
    return f"{converted:.2f} {quote}", detail


def calculation(query, *, explicit=False, rates=None, cache_status=""):
    expression = query.strip()
    conversion = CONVERSION.fullmatch(expression)
    if conversion:
        amount, source, target = conversion.groups()
        base, quote = source.upper(), target.upper()
        if base in CURRENCIES or quote in CURRENCIES:
            if base not in CURRENCIES or quote not in CURRENCIES:
                # A partly typed target (e.g. "10 CHF to E") is a request for
                # suggestions, not an invalid currency conversion.
                if ((base in CURRENCIES or any(code.startswith(base) for code in CURRENCIES))
                        and (quote in CURRENCIES or any(code.startswith(quote) for code in CURRENCIES))):
                    return None
            result, detail = currency_conversion(amount, base, quote, data=rates, cache_status=cache_status)
        else:
            aliases = {"degc": "°C", "degf": "°F", "celsius": "°C", "fahrenheit": "°F"}
            source = aliases.get(source.lower(), source)
            target = aliases.get(target.lower(), target)
            ratio = qalc(f"(1 {source}) / (1 {target})")
            if not re.fullmatch(NUMBER, ratio):
                raise ValueError("Unknown or incompatible conversion units")
            result = qalc(f"{amount} {source} to -{target}")
            detail = f"{query} | Unit conversion"
        return result, detail
    math_like = (re.fullmatch(r"[\d\s.eEπ+*/^%(),-]+", expression)
                 or re.match(r"(?:" + "|".join(FUNCTIONS) + r")\s*\(", expression)
                 or re.match(r"(?:pi|tau|e|π)(?:\s*[+*/^%-]|$)", expression))
    if explicit or math_like:
        return arithmetic(expression), "Calculation"
    return None




def notify(message):
    print(f"wofi_launcher: {message}", file=sys.stderr)
    if shutil.which("notify-send"):
        subprocess.run(["notify-send", "Launcher", message], check=False)


def web_search(query):
    subprocess.Popen(["xdg-open", "https://duckduckgo.com/?" + urlencode({"q": query})])


def search_roots():
    config = CONFIG / "search-roots"
    if not config.exists():
        return [str(Path.home())]
    roots = []
    for line in config.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        root = Path(os.path.expandvars(os.path.expanduser(line)))
        if not root.is_absolute() or not root.is_dir():
            raise ValueError(f"Invalid search root: {line}")
        roots.append(str(root))
    if not roots:
        raise ValueError("No directories configured in wofi/search-roots")
    return roots


def refresh_file_index():
    import fcntl
    CACHE.mkdir(parents=True, exist_ok=True)
    with (CACHE / "files.lock").open("w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return False
        fd = shutil.which("fd") or shutil.which("fdfind")
        if not fd:
            raise ValueError("File indexing requires fd or fdfind")
        roots = search_roots()
        args = [fd, "--hidden", "--no-ignore", "--absolute-path", "--color", "never",
                "--print0", "--type", "f", "--type", "d", "--type", "l",
                "--exclude", ".git", "--exclude", ".cache", "--exclude", "node_modules",
                "--exclude", ".venv", "--exclude", "Trash", "--", ".", *roots]
        with tempfile.NamedTemporaryFile(dir=CACHE, delete=False) as output:
            temporary = Path(output.name)
            try:
                subprocess.run(args, stdout=output, stderr=subprocess.PIPE, check=True, timeout=90)
                output.flush()
                temporary.replace(FILE_INDEX)
                write_json(CACHE / "files-roots.json", roots)
            finally:
                temporary.unlink(missing_ok=True)
    return True


def index_is_current():
    try:
        return FILE_INDEX.exists() and json.loads((CACHE / "files-roots.json").read_text()) == search_roots()
    except (OSError, ValueError):
        return False


def fuzzy_matches(query, *, path=None, values=None, limit=20, cancelled=None):
    """Use fzf's actual ranking; stop obsolete searches and bound output/memory."""
    if not shutil.which("fzf"):
        raise ValueError("Fuzzy suggestions require fzf")
    cancelled = cancelled or threading.Event()
    args = ["fzf", "--read0", "--print0", "--no-color", "--filter", query]
    if path is not None:
        args += ["--scheme=path"]
    else:
        args += ["--delimiter=\\t", "--nth=1"]
    env = {**os.environ, "FZF_DEFAULT_OPTS": "", "FZF_DEFAULT_OPTS_FILE": ""}
    input_file = path.open("rb") if path is not None else subprocess.PIPE
    process = subprocess.Popen(args, stdin=input_file, stdout=subprocess.PIPE,
                               stderr=subprocess.DEVNULL, env=env)
    try:
        output_limit = 262144
        if values is not None:
            payload = b"\0".join(os.fsencode(value) for value in values) + b"\0"
            output_limit = max(output_limit, len(payload))
            process.stdin.write(payload)
            process.stdin.close()
        buffer = bytearray()
        deadline = time.monotonic() + 3
        with selectors.DefaultSelector() as selector:
            selector.register(process.stdout, selectors.EVENT_READ)
            while time.monotonic() < deadline and not cancelled.is_set():
                if not selector.select(0.04):
                    continue
                chunk = os.read(process.stdout.fileno(), 16384)
                if not chunk:
                    break
                buffer.extend(chunk)
                if buffer.count(0) >= limit or len(buffer) >= output_limit:
                    break
        complete = bytes(buffer).rsplit(b"\0", 1)[0] if b"\0" in buffer else b""
        return [os.fsdecode(item) for item in complete.split(b"\0")[:limit] if item]
    finally:
        if process.poll() is None:
            process.terminate()
        process.wait(timeout=1)
        process.stdout.close()
        if path is not None:
            input_file.close()


def file_results(query, cancelled=None):
    if not query.strip() or not index_is_current():
        return []
    return fuzzy_matches(query, path=FILE_INDEX, cancelled=cancelled)


UNIT_TARGETS = {
    "km": ("m", "mi", "ft"), "m": ("cm", "km", "ft"), "cm": ("m", "in"),
    "mm": ("cm", "in"), "mi": ("km", "m"), "ft": ("m", "cm"),
    "kg": ("lb", "g"), "g": ("kg", "oz"), "lb": ("kg", "g"), "oz": ("g", "kg"),
    "h": ("min", "s"), "min": ("s", "h"), "s": ("min", "h"),
    "l": ("ml", "gal"), "ml": ("l",), "degc": ("degF", "K"),
    "degf": ("degC", "K"), "°c": ("°F", "K"), "°f": ("°C", "K"),
    "mb": ("GB", "MiB"), "gb": ("MB", "GiB"), "mib": ("MB", "GiB"),
}
PARTIAL_CONVERSION = re.compile(rf"^({NUMBER})\s+([A-Za-zµμ°]*)(?:\s+(?:to|in|->)\s*([A-Za-zµμ°]*))?$", re.IGNORECASE)


@dataclass(frozen=True)
class Suggestion:
    kind: str
    title: str
    detail: str = ""
    value: str = ""
    completion: str = ""


CONVERSION_CATEGORIES = {
    "currency": ("Currency", tuple((code, CURRENCY_NAMES[code]) for code in
                                  (*POPULAR, *sorted(CURRENCIES - set(POPULAR))))),
    "weight": ("Weight", (("kg", "Kilogram"), ("g", "Gram"), ("mg", "Milligram"),
                          ("t", "Metric tonne"), ("lb", "Pound"), ("oz", "Ounce"),
                          ("stone", "Stone"), ("carat", "Carat"), ("ug", "Microgram"))),
    "length": ("Length", (("m", "Metre"), ("km", "Kilometre"), ("cm", "Centimetre"),
                          ("mm", "Millimetre"), ("um", "Micrometre"), ("nm", "Nanometre"),
                          ("mi", "Mile"), ("yd", "Yard"), ("ft", "Foot"), ("in", "Inch"),
                          ("nmi", "Nautical mile"))),
    "temperature": ("Temperature", (("degC", "Celsius"), ("degF", "Fahrenheit"), ("K", "Kelvin"))),
    "volume": ("Volume", (("L", "Litre"), ("mL", "Millilitre"), ("cL", "Centilitre"),
                          ("m^3", "Cubic metre"), ("cm^3", "Cubic centimetre"),
                          ("gal", "US gallon"), ("qt", "US quart"), ("pt", "US pint"),
                          ("floz", "US fluid ounce"), ("tsp", "US teaspoon"), ("tbsp", "US tablespoon"))),
    "time": ("Time", (("s", "Second"), ("ms", "Millisecond"), ("us", "Microsecond"),
                      ("min", "Minute"), ("h", "Hour"), ("day", "Day"), ("week", "Week"))),
    "area": ("Area", (("m^2", "Square metre"), ("km^2", "Square kilometre"),
                      ("cm^2", "Square centimetre"), ("mm^2", "Square millimetre"),
                      ("ha", "Hectare"), ("acre", "Acre"), ("ft^2", "Square foot"),
                      ("yd^2", "Square yard"), ("mi^2", "Square mile"))),
    "speed": ("Speed", (("m/s", "Metres per second"), ("km/h", "Kilometres per hour"),
                        ("mi/h", "Miles per hour"), ("ft/s", "Feet per second"), ("knot", "Knot"))),
    "data": ("Data size", (("bit", "Bit"), ("B", "Byte"), ("kB", "Kilobyte"),
                          ("MB", "Megabyte"), ("GB", "Gigabyte"), ("TB", "Terabyte"),
                          ("KiB", "Kibibyte"), ("MiB", "Mebibyte"), ("GiB", "Gibibyte"), ("TiB", "Tebibyte"))),
}
UNIT_ALIASES = {"lbs": "lb", "pounds": "lb", "feet": "ft", "inches": "in",
                "miles": "mi", "meters": "m", "meter": "m", "kilometers": "km",
                "liters": "L", "liter": "L", "litres": "L", "celsius": "degC",
                "fahrenheit": "degF", "°c": "degC", "°f": "degF", "mph": "mi/h",
                "kph": "km/h", "tonne": "t", "tonnes": "t", "µg": "ug", "µm": "um"}
CONVERSION_SYMBOLS = {"degC": "°C", "degF": "°F", "qt": "liq_qt", "pt": "liq_pt",
                      "tsp": "US_teaspoon", "tbsp": "US_tablespoon"}


def conversion_categories(query="", cancelled=None):
    rows = [Suggestion("submenu", title, ", ".join(code for code, _ in units[:6]) + (" …" if len(units) > 6 else ""),
                       value=f"convert:{key}") for key, (title, units) in CONVERSION_CATEGORIES.items()]
    return filter_suggestions(recent_submenus(rows), query, cancelled)


def filter_suggestions(rows, query, cancelled=None, search_texts=None):
    if not query.strip():
        return rows
    keys = [f"{search_texts[index] if search_texts is not None else row.title}\t{index}"
            for index, row in enumerate(rows)]
    return [rows[int(line.rsplit("\t", 1)[1])] for line in
            fuzzy_matches(query, values=keys, limit=len(keys), cancelled=cancelled)] if keys else []


def timestamp_history(path):
    try:
        data = json.loads(path.read_text())
        return {key: value for key, value in data.items() if isinstance(key, str)
                and type(value) is int and value >= 0}
    except (OSError, ValueError, AttributeError):
        return {}


def submenu_usage():
    return timestamp_history(SUBMENU_USAGE)


def record_path_use(path):
    history = timestamp_history(PATH_HISTORY)
    history[str(Path(path).absolute())] = time.time_ns()
    history = dict(sorted(history.items(), key=lambda item: item[1], reverse=True)[:100])
    write_json(PATH_HISTORY, history)


def recent_paths():
    history = timestamp_history(PATH_HISTORY)
    try:
        document = ET.parse(DESKTOP_RECENTS)
        for bookmark in document.getroot().findall("bookmark"):
            try:
                path = str(Path.from_uri(bookmark.attrib["href"]))
                stamp = next(bookmark.attrib[key] for key in ("visited", "modified", "added") if bookmark.attrib.get(key))
                used_at = int(datetime.fromisoformat(stamp).timestamp() * 1_000_000_000)
                history[path] = max(history.get(path, 0), used_at)
            except (KeyError, ValueError, StopIteration, OverflowError):
                continue
    except (OSError, ET.ParseError):
        pass
    return [path for path, _ in sorted(history.items(), key=lambda item: item[1], reverse=True)
            if Path(path).is_absolute() and Path(path).exists()][:100]


def path_suggestion(path):
    directory = Path(path).is_dir()
    return Suggestion("path", ("Directory: " if directory else "File: ") + Path(path.rstrip("/")).name,
                      path, path, path)


def recent_submenus(rows):
    usage = submenu_usage()
    return sorted(rows, key=lambda row: usage.get(row.value, 0), reverse=True)


def record_submenu_use(mode):
    usage = submenu_usage()
    usage[mode] = time.time_ns()
    if mode.startswith("convert:"):
        usage["conversions"] = usage[mode]
    elif mode.startswith("quick:"):
        usage["quick-actions"] = usage[mode]
    write_json(SUBMENU_USAGE, usage)


def clipboard_connection():
    if not CLIPBOARD_DB.is_file():
        raise ValueError("Clipboard history is empty; copy some text first")
    return sqlite3.connect(CLIPBOARD_DB.resolve().as_uri() + "?mode=ro", uri=True, timeout=0.5)


def clipboard_suggestions(query, cancelled=None):
    database = None
    try:
        with clipboard_connection() as database:
            # The existing text tracker can also insert non-UTF-8 image data.
            # Read bytes so one such record cannot hide the entire history.
            entries = database.execute("SELECT MAX(id), CAST(contents AS BLOB) FROM c GROUP BY contents ORDER BY MAX(id) DESC").fetchall()
    except (ValueError, sqlite3.Error) as error:
        return [Suggestion("message", "Clipboard history unavailable", str(error))]
    finally:
        if database is not None:
            database.close()
    rows, search_texts = [], []
    for identifier, contents in entries:
        if not contents:
            continue
        try:
            contents = contents.decode("utf-8")
        except UnicodeDecodeError:
            continue
        preview = " ".join(contents.split()).replace("\0", " ")
        rows.append(Suggestion("clipboard", preview[:180] or "Whitespace", value=str(identifier)))
        search_texts.append(preview.replace("\0", " "))
    return filter_suggestions(rows, query, cancelled, search_texts) or [Suggestion("message", "No matching clipboard entries")]


def clipboard_text(identifier):
    database = clipboard_connection()
    try:
        row = database.execute("SELECT CAST(contents AS BLOB) FROM c WHERE id = ?", (int(identifier),)).fetchone()
        if row is None:
            raise ValueError("This clipboard entry has expired; search again")
        try:
            return row[0].decode("utf-8")
        except (UnicodeDecodeError, AttributeError) as error:
            raise ValueError("This is not a text clipboard entry") from error
    finally:
        database.close()


def repository_path_allowed(path):
    return isinstance(path, str) and Path(path).is_absolute() and not set(Path(path).parts).intersection(REPO_EXCLUDES)


def cached_repositories():
    try:
        data = json.loads(REPO_CACHE.read_text())
        if not isinstance(data, dict) or not isinstance(data.get("paths"), list):
            return []
        return [path for path in data["paths"] if repository_path_allowed(path)]
    except (OSError, ValueError):
        return []


def discover_repositories(cancelled):
    """Match the existing repo picker's roots/depth and include Git worktrees."""
    executable = shutil.which("fd") or shutil.which("fdfind")
    if not executable:
        raise ValueError("Repository search requires fd")
    depth = max(1, int(os.environ.get("REPOS_WOFI_MAX_DEPTH", "6")))
    args = [executable, "--hidden", "--no-ignore", "--absolute-path", "--type", "d", "--type", "f",
            "--max-depth", str(depth), "--prune", "--print0"]
    for exclusion in REPO_EXCLUDES:
        args += ["--exclude", exclusion]
    process = subprocess.Popen(args + [r"^\.git$", "/"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    output = bytearray()
    try:
        deadline = time.monotonic() + 60
        with selectors.DefaultSelector() as selector:
            selector.register(process.stdout, selectors.EVENT_READ)
            while not cancelled.is_set():
                if time.monotonic() >= deadline:
                    raise ValueError("Repository scan timed out; cached repositories remain available")
                if not selector.select(0.05):
                    continue
                chunk = os.read(process.stdout.fileno(), 65536)
                if not chunk:
                    break
                output.extend(chunk)
        if cancelled.is_set():
            return None
        if process.wait(timeout=1) != 0:
            raise ValueError("Repository scan failed; cached repositories remain available")
        paths = sorted({str(Path(os.fsdecode(path)).parent) for path in bytes(output).split(b"\0") if path})
        paths = [path for path in paths if repository_path_allowed(path)]
        write_json(REPO_CACHE, {"paths": paths, "fetched_at": time.time(), "max_depth": depth})
        return paths
    finally:
        if process.poll() is None:
            process.terminate()
        process.wait(timeout=1)
        process.stdout.close()


def repository_suggestions(paths, query, cancelled=None):
    rows = []
    for path in paths:
        label = re.split(r"/github/", path, maxsplit=1, flags=re.IGNORECASE)
        name = label[1] if len(label) > 1 else os.path.relpath(path, Path.home()) if path.startswith(str(Path.home()) + "/") else path
        rows.append(Suggestion("repo", name, path, path))
    return filter_suggestions(rows, query, cancelled, [f"{row.title} {row.value}" for row in rows])


QUICK_ACTIONS = {
    "screenshot-region": ("Screenshot region", "Select an area and annotate with Satty"),
    "screenshot-window": ("Screenshot active window", "Capture and annotate with Satty"),
    "screenshot-output": ("Screenshot monitor", "Capture the current monitor and annotate with Satty"),
    "color-picker": ("Pick screen color", "Copy the selected color as hex"),
    "notifications": ("Toggle notifications", "Open or close the notification center"),
    "waybar": ("Toggle Waybar", "Show or hide the status bar"),
    "mute-output": ("Mute/unmute speakers", "Toggle audio output"),
    "mute-microphone": ("Mute/unmute microphone", "Toggle audio input"),
    "lock": ("Lock screen", "Lock the current session"),
    "suspend": ("Suspend", "Put the system to sleep"),
    "hibernate": ("Hibernate", "Save the session to disk and power down"),
    "logout": ("Log out", "End the current session"),
    "reboot": ("Restart", "Reboot the computer"),
    "shutdown": ("Shut down", "Power off the computer"),
}


QUICK_ACTION_CATEGORIES = {
    "screenshots": ("Screenshots", ("screenshot-region", "screenshot-window", "screenshot-output")),
    "desktop": ("Desktop", ("color-picker", "notifications", "waybar")),
    "audio": ("Audio", ("mute-output", "mute-microphone")),
    "session": ("Session & power", ("lock", "suspend", "hibernate", "logout", "reboot", "shutdown")),
}


def quick_action_suggestions(query, cancelled=None, category=None):
    if category is not None:
        title, actions = QUICK_ACTION_CATEGORIES[category]
        rows = [Suggestion("action", QUICK_ACTIONS[action][0], QUICK_ACTIONS[action][1], action) for action in actions]
        return filter_suggestions(rows, query, cancelled,
                                  [f"{row.title} {row.detail} {row.value} {title}" for row in rows])
    menus = recent_submenus([Suggestion("submenu", title, value=f"quick:{key}")
                             for key, (title, _) in QUICK_ACTION_CATEGORIES.items()])
    if not query:
        return menus
    rows = list(menus)
    search_texts = [row.title for row in rows]
    for title, actions in QUICK_ACTION_CATEGORIES.values():
        for action in actions:
            name, detail = QUICK_ACTIONS[action]
            rows.append(Suggestion("action", name, detail, action))
            search_texts.append(f"{name} {detail} {action} {title}")
    return filter_suggestions(rows, query, cancelled, search_texts)


def run_quick_action(action):
    if action not in QUICK_ACTIONS:
        raise ValueError("Unknown quick action")
    # Let the launcher release focus before capturing the original window.
    time.sleep(0.2)
    if action.startswith("screenshot-"):
        capture = subprocess.Popen(["hyprshot", "--mode", action.split("-", 1)[1], "--raw"], stdout=subprocess.PIPE)
        try:
            subprocess.Popen(["satty", "--filename", "-"], stdin=capture.stdout)
        finally:
            capture.stdout.close()
        return
    commands = {
        "color-picker": ["hyprpicker", "--autocopy", "--format", "hex"],
        "notifications": ["swaync-client", "-t", "-sw"],
        "waybar": [str(CONFIG.parent / "hypr/scripts/toggle_waybar.sh")],
        "mute-output": ["wpctl", "set-mute", "@DEFAULT_AUDIO_SINK@", "toggle"],
        "mute-microphone": ["wpctl", "set-mute", "@DEFAULT_AUDIO_SOURCE@", "toggle"],
    }
    command = commands.get(action, [str(CONFIG.parent / "waybar/scripts/power_action.sh"), action])
    subprocess.Popen(command)


def category_unit(category, value):
    value = UNIT_ALIASES.get(value.casefold(), value)
    return next((code for code, name in CONVERSION_CATEGORIES[category][1] if value.casefold() in
                 (code.casefold(), name.casefold(), (name + "s").casefold())), None)


def conversion_menu_suggestions(query, rates, status, cancelled):
    """Search every category and source, or all targets for an entered source."""
    if not query:
        return conversion_categories()
    numeric = re.fullmatch(rf"({NUMBER})\s*(.*)", query)
    amount, remainder = numeric.groups() if numeric else ("1", query)
    parts = re.split(r"\s+(?:to|in|->)(?:\s+|$)", remainder, maxsplit=1, flags=re.IGNORECASE)
    source_query = parts[0].strip()
    if numeric or len(parts) > 1:
        for category in CONVERSION_CATEGORIES:
            if category_unit(category, source_query):
                return category_suggestions(category, query, rates, status, cancelled)
        if CONVERSION.fullmatch(query):
            # Preserve typo corrections and Qalculate's additional unit syntax.
            return None
    rows = [Suggestion(row.kind, row.title, row.detail, row.value, f"{amount} " if numeric else "")
            for row in conversion_categories()]
    search_texts = [row.title for row in rows]
    for category, (title, units) in CONVERSION_CATEGORIES.items():
        for code, name in units:
            rows.append(Suggestion("source", f"{code} — {name}", title,
                                   value=f"convert:{category}", completion=f"{amount} {code} to "))
            aliases = " ".join(alias for alias, canonical in UNIT_ALIASES.items() if canonical == code)
            search_texts.append(f"{code} {name} {name}s {title} {aliases}")
    return filter_suggestions(rows, source_query, cancelled, search_texts)


def category_suggestions(category, query, rates, status, cancelled):
    """Choose a source, then show every compatible target in the category."""
    _, units = CONVERSION_CATEGORIES[category]
    text = query.strip()
    numeric = re.fullmatch(rf"({NUMBER})\s*(.*)", text)
    amount, remainder = numeric.groups() if numeric else ("1", text)
    parts = re.split(r"\s+(?:to|in|->)(?:\s+|$)", remainder or "", maxsplit=1, flags=re.IGNORECASE)
    source_query, target_query = parts[0].strip(), parts[1].strip() if len(parts) > 1 else ""

    source = category_unit(category, source_query) if source_query else None
    if not source:
        choices = [Suggestion("complete", f"{code} — {name}", "Choose the source; edit the amount in the input",
                              completion=f"{amount} {code} to ") for code, name in units]
        return filter_suggestions(choices, source_query, cancelled)
    target = category_unit(category, target_query) if target_query else None
    targets = [(code, name) for code, name in units if code != source or target == source]
    if target:
        targets = [(code, name) for code, name in targets if code == target]
    elif target_query:
        choices = filter_suggestions([Suggestion("target", f"{code} — {name}", value=code)
                                      for code, name in targets], target_query, cancelled)
        selected = {row.value for row in choices}
        targets = [(code, name) for code, name in targets if code in selected]
    rows = []
    for target, name in targets:
        if cancelled.is_set():
            break
        completion = f"{amount} {source} to {target}"
        if category == "currency" and source != target and (not rates or source not in rates["rates"] or target not in rates["rates"]):
            rows.append(Suggestion("refresh", completion, f"{name} · Enter or Tab fetches currency rates", completion=completion))
            continue
        try:
            if category == "currency":
                value, detail = currency_conversion(amount, source, target, data=rates, cache_status=status)
            else:
                # Use unambiguous names: degF, qt and pt otherwise collide
                # with degrees × farads, quecto-tonnes and typographic points.
                value = qalc(f"{amount} {CONVERSION_SYMBOLS.get(source, source)} to -{CONVERSION_SYMBOLS.get(target, target)}")
                detail = f"{completion} | {name}"
            rows.append(Suggestion("copy", f"{target} — {name}: {value}", detail, value, completion))
        except (ValueError, InvalidOperation, subprocess.SubprocessError) as error:
            rows.append(Suggestion("message", f"Cannot convert to {target}", str(error)))
    return rows


def conversion_suggestions(query, rates, status, cancelled):
    match = PARTIAL_CONVERSION.fullmatch(query.strip())
    if not match:
        return []
    amount, source, target_prefix = match.groups()
    result = []
    code = source.upper()
    if code in CURRENCIES:
        targets = [target for target in POPULAR if target != code]
        targets += [target for target in sorted(CURRENCIES) if target not in targets and target != code]
        targets = [target for target in targets if not target_prefix or target.startswith(target_prefix.upper())]
        for target in targets:
            if cancelled.is_set():
                break
            completion = f"{amount} {code} to {target}"
            if rates and target in rates["rates"] and code in rates["rates"]:
                value, detail = currency_conversion(amount, code, target, data=rates, cache_status=status)
                result.append(Suggestion("copy", f"{amount} {code} → {value}", detail, value, completion))
            else:
                result.append(Suggestion("refresh", completion, "Rate not cached · Enter or Tab fetches currency rates",
                                         completion=completion))
    elif source.lower() in UNIT_TARGETS:
        for target in UNIT_TARGETS[source.lower()]:
            if cancelled.is_set():
                break
            if target_prefix and not target.lower().startswith(target_prefix.lower()):
                continue
            completion = f"{amount} {source} to {target}"
            value, detail = calculation(completion)
            result.append(Suggestion("copy", f"{amount} {source} → {value}", detail, value, completion))
    else:
        for code in POPULAR:
            if code.startswith(source.upper()):
                targets = [target for target in POPULAR if target != code
                           and (not target_prefix or target.startswith(target_prefix.upper()))]
                if not targets:
                    continue
                completion = f"{amount} {code} to {targets[0]}"
                result.append(Suggestion("complete", completion, CURRENCY_NAMES[code], completion=completion))
    return result


class SearchEngine:
    def __init__(self, applications=()):
        # Tuple entries: desktop id, display name, description. Gio stays in the UI.
        self.applications = list(applications)
        self.catalog = [Suggestion("app", name, description, app_id, name)
                        for app_id, name, description in sorted(self.applications, key=lambda row: row[1].casefold())]
        self.rates = read_rate_cache()
        self.rate_status = "cached"
        self.repositories = cached_repositories()
        self.repos_loading = False
        self.repo_error = ""

    def refresh_rates(self, force=False):
        self.rates, self.rate_status = exchange_rates(force=force)

    def suggestions(self, query, cancelled=None, mode="main"):
        cancelled = cancelled or threading.Event()
        if cancelled.is_set():
            return []
        text = query.strip()
        if mode == "clipboard":
            return clipboard_suggestions(text, cancelled)
        if mode == "repos":
            rows = repository_suggestions(self.repositories, text, cancelled)
            if self.repos_loading:
                rows.append(Suggestion("message", "Scanning repositories…", "Cached matches remain available"))
            elif self.repo_error:
                rows.append(Suggestion("message", "Repository scan unavailable", self.repo_error))
            return rows or [Suggestion("message", "No matching repositories")]
        if mode == "quick-actions":
            return quick_action_suggestions(text, cancelled)
        if mode.startswith("quick:"):
            return quick_action_suggestions(text, cancelled, mode.split(":", 1)[1])
        if mode.startswith("convert:"):
            try:
                return category_suggestions(mode.split(":", 1)[1], text, self.rates, self.rate_status, cancelled)
            except (ValueError, InvalidOperation, subprocess.SubprocessError) as error:
                return [Suggestion("message", "Complete or correct the conversion", str(error))]
        if mode == "conversions":
            try:
                rows = conversion_menu_suggestions(text, self.rates, self.rate_status, cancelled)
                if rows is not None:
                    return rows
            except (ValueError, InvalidOperation, subprocess.SubprocessError) as error:
                return [Suggestion("message", "Complete or correct the conversion", str(error))]
        if mode == "main":
            if not query:
                return recent_submenus(SUBMENUS) + self.catalog
            return filter_suggestions(self.catalog, text, cancelled)
        if mode == "web":
            return [Suggestion("web", f"Search the web: {text}", value=text)] if text else [
                Suggestion("message", "Type a web search", "Opens DuckDuckGo in your default browser")]
        if mode == "files":
            rows = [path_suggestion(path) for path in (recent_paths() if not text else file_results(text, cancelled))]
            if not index_is_current():
                rows.append(Suggestion("message", "Building file suggestions…", "The background file index will appear shortly"))
            elif not text and not rows:
                rows.append(Suggestion("message", "Type a fuzzy file or directory name", "For example: report or wfln"))
            return rows
        if mode in ("calculator", "conversions"):
            if not text:
                return [Suggestion("message", "Type an expression" if mode == "calculator" else "Type an amount and currency or unit",
                                   "6*10 · sqrt(81) · (6+4)/2" if mode == "calculator" else "10 CHF · 10 CHF to EUR · 10 kg to lb")]
            try:
                if mode == "calculator":
                    calculated = (arithmetic(text.lstrip("=").strip()), text)
                    conversions = []
                else:
                    conversion = CONVERSION.fullmatch(text)
                    if conversion:
                        amount, source, target = conversion.groups()
                        base, quote = source.upper(), target.upper()
                        if base in CURRENCIES or quote in CURRENCIES:
                            unknown = next((code for code in (base, quote) if code not in CURRENCIES), None)
                            if unknown and not any(code.startswith(unknown) for code in CURRENCIES):
                                corrections = get_close_matches(unknown, sorted(CURRENCIES), n=len(CURRENCIES), cutoff=0.6)
                                corrections.sort(key=lambda code: (-len(os.path.commonprefix((unknown, code))), code not in POPULAR))
                                corrections = corrections[:3]
                                rows = [Suggestion("message", f"Unknown currency code: {unknown}", "Choose a suggested currency code below")]
                                for correction in corrections:
                                    completion = f"{amount} {correction if base == unknown else base} to {correction if quote == unknown else quote}"
                                    rows.append(Suggestion("complete", completion, CURRENCY_NAMES[correction], completion=completion))
                                return rows
                            if (base in CURRENCIES and quote in CURRENCIES and base != quote
                                    and (not self.rates or base not in self.rates["rates"] or quote not in self.rates["rates"])):
                                completion = f"{amount} {base} to {quote}"
                                return [Suggestion("refresh", f"Fetch rates: {completion}",
                                                   "Rate not cached · Enter or Tab fetches currency rates", completion=completion)]
                    calculated = calculation(text, rates=self.rates, cache_status=self.rate_status) if CONVERSION.fullmatch(text) else None
                    conversions = conversion_suggestions(text, self.rates, self.rate_status, cancelled)
            except (ValueError, InvalidOperation, subprocess.SubprocessError) as error:
                return [Suggestion("message", "Complete or correct the expression", str(error))]
            if calculated or conversions:
                rows = [Suggestion("copy", f"= {calculated[0]}", calculated[1], calculated[0], text)] if calculated else []
                rows += [row for row in conversions if row.completion.casefold() != text.casefold()]
                return rows
            return [Suggestion("message", "Complete the conversion", "For example: 10 CHF to EUR or 10 kg to lb")]
        raise ValueError(f"Unknown launcher mode: {mode}")


SUBMENUS = (
    Suggestion("submenu", "Find files and directories", value="files"),
    Suggestion("submenu", "Search the web", value="web"),
    Suggestion("submenu", "Convert currencies and units", value="conversions"),
    Suggestion("submenu", "Calculate", value="calculator"),
    Suggestion("submenu", "Clipboard history", value="clipboard"),
    Suggestion("submenu", "Repositories", value="repos"),
    Suggestion("submenu", "Quick actions", value="quick-actions"),
)
