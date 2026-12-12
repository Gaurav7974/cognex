python -m pip install "cognex==0.3.0"
if ($LASTEXITCODE -ne 0) { exit $LASTEXITCODE }

python -m cognex_mcp.installer @args
exit $LASTEXITCODE
