#!/usr/bin/env bash
# Capture source identities and narrow notice-only evidence in each APT state.
set -euo pipefail

dpkg-query -W -f='${db:Status-Status}\t${source:Package}\t${source:Version}\t${Package}\t${Architecture}\t${Built-Using}\t${Static-Built-Using}\n' |
  awk -F '\t' 'BEGIN { OFS="\t" }
    $1 == "installed" {
      if (NF != 7 || $2 == "" || $3 == "" || $4 == "" || $5 == "") exit 1
      print $1, $2, $3, $4, $5, ($6 == "" && $7 == "" ? "none" : "present")
      count++
    }
    END { if (!count) exit 1 }' |
  while IFS=$'\t' read -r status source version binary arch built; do
    digest=-
    # Capture notice hashes generically; eligibility is decided only by the
    # small reviewed rule table in the comparator, not by this collection.
    if [[ "$binary" =~ ^[a-z0-9][a-z0-9+.-]*$ ]]; then
      notice="/usr/share/doc/$binary/copyright"
      if [[ -f "$notice" && -r "$notice" ]]; then
        digest="$(sha256sum -- "$notice")"
        digest="${digest%% *}"
      fi
    fi
    printf '%s\t%s\t%s\t%s\t%s\t%s\t%s\n' "$status" "$source" "$version" "$binary" "$arch" "$built" "$digest"
  done
