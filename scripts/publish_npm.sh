#!/usr/bin/env bash
# Resume a partial release only if the registry has byte-identical packages.
set -euo pipefail
cd "$1"
version=$2
packages=(luna-core-linux-x64 luna-core-windows-x64 luna-core)

for package in "${packages[@]}"; do
  file="$package-$version.tgz"
  grep -Fx "$(sha256sum "$file")" SHA256SUMS
  tar -xOf "$file" package/package.json | jq -e --arg name "$package" --arg v "$version" \
    '.name == $name and .version == $v and .private == false
     and .repository.type == "git"
     and .repository.url == "git+https://github.com/mtalak509/LUNA.AI.git"'
done

registry_view() {
  npm view "$@" --prefer-online --fetch-retries=0 --fetch-timeout=10000
}

for package in "${packages[@]}"; do
  file="$package-$version.tgz"
  expected="sha512-$(openssl dgst -sha512 -binary "$file" | openssl base64 -A)"
  if ! versions=$(registry_view "$package" versions --json); then
    if ! jq -e '.error.code == "E404"' <<<"$versions" >/dev/null; then
      echo "Cannot determine registry state for $package" >&2
      exit 1
    fi
    versions='[]'
  fi
  # npm can retain the initial placeholder alongside published versions.
  state=$(jq -er --arg v "$version" '
    if type == "string" then [.] elif type == "array" then . else error("Invalid versions") end
    | if index($v) then "published"
      elif . == ["0.0.0-stage"] then "pending"
      else "missing" end' <<<"$versions")
  if [[ "$state" == missing ]]; then
    npm publish "./$file" --access public --ignore-scripts
  fi

  deadline=$((SECONDS + 1800))
  until actual=$(registry_view "$package@$version" dist.integrity 2>/dev/null) && [[ -n "$actual" ]]; do
    if (( SECONDS >= deadline )); then
      echo "Timed out waiting for $package@$version. Check npm processing and Staged Packages." >&2
      exit 1
    fi
    echo "Waiting for $package@$version to become available on npm..."
    sleep 15
  done
  if [[ "$actual" != "$expected" ]]; then
    echo "Registry integrity mismatch for $package@$version" >&2
    exit 1
  fi
  echo "Verified $package@$version"
done
