#!/bin/sh
# Checks every store sentence the agent shows, from outside, with curl:
#   tools/check-evidence.sh https://gift-exit-cag74.sprites.app
# For each sentence it says whether it stands in the page text the agent serves, and whether the
# served bytes have the SHA-256 the agent names. The last line sums up; the exit code is 1 when one fails.
set -eu
site=${1:?give the address of the agent}
box=$(mktemp -d)
trap 'rm -rf "$box"' EXIT
curl -fsS --max-time 60 "$site/evidence.txt" > "$box/list"
tab=$(printf '\t')
for sha in $(cut -f3 "$box/list" | grep -E '^[0-9a-f]{64}$' | sort -u); do
  curl -fsS --max-time 60 "$site/evidence/$sha.txt" -o "$box/$sha.txt" || : > "$box/$sha.txt"
  curl -fsS --max-time 60 "$site/evidence/$sha.bytes" 2>/dev/null | sha256sum | cut -c1-64 > "$box/$sha.sum"
done
all=0 bad=0 apart=0
while IFS="$tab" read -r gift store sha fetched url sentence; do
  [ -n "$gift" ] || continue
  if [ "$sha" = earlier-capture ]; then
    apart=$((apart + 1))
    printf 'NOT HERE  gift %s  %s  copied elsewhere at %s, no bytes on the Sprite\n          %s\n' "$gift" "$store" "$fetched" "$sentence"
    continue
  fi
  all=$((all + 1))
  if grep -qF -- "$sentence" "$box/$sha.txt"; then found=yes; else found=NO; fi
  if [ "$(cat "$box/$sha.sum")" = "$sha" ]; then hash=yes; else hash=NO; fi
  if [ "$found$hash" != yesyes ]; then bad=$((bad + 1)); fi
  printf 'in the text: %s  hash: %s  gift %s  %s  %s  %.12s\n          %s\n' "$found" "$hash" "$gift" "$store" "$fetched" "$sha" "$sentence"
done < "$box/list"
echo "$all sentences, $((all - bad)) in the served text with matching bytes, $bad not. $apart more were copied on another machine."
[ "$bad" -eq 0 ]
