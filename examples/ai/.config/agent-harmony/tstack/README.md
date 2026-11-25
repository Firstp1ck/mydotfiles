# tstack skills

Pinned copies of all nine skills from [t3dotgg/tstack](https://github.com/t3dotgg/tstack)
at commit `1085050f3baed1ac724caa4a8166145fb2ac88af`. `upstream.json` records the
commit and each file's SHA-256, `LICENSE` keeps the upstream MIT license and
`UPSTREAM-README.md` is the upstream README. The files under `skills/` are
unchanged upstream copies.

## Install

Nothing installs these automatically. Copy or link the skill directories you
want into each harness's skill directory, for example:

```bash
src="$HOME/.dotfiles/examples/ai/.config/agent-harmony/tstack/skills"
for dir in "$HOME/.claude/skills" "$HOME/.codex/skills" "$HOME/.pi/agent/skills"; do
  mkdir -p "$dir"
  for skill in "$src"/*/; do ln -sfn "$skill" "$dir/$(basename "$skill")"; done
done
```

Start a fresh Codex or Claude session afterwards; Pi supports `/reload`. Inside
T3, start a new thread if an existing one keeps an earlier skill catalog.

## Use

| Request | Skill and result |
| --- | --- |
| "full send this change" | `full-send`: prove, review, file, monitor, and merge when authorized gates pass |
| "full stop: prepare this PR for me to merge" | `full-stop`: the same preparation, leaving the PR open and unmerged |
| "council review this change" | `council`: review across several inference providers |
| "sol loop this change" | `sol-loop`: bounded review loop |
| "file a PR" | `file-pr`: create a live PR with a concise description |
| "take over this PR" | `takeover`: continue existing work and preserve contributor credit |
| "babysit this PR" | `babysit-pr`: monitor and address CI/review findings |
| "modernize this PR" | `modernize`: reassess and rebase an older PR |
| A requested GitHub comment | `leaving-pr-comments`: format and attribute the authorized comment |

Pi also accepts `/skill:<name>`. Codex accepts `$<name>`, and Claude Code accepts
`/<name>`. Quoted examples and ordinary "full stop" punctuation do not invoke
these workflows. Follow the destination repository's policy on PRs and merges;
installing the skills grants no permission to push, comment or merge.

## Models and runtime limits

Choose the review models and providers available in your runtime. The shared
`policy.md` in this example set documents how the workflows treat model choice
and unavailable members; it names no specific models. Installing Markdown
skills does not add a cross-provider route to a harness that lacks one. Report
an unavailable member instead of substituting a local model.

Outside T3, `babysit-pr/scripts/pr-wait` needs an authenticated `gh` CLI and
Python 3. Bound a watch with a supervisor:

```bash
timeout --signal=INT 1h ~/.claude/skills/babysit-pr/scripts/pr-wait 123 --repo owner/repo --until green
```

Use `ready` when Greptile or Macroscope reviews the repository, and `green`
when neither bot is configured. Monitoring does not authorize a merge; a timeout
leaves monitoring incomplete.

## Check an installation

```bash
cd ~/.dotfiles/examples/ai/.config/agent-harmony/tstack
python3 -I -c 'import hashlib, json
d = json.load(open("upstream.json"))
bad = [p for p, h in d["files"].items()
       if hashlib.sha256(open(p, "rb").read().replace(b"\r\n", b"\n")).hexdigest() != h]
print("hash mismatches:", bad or "none")'
ls -l ~/.claude/skills ~/.codex/skills ~/.pi/agent/skills
```

Confirm each installed link resolves into `skills/`.

## Update or remove

To update, download a chosen upstream commit into a temporary directory, review
the changes, replace this snapshot, and refresh `upstream.json`, `LICENSE` and
`UPSTREAM-README.md`. To remove, delete the links you created and this directory.
