#!/bin/sh
# app/inputlayer is copied into each demo, so that each one can be used on its own.
# This checks that the copies, and the tests they share, are still the same.
set -e
cd "$(dirname "$0")"
original=adk-2.0/request-input
for demo in adk-2.0/long-running-tool adk-1.0/long-running-tool; do
  for path in app/inputlayer app/main.py tests/unit/fakes.py tests/unit/test_inputlayer.py; do
    diff -r -x __pycache__ "$original/$path" "$demo/$path"
  done
done
echo "The copies are the same."
