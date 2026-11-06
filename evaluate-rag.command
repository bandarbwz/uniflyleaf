#!/bin/zsh
# The default is offline. --live uses the exported key for predefined test questions.
set -eu
cd "${0:A:h}"
exec .venv-semantic/bin/python -B work/evaluate-rag-acceptance.py "$@"
