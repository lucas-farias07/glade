#!/usr/bin/env bash
# Installs a git pre-commit hook that runs scripts/check.sh (the commit suite) and stops the
# commit if it fails. Run it once per clone; it never replaces a hook it did not write.
# Skip the hook for one commit with `git commit --no-verify`. Remove it: delete the file.
set -eu
cd "$(dirname "$0")/.."
hook="$(git rev-parse --git-path hooks/pre-commit)"
marker="# installed by scripts/install-hooks.sh"

if [ -e "$hook" ] && ! grep -q "$marker" "$hook"; then
    echo "$hook already exists and is not ours. Not touching it." >&2
    exit 1
fi
mkdir -p "$(dirname "$hook")"
cat > "$hook" <<HOOK
#!/usr/bin/env bash
$marker
# Runs the fast tests on the working tree. See scripts/check.sh.
exec "\$(git rev-parse --show-toplevel)/scripts/check.sh"
HOOK
chmod +x "$hook"
echo "Installed $hook. Every commit now runs scripts/check.sh first."
