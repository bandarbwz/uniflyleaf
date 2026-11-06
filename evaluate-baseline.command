#!/bin/zsh
# Default: local traces only. --live uses the exported key without saving it.
set -eu
cd "${0:A:h}"
exec .venv-semantic/bin/python -B work/evaluate-conversation-baseline.py "$@"
