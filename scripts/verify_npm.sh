#!/usr/bin/env bash
# Run on disposable Linux or Windows (Git Bash) runners without publish credentials.
set -euo pipefail
version=${1#v}
[[ "$version" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]]
work=$(mktemp -d)
trap 'cd / && rm -rf "$work"' EXIT
cd "$work"
export PYTHONUTF8=1
export npm_config_registry=https://registry.npmjs.org
export npm_config_prefer_online=true
export npm_config_audit=false
export npm_config_fetch_retries=1

isolate() {
  mkdir -p "$work/$1/project"
  cd "$work/$1"
  export HOME="$PWD"
  if [[ ${RUNNER_OS:-} == Windows ]]; then
    USERPROFILE=$(cygpath -w "$PWD")
    export USERPROFILE
    export APPDATA="$USERPROFILE/Roaming" LOCALAPPDATA="$USERPROFILE/Local"
    export npm_config_cache="$USERPROFILE/cache"
    launcher="$PWD/global/luna"
  else
    export npm_config_cache="$PWD/cache"
    launcher="$PWD/global/bin/luna"
  fi
  prefix="$PWD/global"
  cd project
}

install_and_check() {
  echo "Installing $1, expecting v$2"
  npm install --global --prefix "$prefix" "$1"
  printf '/help\n/quit\n' | "$launcher" | tee output
  grep -Eq "v${2//./[.]}([^0-9A-Za-z.+-]|$)" output
  grep -Fq /sessions output
}

isolate registry
for package in luna-core-linux-x64 luna-core-windows-x64 luna-core; do
  latest=$(npm view "$package" dist-tags.latest | tr -d '\r')
  echo "$package latest = $latest"
  [[ "$latest" == "$version" ]]
done

isolate clean
install_and_check luna-core "$version"

# The launcher has the history of complete releases. Ignore staging and prereleases.
previous=$(npm view luna-core versions --json | jq -ej --arg target "$version" '
  def parts: split(".") | map(tonumber);
  [ .[] | select(test("^[0-9]+[.][0-9]+[.][0-9]+$"))
    | select(parts < ($target | parts)) ] | max_by(parts) // ""')
if [[ -z "$previous" ]]; then
  echo "No previous stable launcher available for upgrade and rollback."
  [[ "$version" == 0.4.1 ]] || exit 1
  exit 0
fi
isolate upgrade
install_and_check "luna-core@$previous" "$previous"
install_and_check luna-core@latest "$version"
install_and_check "luna-core@$previous" "$previous"
