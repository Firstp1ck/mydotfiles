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

    # Earlier local commits would be published along with this one. The range
    # is only trusted after a successful fetch (with --prune, so a deleted
    # remote branch does not linger) and when origin/master matches the branch
    # the remote reports right now.
    if not command git fetch --quiet --prune origin
        printf "%s git fetch origin failed; cannot check for unpushed commits\n" $FAIL >&2
        return 1
    end
    set -l remote_master (command git ls-remote --heads origin refs/heads/master)
    if test $status -ne 0
        printf "%s git ls-remote origin failed; cannot check for unpushed commits\n" $FAIL >&2
        return 1
    end
    set -l outgoing
    if test -n "$remote_master"
        set -l remote_sha (string replace -r '\s.*' '' -- $remote_master[1])
        set -l tracking_sha (command git rev-parse --verify --quiet origin/master)
        if test "$remote_sha" != "$tracking_sha"
            printf "%s origin/master (%s) does not match the remote (%s); fetch and retry\n" $FAIL "$tracking_sha" "$remote_sha" >&2
            return 1
        end
        set outgoing (command git log --oneline origin/master..HEAD)
        if test $status -ne 0
            printf "%s Cannot list commits between origin/master and HEAD\n" $FAIL >&2
            return 1
        end
    else
        # No master on the remote yet (new package): every local commit is outgoing.
        set outgoing (command git log --oneline HEAD)
        if test $status -ne 0
            printf "%s Cannot list local commits on HEAD\n" $FAIL >&2
            return 1
        end
    end
    if test (count $outgoing) -gt 0
        printf "%s Unpushed commits already on master; push or reset them first:\n" $FAIL >&2
        printf "  %s\n" $outgoing >&2
        return 1
    end

    # Detect pkgname and whether this is a -bin package
    set -l pkgname (awk -F= '/^pkgname=/{print $2}' PKGBUILD | sed "s/[\"']//g")
    set -l is_bin 0
    if string match -q -r '.*-bin$' -- "$pkgname"
        set is_bin 1
    end

    # Build steps with -bin recovery for checksum drift
    if makepkg --nobuild
        echo "$OK makepkg --nobuild completed"
    else
        set -l nobuild_rc $status
        if test $is_bin -eq 1
            echo "ℹ️ makepkg --nobuild failed; attempting checksum refresh via updpkgsums for -bin package"
            if type -q updpkgsums
                if updpkgsums
                    echo "$OK Checksums updated via updpkgsums"
                    if makepkg --nobuild
                        echo "$OK makepkg --nobuild completed after checksum update"
                    else
                        set -l rc $status
                        echo "$FAIL makepkg --nobuild still failing after checksum update" >&2
                        return $rc
                    end
                else
                    set -l rc $status
                    echo "$FAIL updpkgsums failed" >&2
                    return $rc
                end
            else
                echo "$FAIL updpkgsums not found (install pacman-contrib)" >&2
                return 127
            end
        else
            echo "$FAIL makepkg --nobuild failed" >&2
            return $nobuild_rc
        end
    end

    if makepkg --printsrcinfo > .SRCINFO
        echo "$OK .SRCINFO updated"
    else
        set -l rc $status
        echo "$FAIL .SRCINFO update failed" >&2
        return $rc
    end

    # Stage changes
    if git add -- PKGBUILD .SRCINFO
        echo "$OK Staged PKGBUILD and .SRCINFO changes"
    else
        set -l rc $status
        echo "$FAIL Failed to stage PKGBUILD/.SRCINFO" >&2
        return $rc
    end

    # Commit handling
    if git diff --quiet --cached
        echo "$OK Nothing to commit (no staged changes)"
    else
        if git commit -m "$msg"
            echo "$OK Committed: $msg"
        else
            set -l rc $status
            echo "$FAIL Commit failed" >&2
            return $rc
        end
    end

    # Push
    if git push origin master
        echo "$OK Pushed to origin master"
    else
        set -l rc $status
        echo "$FAIL Push failed" >&2
        return $rc
    end
end
