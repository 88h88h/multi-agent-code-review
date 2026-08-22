#!/usr/bin/env bash
# Stages the Lambda deployment package in build/ -- Terraform's
# archive_file data source zips this directory, it doesn't run pip
# itself. Deliberate separation: "package the code" (this script) vs.
# "provision infrastructure" (terraform apply) are two different jobs.
set -euo pipefail

rm -rf build
mkdir -p build

pip install -r requirements-lambda.txt -t build/ --no-cache-dir --quiet

cp -r agents build/
cp api.py lambda_handler.py build/

echo "Lambda package staged in build/ ($(du -sh build | cut -f1))"
