#!/usr/bin/env bash
set -eu
cd "$(dirname "$0")"
export LD_LIBRARY_PATH="$PWD/.deps/usr/lib/x86_64-linux-gnu${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export MUJOCO_GL=${MUJOCO_GL:-egl}
if [[ -n "${SCRUBRELAY_PYTHON:-}" ]]; then
    interpreter="$SCRUBRELAY_PYTHON"
elif [[ -x "$PWD/.venv/bin/python" ]]; then
    interpreter="$PWD/.venv/bin/python"
elif [[ -x "$HOME/.venvs/embodied/bin/python" ]]; then
    interpreter="$HOME/.venvs/embodied/bin/python"
else
    interpreter=python3
fi
exec "$interpreter" -B app.py "$@"
