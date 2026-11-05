#!/bin/zsh
# Inherit the exported credential without printing or persisting it.
set -eu
cd "${0:A:h}"
export PYTHONPATH="$PWD/backend/src:$PWD/ml/src${PYTHONPATH:+:$PYTHONPATH}"
exec .venv-semantic/bin/python -B -m university_api.rag_chat
