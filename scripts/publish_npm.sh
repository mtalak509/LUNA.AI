#!/usr/bin/env bash
# Resume a partial release only if the registry has byte-identical packages.
set -euo pipefail
cd "$1"
version=$2
packages=(luna-core-linux-x64 luna-core-win32-x64 luna-core)

for package in "${packages[@]}"; do
  file="$package-$version.tgz"
  grep -Fx "$(sha256sum "$file")" SHA256SUMS
  tar -xOf "$file" package/package.json | jq -e --arg name "$package" --arg v "$version" \
    '.name == $name and .version == $v and .private == false'
done

for package in "${packages[@]}"; do
  file="$package-$version.tgz"
  expected="sha512-$(openssl dgst -sha512 -binary "$file" | openssl base64 -A)"
  if ! npm view "$package@$version" dist.integrity > /dev/null; then
    npm publish "./$file" --access public --ignore-scripts
  fi
  for delay in 0 2 4 8 16; do
    sleep "$delay"
    actual=$(npm view "$package@$version" dist.integrity) && break
  done
  if [[ "$actual" != "$expected" ]]; then
    echo "Unable to verify $package@$version on npm" >&2
    exit 1
  fi
done
