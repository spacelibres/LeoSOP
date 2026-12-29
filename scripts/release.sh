#!/usr/bin/env bash
set -euo pipefail

usage() {
  echo "usage: $0 X.Y.Z" >&2
  exit 2
}

version="${1:-}"
[[ -n "$version" ]] || usage

cd "$(dirname "$0")/.."

if ! git diff --quiet || ! git diff --cached --quiet; then
  echo "error: working tree is dirty; commit your changes first" >&2
  exit 1
fi

cargo_version="$(sed -n 's/^version = "\(.*\)"/\1/p' Cargo.toml | head -n1)"
if [[ "$cargo_version" != "$version" ]]; then
  echo "error: Cargo.toml version is '$cargo_version', expected '$version'" >&2
  exit 1
fi

if ! grep -q "^## \[$version\]" CHANGELOG.md; then
  echo "error: CHANGELOG.md has no '## [$version]' entry" >&2
  exit 1
fi

for file in web/wasm.js web/selftest.html; do
  if ! grep -q "leosop_wasm.js?v=$version" "$file"; then
    echo "error: $file is missing leosop_wasm.js?v=$version" >&2
    exit 1
  fi
done

for file in web/index.html web/selftest.html; do
  if ! grep -q "style.css?v=$version" "$file"; then
    echo "error: $file is missing style.css?v=$version" >&2
    exit 1
  fi
done

if ! grep -q "product.js?v=$version" web/index.html; then
  echo "error: web/index.html is missing product.js?v=$version" >&2
  exit 1
fi

if ! grep -q "app.js?v=$version" web/product.js; then
  echo "error: web/product.js is missing the versioned tools import" >&2
  exit 1
fi

for dep in product.js:wasm.js app.js:wasm.js site.js:wasm.js orbit-data.js:wasm.js product.js:site.js product.js:orbits.js orbits.js:orbit3d.js orbits.js:orbit-data.js orbit3d.js:orbit-data.js orbit-data.js:data/orbit-preview.js; do
  if ! grep -Fq "${dep#*:}?v=$version" "web/${dep%%:*}"; then
    echo "error: stale module import $dep" >&2
    exit 1
  fi
done

if ! grep -q 'url=index.html#diagnostics' web/advanced.html ||
   ! grep -q 'id="diagnostics"' web/index.html; then
  echo "error: the legacy URL must point to the instrument's diagnostics" >&2
  exit 1
fi

tag="v$version"
if git rev-parse --verify "$tag" >/dev/null 2>&1; then
  echo "error: tag $tag already exists" >&2
  exit 1
fi

latest="$(git describe --tags --abbrev=0 2>/dev/null || true)"
if [[ -n "$latest" ]] && [[ "$(git rev-parse "$latest")" == "$(git rev-parse HEAD)" ]]; then
  echo "error: HEAD is already tagged as $latest; create a new commit first" >&2
  exit 1
fi

if [[ "$(git branch --show-current)" != main ]]; then
  echo "error: release from main so the commit and tag agree" >&2
  exit 1
fi

cargo latest clean
git tag -a "$tag" -m "LeoSOP $version"
export GIT_TERMINAL_PROMPT=0
git push --atomic origin refs/heads/main:refs/heads/main "refs/tags/$tag"
remote="$(git ls-remote origin refs/heads/main "refs/tags/$tag" "refs/tags/$tag^{}")"
for ref in refs/heads/main "refs/tags/$tag" "refs/tags/$tag^{}"; do
  if ! grep -Fxq "$(git rev-parse "$ref")"$'\t'"$ref" <<<"$remote"; then
    echo "error: remote mismatch for $ref" >&2
    exit 1
  fi
done
echo "verified $tag on origin/main"
