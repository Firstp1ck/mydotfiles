#!/usr/bin/env python3
"""Super+Space entry point and non-interactive startup data refresh."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import sys

sys.dont_write_bytecode = True
import wofi_engine as engine


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--refresh-data", action="store_true", help="Refresh rates and the fuzzy file index without opening a window")
    parser.add_argument("--normal-window", action="store_true", help="Use a normal GTK window instead of Wayland layer shell")
    parser.add_argument("--quick-action", choices=engine.QUICK_ACTIONS, help="Run a selected desktop action after closing the launcher")
    args = parser.parse_args()
    if args.quick_action:
        engine.run_quick_action(args.quick_action)
        return 0
    if args.refresh_data:
        with ThreadPoolExecutor(max_workers=2) as pool:
            jobs = [pool.submit(engine.exchange_rates, force=True), pool.submit(engine.refresh_file_index)]
            failed = False
            for job in jobs:
                try:
                    result = job.result()
                    if isinstance(result, tuple):
                        data, status = result
                        print(f"Rates: {data.get('source', 'ECB')}, {data['date']}, {len(data['rates'])} currencies {status}")
                    else:
                        print("File index refreshed" if result else "File indexing already in progress")
                except Exception as error:
                    print(f"Launcher refresh: {error}", file=sys.stderr)
                    failed = True
            return 1 if failed else 0
    from wofi_live import run
    return run(normal_window=args.normal_window)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as error:
        engine.notify(str(error))
        sys.exit(1)
