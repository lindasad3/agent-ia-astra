"""Turn the MQL5 sources into C++ so that they can run against the simulated terminal.

Only spelling is changed: dynamic arrays, `input`, `#property` and `#include`. The logic
that runs in the tests is the logic in the .mq5 files.
"""
import re
import sys
from pathlib import Path


def translate(source: Path) -> str:
    out = []
    for line in source.read_text().splitlines():
        if include := re.match(r'\s*#include\s+"(.+)"', line):
            out.append(translate(source.parent / include[1]))
            continue
        if re.match(r"\s*(#property|#include|input group)", line):
            continue
        line = re.sub(r"^\s*input\s+", "", line)
        line = re.sub(r"\b(\w+)\s*&(\w+)\[\]", r"Arr<\1> &\2", line)             # parameters
        line = re.sub(r"^(\s*)(\w+)(\s+)(\w+(?:\[\], \w+)*)\[\];",                # declarations
                      lambda m: f"{m[1]}Arr<{m[2]}> {m[4].replace('[]', '')};", line)
        out.append(line)
    return "\n".join(out)


def program(source: Path) -> str:
    code = translate(source)
    # MQL5 lets a function be used above its definition; C++ needs it announced.
    ahead = re.findall(r"^(?:bool|void|string|double|long) \w+\(\)$", code, re.M)
    return "".join(f"{m};\n" for m in ahead) + code


if __name__ == "__main__":
    print(program(Path(sys.argv[1])))
