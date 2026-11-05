#!/bin/zsh
# Use the parent terminal's exported key; never print or store it.
set -eu
cd "${0:A:h}"
export PYTHONPATH="$PWD/backend/src${PYTHONPATH:+:$PYTHONPATH}"
exec .venv-semantic/bin/python -B -m university_api.groq_client
