#!/bin/zsh
set -eu
cd "${0:A:h}"
export PYTHONPATH="$PWD/backend/src:$PWD/ml/src"
exec .venv-semantic/bin/python -B -m university_api.serve_chat "$@"
