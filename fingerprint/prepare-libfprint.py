"""Add the driver to a writable libfprint 1.94.100 source tree before configuring Meson."""

import argparse
from pathlib import Path
import shutil

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("source", type=Path)
source = parser.parse_args().source
edits = {}
for name, anchor, entry in [
    ("meson.build", "'nb1010':", "'mskbdfpc': {},"),
    (
        "libfprint/meson.build",
        "'nb1010' :",
        "'mskbdfpc' : files('drivers/mskbdfpc.c'),",
    ),
]:
    path = source / name
    lines = path.read_text().splitlines(keepends=True)
    if any(line.strip() == entry for line in lines):
        continue
    positions = [i for i, line in enumerate(lines) if line.lstrip().startswith(anchor)]
    if len(positions) != 1:
        parser.error(f"Unrecognized driver table in {path}. Use libfprint 1.94.100.")
    i = positions[0]
    lines.insert(i, lines[i][: len(lines[i]) - len(lines[i].lstrip())] + entry + "\n")
    edits[path] = "".join(lines)
shutil.copyfile(
    Path(__file__).with_name("mskbdfpc.c"), source / "libfprint/drivers/mskbdfpc.c"
)
for path, content in edits.items():
    path.write_text(content)
