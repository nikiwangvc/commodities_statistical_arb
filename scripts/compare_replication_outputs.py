"""Compare two replicate_pairs.py output dirs; only random UUIDs may differ."""
import sys, os, re, filecmp
UUID = re.compile(rb"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
a, b = sys.argv[1], sys.argv[2]
ok, n = True, 0
for root, _, files in os.walk(a):
    for f in sorted(files):
        if f == "manifest.json":   # run times, git commit, runner hash
            continue
        n += 1
        pa = os.path.join(root, f); pb = os.path.join(b, os.path.relpath(pa, a))
        if filecmp.cmp(pa, pb, shallow=False):
            print("IDENTICAL", os.path.relpath(pa, a)); continue
        same = UUID.sub(b"<uuid>", open(pa, "rb").read()) == UUID.sub(b"<uuid>", open(pb, "rb").read())
        ok &= same
        print("IDENTICAL-except-random-UUIDs" if same else "DIFF", os.path.relpath(pa, a))
print(f"{n} files:", "ALL_EQUIVALENT" if ok else "NOT_EQUIVALENT")
