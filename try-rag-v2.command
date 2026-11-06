#!/bin/zsh
# Keep the existing v4 launcher intact for a fair comparison.
set -eu
cd "${0:A:h}"
export PYTHONPATH="$PWD/backend/src:$PWD/ml/src${PYTHONPATH:+:$PYTHONPATH}"
exec .venv-semantic/bin/python -B -m university_api.conversation_v2
