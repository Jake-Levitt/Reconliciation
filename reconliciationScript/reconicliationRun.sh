#!/bin/bash
# Install openpyxl if it's not already available, then run the reconciliation.
python3 -c "import openpyxl" 2>/dev/null || pip3 install openpyxl

python3 reconliciation.py "$@"