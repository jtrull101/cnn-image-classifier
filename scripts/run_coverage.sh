#!/usr/bin/env bash
# Script to run tests with coverage and combine results
set -e

echo "Running tests with comprehensive coverage report..."

# Clean up any existing coverage files
echo "Cleaning up old coverage files..."
find . -maxdepth 1 -type f -name '.coverage*' -delete
rm -rf htmlcov
rm -f coverage.xml

# Run pytest with coverage
echo "Running pytest with coverage..."
test_result=0
uv run python -m pytest . --cov=packages --cov=apps --cov-report=term-missing:skip-covered --cov-report=html --cov-report=xml -v || test_result=$?

# Check for multiple coverage files (from parallel execution)
coverage_files=$(find . -maxdepth 1 -type f -name '.coverage.*' | wc -l)
if [ "$coverage_files" -gt 0 ]; then
    echo "Found $coverage_files coverage data files. Combining..."
    uv run python -m coverage combine
    echo "Coverage data combined successfully!"

    # Regenerate reports after combining
    echo "Regenerating coverage reports..."
    uv run python -m coverage report --skip-covered
    uv run python -m coverage html
    uv run python -m coverage xml
else
    # Check if single .coverage file exists
    if [ -f ".coverage" ]; then
        echo "Single coverage file found (no combining needed)"
    else
        echo "Error: tests left no coverage data, so nothing was measured" >&2
        exit 1
    fi
fi

# Open HTML report if available
if [ -f "htmlcov/index.html" ]; then
    echo ""
    echo "Coverage HTML report generated: htmlcov/index.html"
fi

exit $test_result

