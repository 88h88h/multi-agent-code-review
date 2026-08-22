#!/usr/bin/env bash
# Stages the Lambda deployment package in build/ -- Terraform's
# archive_file data source zips this directory, it doesn't run pip
# itself. Deliberate separation: "package the code" (this script) vs.
# "provision infrastructure" (terraform apply) are two different jobs.
set -euo pipefail

rm -rf build
mkdir -p build

# --platform/--only-binary force pip to fetch Linux (manylinux) wheels
# regardless of the host OS -- without this, building on Windows/macOS
# installs native-OS compiled extensions (e.g. pydantic_core, psycopg's
# binary component) that Lambda's Linux runtime can't load. Hit this for
# real: first deploy failed with "No module named 'pydantic_core._pydantic_core'".
pip install -r requirements-lambda.txt -t build/ --no-cache-dir --quiet \
    --platform manylinux2014_x86_64 \
    --implementation cp \
    --python-version 3.12 \
    --only-binary=:all:

cp -r agents build/
cp api.py lambda_handler.py build/

echo "Lambda package staged in build/ ($(du -sh build | cut -f1))"
