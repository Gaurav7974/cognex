#!/bin/sh
set -e

python -m pip install "cognex==0.3.0"
python -m cognex_mcp.installer "$@"
