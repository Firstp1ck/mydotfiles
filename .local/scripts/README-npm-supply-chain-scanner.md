# npm supply-chain scanner

`check_npm_supply_chain.py` checks installed package manifests against the embedded exact package/version list supplied for the Mini Shai-Hulud incident. It requires Python 3.10+ and is otherwise dependency-free, offline, and read-only.

## Run

```bash
# Current project/monorepo plus npm's global installation root
python ~/.local/scripts/check_npm_supply_chain.py

# One or more projects, without global packages
python ~/.local/scripts/check_npm_supply_chain.py --no-global /path/to/project /path/to/monorepo

# Machine-readable CI output
python ~/.local/scripts/check_npm_supply_chain.py --no-global --json /path/to/project

# Audit the embedded denylist
python ~/.local/scripts/check_npm_supply_chain.py --list-affected
```

Exit status is `0` only for a complete clean scan, `1` when an affected installation is found, and `2` when a warning makes the scan incomplete (for example, a configuration or access error). If findings and warnings both occur, affected status `1` takes precedence.

The scanner checks actual `package.json` files under discovered `node_modules` trees, including scoped and nested/transitive installs. It does not infer installation from `package.json` declarations or lockfiles and does not support Yarn Plug'n'Play archives that have no `node_modules` tree.

When a match is found, treat the host and any credentials available to the affected install process as potentially compromised. Isolate the environment, preserve incident evidence, rotate exposed credentials from a clean system, and follow the incident response guidance from your security team and trusted vendor advisories.
