#!/bin/zsh
# Resolve the project directory even when launched by double-clicking in Finder.
cd -- "${0:A:h}" || exit 1
if [[ ! -x .venv-semantic/bin/python ]]; then
  print 'The project Python environment is missing. Please restore it first.'
  exit 1
fi
# Use the same backend answer function as the local HTTP endpoint.
export PYTHONPATH="$PWD/backend/src"
exec .venv-semantic/bin/python -B -m university_api.chat
