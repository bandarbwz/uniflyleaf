#!/bin/zsh
set -eu
cd "${0:A:h}"
exec .venv-semantic/bin/python -B work/evaluate-chat-hybrid-v3.py "$@"
