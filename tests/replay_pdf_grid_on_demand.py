"""Frozen ruled PDF fixture. No FDA or real document access."""
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from scripts.pdf_grid_on_demand import candidate, valid_box

CAP = "BT /F1 12 Tf 72 700 Td (Table 1: synthetic) Tj ET"
CAP2 = "BT /F1 12 Tf 72 683 Td (Table 2: synthetic) Tj ET"
INLINE = "BT /F1 12 Tf 72 700 Td (See Table 1: 82 in prose) Tj ET"


def rules(y, height=2):
    horizontal = " ".join(
        f"72 {y - 20*i} m 272 {y - 20*i} l S" for i in range(height + 1)
    )
    vertical = " ".join(f"{x} {y} m {x} {y - 20*height} l S" for x in (72, 172, 272))
    return f"{horizontal} {vertical}"


def pdf(streams):
    kids = " ".join(f"{4+2*i} 0 R" for i in range(len(streams)))
    objs = [
        "<< /Type /Catalog /Pages 2 0 R /PageLabels << /Nums [0 << /S /D /St 41 >>] >> >>",
        f"<< /Type /Pages /Kids [{kids}] /Count {len(streams)} >>",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    for i, stream in enumerate(streams):
        objs.append("<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
                    f"/Resources << /Font << /F1 3 0 R >> >> /Contents {5+2*i} 0 R >>")
        objs.append(f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream")
    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for i, obj in enumerate(objs, 1):
        offsets.append(len(out))
        out.extend(f"{i} 0 obj\n{obj}\nendobj\n".encode("ascii"))
    xref = len(out)
    out.extend(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode())
    for offset in offsets[1:]:
        out.extend(f"{offset:010} 00000 n \n".encode())
    out.extend(f"trailer\n<< /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode())
    return bytes(out)


def check(streams, page, status):
    data = pdf(streams)
    digest = sha256(data).hexdigest()
    result = candidate(data, digest, page)
    assert result["status"] == status, result
    return data, digest, result


def main():
    grid = rules(655)
    data, digest, hit = check([CAP, CAP + "\n" + grid], 2, "unverified_grid_candidate")
    assert hit == {"status": "unverified_grid_candidate", "sha256": digest,
                   "physical_page": 2, "table_label": "Table 1", "box": [72.0, 137.0, 272.0, 177.0],
                   "rows": 2, "grid_cells": 4}, hit
    assert not valid_box((0, 0, float("inf"), 1), (0, 0, 612, 792))
    assert not valid_box((2, 0, 1, 1), (0, 0, 612, 792))
    assert not valid_box((0, 0, 999, 1), (0, 0, 612, 792))
    for pages, which, expected in (
        ([CAP], 1, "no_candidate"), ([CAP, grid], 2, "no_candidate"),
        ([INLINE + "\n" + grid], 1, "no_candidate"),
        ([CAP + "\n" + rules(655, 1)], 1, "no_candidate"),
        ([CAP + "\n" + CAP2 + "\n" + grid], 1, "ambiguous"),
        ([CAP + "\n" + rules(670) + "\n" + rules(610)], 1, "ambiguous"),
    ):
        check(pages, which, expected)
    for wrong_digest, page in (("", 2), ("0"*64, 2), (digest, True), (digest, 0), (digest, 3)):
        try:
            candidate(data, wrong_digest, page)
        except ValueError:
            pass
        else:
            raise AssertionError("unverified input accepted")
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / "fixture.pdf"
        path.write_bytes(data)
        output = subprocess.check_output(
            [sys.executable, "-m", "scripts.pdf_grid_on_demand", "--pdf", str(path),
             "--sha256", digest, "--physical-page", "2"]
        )
        assert json.loads(output) == hit
    print("synthetic: one structural candidate, six non-candidate scenarios, five invalid input cases; CLI also verified")


if __name__ == "__main__":
    main()
