#!/usr/bin/env bash
# Check the Football.TXT files of a folder with the parser of OpenFootball
# (decision 47).
#
# For each .txt file, fbquick (Ruby gem fbtok) must find no parse errors, and
# it must count the same number of matches as the '# Matches' line of the
# file. The script stops with exit code 1 if a file fails.
#
# Usage: scripts/check_football_txt.sh FOLDER
# Needs: fbquick (gem install fbtok).
set -euo pipefail

folder="${1:?Usage: scripts/check_football_txt.sh FOLDER}"
checked=0
failed=0

while IFS= read -r -d '' file; do
  checked=$((checked + 1))
  output=$(fbquick "$file" 2>&1 || true)
  parsed=$(grep -oE '^  [0-9]+ match\(es\)' <<<"$output" | grep -oE '[0-9]+' || true)
  header=$(grep -m1 -oE '^# Matches +[0-9]+' "$file" | grep -oE '[0-9]+$' || true)
  if ! grep -q 'OK - no parse errors' <<<"$output"; then
    echo "FAIL $file: parse errors"
    grep -E 'ERROR' <<<"$output" | head -5 || true
    failed=$((failed + 1))
  elif [[ "$parsed" != "$header" ]]; then
    echo "FAIL $file: the parser counts ${parsed:-no} matches, '# Matches' is ${header:-missing}"
    failed=$((failed + 1))
  fi
done < <(find "$folder" -name '*.txt' -print0 | sort -z)

if [[ $checked -eq 0 ]]; then
  echo "No .txt files in $folder"
  exit 1
fi
echo "Checked $checked file(s) with fbquick: $failed failed."
[[ $failed -eq 0 ]]
