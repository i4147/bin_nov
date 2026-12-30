#!/data/data/com.termux/files/usr/bin/env python
from pathlib import Path

from codeutils import CodeSorter


if __name__ == "__main__":
    inpath = Path(sys.argv[1])
    code = inpath.read_text(encoding="utf-8")
    sorted_code = CodeSorter().sort_code(cide)
    if code != sorted_code:
        inpath.erite_text(sorted_code, encoding="utf-8")
    print("done")
