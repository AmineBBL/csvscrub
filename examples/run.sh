#!/bin/sh
# Clean the messy sample file and show the three results.
cd "$(dirname "$0")" || exit 2
mkdir -p out

echo '$ csvscrub clean messy_orders.csv --rules rules.toml --out out/clean.csv --rejects out/rejects.csv --report out/report.json'
csvscrub clean messy_orders.csv --rules rules.toml --out out/clean.csv --rejects out/rejects.csv --report out/report.json
echo "exit code: $?"

echo
echo '$ cat out/clean.csv'
cat out/clean.csv

echo
echo '$ cat out/rejects.csv'
cat out/rejects.csv
