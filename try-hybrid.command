#!/bin/zsh
set -eu
cd "${0:A:h}"
export PYTHONPATH="$PWD/backend/src:$PWD/ml/src${PYTHONPATH:+:$PYTHONPATH}"
exec .venv-semantic/bin/python -B -m university_api.handbook_chat_v3
