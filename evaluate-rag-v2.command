#!/bin/zsh
# Uses the same frozen 30 conversations as the baseline, with separate results.
set -eu
cd "${0:A:h}"
exec .venv-semantic/bin/python -B work/evaluate-conversation-v2.py "$@"
