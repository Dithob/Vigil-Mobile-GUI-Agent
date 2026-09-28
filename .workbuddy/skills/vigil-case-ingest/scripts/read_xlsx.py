#!/usr/bin/env python3
"""
Read test cases from xlsx file and output structured JSON for analysis.

Usage:
    python read_xlsx.py <input_xlsx> [output_json]

Reads all sheets from the xlsx file and outputs each test case as a structured JSON object.
If output_json is not specified, prints to stdout.
"""

import json
import sys

import pandas as pd


def read_testcases(xlsx_path):
    all_cases = []
    sheets = pd.read_excel(xlsx_path, sheet_name=None)

    for sheet_name, df in sheets.items():
        for _, row in df.iterrows():
            case = {}
            for col in df.columns:
                val = row[col]
                if pd.notna(val):
                    case[col] = str(val).strip()
            if case:
                case["_sheet"] = sheet_name
                all_cases.append(case)

    return all_cases


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(f"Usage: {sys.argv[0]} <input_xlsx> [output_json]")
        sys.exit(1)

    xlsx_path = sys.argv[1]
    cases = read_testcases(xlsx_path)

    output = json.dumps(cases, ensure_ascii=False, indent=2)

    if len(sys.argv) >= 3:
        with open(sys.argv[2], 'w', encoding='utf-8') as f:
            f.write(output)
        print(f"Wrote {len(cases)} test cases to {sys.argv[2]}")
    else:
        print(output)
