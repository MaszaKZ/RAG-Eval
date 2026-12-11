"""The targeted question set, one row per bottleneck: for each system, how many questions had
their passage retrieved and how many were answered right.

    python scripts/targeted_report.py _baseline _improved
"""
import sys

from rag_eval import targeted

if __name__ == "__main__":
    print(targeted.report(sys.argv[1:] or ["_baseline", "_improved"]))
