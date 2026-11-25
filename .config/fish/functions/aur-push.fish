# Pushes changes to an AUR package: runs makepkg --nobuild, updates .SRCINFO, commits, and pushes to remote.
# Only PKGBUILD and .SRCINFO are committed, only on master (the AUR branch),
# and only when that commit is the sole outgoing change.
function aur-push --description 'makepkg --nobuild, update .SRCINFO, commit, push'
    # Determine commit message from args or use default
    set -l msg (string join ' ' -- $argv)
    if test -z "$msg"
        set msg "Update Git Version in PKGBUILD"
    end

    # Icons for status
    set -l OK "✅"
    set -l FAIL "❌"

    # Ensure we're in a PKGBUILD directory
    if not test -f PKGBUILD
        printf "%s PKGBUILD not found in current directory: %s\n" $FAIL (pwd) >&2
        return 1
    end

    set -l branch (command git rev-parse --abbrev-ref HEAD 2>/dev/null)
    if test "$branch" != master
        printf "%s AUR packages are pushed from master; current branch: %s\n" $FAIL "$branch" >&2
        return 1
    end

    set -l unrelated (command git diff --cached --name-only | string match -v -r '^(PKGBUILD|\.SRCINFO)$')
    if test (count $unrelated) -gt 0
        printf "%s Unrelated staged paths; unstage them first:\n" $FAIL >&2
        printf "  %s\n" $unrelated >&2
        return 1
    end

    # Earlier local commits would be published along with this one.
    command git fetch --quiet origin 2>/dev/null
    set -l outgoing
    if command git rev-parse --verify --quiet origin/master >/dev/null
        set outgoing (command git log --oneline origin/master..HEAD)
    else
        set outgoing (command git log --oneline HEAD 2>/dev/null)
    end
    if test (count $outgoing) -gt 0
        printf "%s Unpushed commits already on master; push or reset them first:\n" $FAIL >&2
        printf "  %s\n" $outgoing >&2
        return 1
    end

    # Detect pkgname and whether this is a -bin package
    set -l pkgname (awk -F= '/^pkgname=/{print $2}' PKGBUILD | sed "s/[\"']//g")
    set -l is_bin 0
    if string match -r '.*-bin$' -- "$pkgname"
        set is_bin 1
    end

    # Build steps with -bin recovery for checksum drift
    if makepkg --nobuild
        echo "$OK makepkg --nobuild completed"
    else
        if test $is_bin -eq 1
            echo "ℹ️ makepkg --nobuild failed; attempting checksum refresh via updpkgsums for -bin package"
            if type -q updpkgsums
                if updpkgsums
                    echo "$OK Checksums updated via updpkgsums"
                    if makepkg --nobuild
                        echo "$OK makepkg --nobuild completed after checksum update"
                    else
                        echo "$FAIL makepkg --nobuild still failing after checksum update" >&2
                        return $status
                    end
                else
                    echo "$FAIL updpkgsums failed" >&2
                    return $status
                end
            else
                echo "$FAIL updpkgsums not found (install pacman-contrib)" >&2
                return 127
            end
        else
            echo "$FAIL makepkg --nobuild failed" >&2
            return $status
        end
    end

    if makepkg --printsrcinfo > .SRCINFO
        echo "$OK .SRCINFO updated"
    else
        echo "$FAIL .SRCINFO update failed" >&2
        return $status
    end

    # Stage changes
    if git add -- PKGBUILD .SRCINFO
        echo "$OK Staged PKGBUILD and .SRCINFO changes"
    else
        echo "$FAIL Failed to stage PKGBUILD/.SRCINFO" >&2
        return $status
    end

    # Commit handling
    if git diff --quiet --cached
        echo "$OK Nothing to commit (no staged changes)"
    else
        if git commit -m "$msg"
            echo "$OK Committed: $msg"
        else
            echo "$FAIL Commit failed" >&2
            return $status
        end
    end

    # Push
    if git push origin master
        echo "$OK Pushed to origin master"
    else
        echo "$FAIL Push failed" >&2
        return $status
    end
end
