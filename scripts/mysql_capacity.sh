#!/bin/sh
# Invoked locally by MySQL's health check. Export only aggregate byte counts.
set -eu
cd /var/lib/mysql
set -- $(stat -f -c '%a %S %d' .)
free=$(($1 * $2))
inodes=$3
sizes=$(find . -type f \( -name '*.ibd' -o -name 'ibdata*' -o -name 'binlog.[0-9]*' \) -printf '%f %s\n' |
    awk '/^binlog\./ {logs+=$2;next} {tables+=$2} END {printf "%.0f %.0f",tables,logs}')
echo "$(date +%s) $free $inodes $sizes" > /run/capacity/mysql.tmp
mv /run/capacity/mysql.tmp /run/capacity/mysql
