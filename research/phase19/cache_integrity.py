"""Phase 19 cache fingerprint. Moved to tools/cache_integrity.py in Phase 21.

    python3 research/phase19/cache_integrity.py [ARCHIVE]
"""
import runpy
from pathlib import Path

if __name__ == '__main__':
    runpy.run_path(str(Path(__file__).resolve().parents[2]/'tools'/'cache_integrity.py'), run_name='__main__')
