# Repository guidance

- This repository is one GNU Stow package for an Arch Linux Hyprland desktop.
  Install and test with `stow --no-folding`; never fold directories into the
  checkout.
- Review `.gitignore` and `.stow-local-ignore` before adding user
  configuration. Runtime state, login tokens and machine-specific values never
  enter the tree.
- Personal values live in the untracked `~/.config/dotfiles/personal.env`.
  Add each new key to `.config/dotfiles/personal.env.example` with an empty
  value and a one-line comment. Scripts read the variable and fail with
  "<KEY> is not set; add it to ~/.config/dotfiles/personal.env" when a
  required one is empty.
- Tools with their own login state ship only `*.example` templates.
- Machine-specific Hyprland settings go in untracked files under
  `.config/hypr/sources_specific_lua/`, copied from the `*.lua.example`
  templates.
- AI agent examples are opt-in under `examples/ai/`. Stow never deploys them,
  and Git tracks only the files allowlisted in `.gitignore`.
- Keep license notices next to third-party files.
- Run `./.local/scripts/leak-check.sh --all` before every commit; the
  pre-commit hook in `.githooks/` runs the staged check.
