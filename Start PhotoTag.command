#!/bin/bash
# Double-click to open WikiTree PhotoTag. Leave the small black window open while you work; close it when you are done.
cd "$(dirname "$0")"
if curl -s -o /dev/null http://127.0.0.1:8765/; then
  open http://127.0.0.1:8765
  echo "PhotoTag is already running. It has been opened in your web browser."
  exit 0
fi
(for i in $(seq 60); do curl -s -o /dev/null http://127.0.0.1:8765/ && break; sleep 1; done; open http://127.0.0.1:8765) &
exec .venv/bin/phototag label
