#!/usr/bin/env bash
set -euo pipefail
echo "=== AION System Recovery Tool ==="
echo "1. Verifying policy integrity..."
test -f /opt/aion/config/policy.yaml && echo "   policy.yaml OK"
echo "2. Resetting hardware override to safe AUTO mode..."
rm -f /opt/aion/data/hardware_override.json
echo "3. Checking SQLite broker database..."
if [ -f /opt/aion/data/aion.db ]; then
  python3 -c "import sqlite3; c=sqlite3.connect('/opt/aion/data/aion.db'); print('   integrity:', c.execute('PRAGMA integrity_check').fetchone()[0])"
fi
echo "Recovery checks complete."
