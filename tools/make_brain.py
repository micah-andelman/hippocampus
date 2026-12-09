"""Pack the brain surface the app draws into hippocampus/brain.bin.

The surface is "fsaverage5", the average of 40 people's MRI scans, from the FreeSurfer project
(https://surfer.nmr.mgh.harvard.edu). The four source files are the copies the nilearn project ships
(nilearn/datasets/data/fsaverage5): pial_left, pial_right, sulc_left and sulc_right, each a .gii.gz.

    python tools/make_brain.py pial_left.gii.gz pial_right.gii.gz sulc_left.gii.gz sulc_right.gii.gz

The packed file: "HBRN", vertex count, triangle count (uint32 each), millimetres per step (float32),
then every vertex as three int16 steps (right, forward, up), every vertex's groove depth as an int8
(positive is deep in a groove), a pad byte if needed, and every triangle as three uint16 vertex numbers.
"""
import base64, gzip, re, struct, sys, zlib
from pathlib import Path


def arrays(path):
    text = gzip.open(path).read().decode()
    out = []
    for attrs, body in re.findall(r"<DataArray(.*?)>.*?<Data>(.*?)</Data>", text, re.S):
        kind = re.search(r'DataType="(\w+)"', attrs).group(1)
        raw = zlib.decompress(base64.b64decode(body))
        code = {"NIFTI_TYPE_FLOAT32": "f", "NIFTI_TYPE_INT32": "i"}[kind]
        out.append(struct.unpack(f"<{len(raw) // 4}{code}", raw))
    return out


def main(pial_left, pial_right, sulc_left, sulc_right):
    points, triangles, depth = [], [], []
    for pial, sulc in ((pial_left, sulc_left), (pial_right, sulc_right)):
        xyz, tri = arrays(pial)
        base = len(points) // 3
        points += xyz
        triangles += [i + base for i in tri]
        depth += arrays(sulc)[0]
    count = len(points) // 3
    assert count < 65536 and len(depth) == count
    step = max(abs(v) for v in points) / 32767
    body = struct.pack("<4sIIf", b"HBRN", count, len(triangles) // 3, step)
    body += struct.pack(f"<{len(points)}h", *(round(v / step) for v in points))
    body += struct.pack(f"<{count}b", *(max(-127, min(127, round(v * 60))) for v in depth))
    body += b"\0" * (len(body) % 2)
    body += struct.pack(f"<{len(triangles)}H", *triangles)
    target = Path(__file__).resolve().parent.parent / "hippocampus" / "brain.bin"
    target.write_bytes(body)
    print(f"{target.name}: {count} points, {len(triangles) // 3} triangles, {len(body)} bytes")


if __name__ == "__main__":
    main(*sys.argv[1:5])
