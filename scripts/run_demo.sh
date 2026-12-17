#!/usr/bin/env bash
# Presentation mode: run the frozen christmas-chaos scenario end to end.
# Same as ./scripts/run_all.sh --demo
exec "$(dirname "$0")/run_all.sh" --demo "$@"
