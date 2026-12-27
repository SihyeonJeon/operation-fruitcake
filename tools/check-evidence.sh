#!/bin/sh
# Operation Fruitcake: checks every store sentence the agent shows, from the machine this runs on:
#   tools/check-evidence.sh https://gift-exit-cag74.sprites.app
# It needs curl and python3. For each sentence it prints one line:
#   store page: is the sentence in the store's own page, fetched here and now? "not read" means the store sent no page.
#   excerpt:    is the sentence marked in the excerpt the agent serves?
#   same bytes: did the store send this machine the bytes whose SHA-256 the agent names?
# The exit code is 0 when every sentence the agent read itself is in its excerpt.
set -eu
site=${1:?give the address of the agent}
box=$(mktemp -d)
trap 'rm -rf "$box"' EXIT
tab=$(printf '\t')
curl -fsS --max-time 60 "$site/evidence.txt" > "$box/list"

# The words of a page or a sentence, without tags, spaces and punctuation. This shares no code with the agent.
words() {
  python3 -I -c '
import html, re, sys
text = sys.stdin.buffer.read().decode("utf-8", "replace")
for _ in range(3):
    text = html.unescape(re.sub(r"\\\\*u([0-9a-fA-F]{4})", lambda m: chr(int(m[1], 16)), text) if "\\u" in text else html.unescape(text))
text = re.sub(r"\\+[rnt]", " ", text).replace("\\/", "/").replace("\\\"", "\"")
text = re.sub(r"<[^>]{0,3000}>", " ", text).lower()
print(re.sub(r"(?<!\d)\.|\.(?!\d)|[^a-z0-9$.]", "", text))'
}

# One store page, once. The agent asks under the same name. A store that refuses is left alone.
page() {
  n=$1 url=$2
  if curl -fsSL --compressed --max-time 30 --proto '=https' -A gift-exit/0.1 -H 'Accept: text/html,application/xhtml+xml' \
      -H 'Accept-Language: en-US,en;q=0.9' -o "$box/page$n" -- "$url" 2>/dev/null && [ -s "$box/page$n" ]; then
    sha256sum < "$box/page$n" | cut -c1-64 > "$box/sum$n"
    words < "$box/page$n" > "$box/words$n"
  fi
}

cut -f5 "$box/list" | sort -u | grep . | awk '{ print NR "\t" $0 }' > "$box/pages"
while IFS="$tab" read -r n url; do
  page "$n" "$url" &
  [ $((n % 8)) -ne 0 ] || wait
done < "$box/pages"
wait
n=0
while IFS="$tab" read -r gift store sha fetched url sentence; do
  n=$((n + 1))
  [ "$sha" != earlier-capture ] || continue
  curl -fsS --max-time 60 -G --data-urlencode "q=$sentence" "$site/evidence/$sha" > "$box/view$n" 2>/dev/null &
  [ $((n % 6)) -ne 0 ] || wait
done < "$box/list"
wait

all=0 shown=0 apart=0 there=0 unread=0
while IFS="$tab" read -r gift store sha fetched url sentence; do
  [ -n "$gift" ] || continue
  all=$((all + 1))
  n=$(awk -F "$tab" -v url="$url" '$2 == url { print $1 }' "$box/pages")
  same=no
  if [ ! -e "$box/words$n" ]; then
    live='not read' same=- unread=$((unread + 1))
  elif grep -qF -- "$(printf '%s' "$sentence" | words)" "$box/words$n"; then
    live=yes there=$((there + 1))
  else
    live=NO
  fi
  if [ "$sha" = earlier-capture ]; then
    excerpt='none, copied on another machine' same=- apart=$((apart + 1))
  else
    marked=$(printf '%s' "$sentence" | sed "s/&/\&amp;/g; s/</\&lt;/g; s/>/\&gt;/g; s/\"/\&quot;/g; s/'/\&#x27;/g")
    if grep -qF -- "<mark id=\"sentence\">$marked</mark>" "$box/view$all"; then excerpt=yes shown=$((shown + 1)); else excerpt=NO; fi
    if [ "$same" != - ] && [ "$(cat "$box/sum$n")" = "$sha" ]; then same=yes; fi
  fi
  printf 'store page: %s | excerpt: %s | same bytes: %s | gift %s | %s | %s\n' "$live" "$excerpt" "$same" "$gift" "$store" "$sentence"
done < "$box/list"

own=$((all - apart))
echo "$all sentences. In the agent's excerpt: $shown of $own the agent read itself; $apart more were copied on another machine and have none."
echo "In the store's page as fetched here: $there of $((all - unread)); the page of $unread more could not be read from here."
echo "A hash can only be compared when the store sends the same bytes to both machines. Many pages change with every visit, so \"same bytes: no\" says nothing against the sentence."
[ "$shown" -eq "$own" ]
