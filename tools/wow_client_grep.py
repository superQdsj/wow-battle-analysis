"""Search official zhCN text in the local WoW client's data tables (read-only).

Decodes the locale-specific DB2 tables from the local CASC storage and prints
every hit with its neighbouring strings, so a name or mechanic can be checked
against the client's own text (Encounter Journal, spell names and descriptions).

    python3 tools/wow_client_grep.py 活性黄金 活化黄金
    python3 tools/wow_client_grep.py --client "/Applications/World of Warcraft" 蛇之风

The client is only opened for reading. Background and limits: docs/wow-client.md.
"""
import argparse
import collections
import re
import struct
import sys
import zlib
from pathlib import Path

DEFAULT_CLIENT = Path('/Applications/World of Warcraft')
MAX_FILE = 64 << 20          # skip encoded files larger than this
NO_NAME_HASH = 0x10000000    # root block flag: no name-hash array


class Casc:
    def __init__(self, client: Path):
        self.client = client
        self.data = client/'Data'
        self.info = self._build_info()
        cfg = self._config(self.info['Build Key'])
        self.idx = self._indices()
        self._handles = {}
        self.enc = self._encoding(self.read(bytes.fromhex(cfg['encoding'][1])))
        self.root = self._root(self.read(self.enc[bytes.fromhex(cfg['root'][0])]))

    def _build_info(self):
        lines = (self.client/'.build.info').read_text(encoding='utf-8').splitlines()
        header = [h.split('!')[0] for h in lines[0].split('|')]
        rows = [dict(zip(header, ln.split('|'))) for ln in lines[1:] if ln]
        return next((r for r in rows if r.get('Active') == '1'), rows[0])

    def _config(self, key):
        cfg = {}
        for ln in (self.data/'config'/key[:2]/key[2:4]/key).read_text(encoding='utf-8').splitlines():
            if '=' in ln:
                k, v = ln.split('=', 1)
                cfg[k.strip()] = v.split()
        return cfg

    def _indices(self):
        latest = {}
        for f in (self.data/'data').glob('*.idx'):
            if len(f.name) == 14:
                bucket, version = int(f.name[:2], 16), int(f.name[2:10], 16)
                if bucket not in latest or version > latest[bucket][0]:
                    latest[bucket] = (version, f)
        idx = {}
        for _, f in latest.values():
            buf = f.read_bytes()
            pos = (8 + struct.unpack_from('<I', buf, 0)[0] + 15) & ~15
            size = struct.unpack_from('<I', buf, pos)[0]
            pos += 8
            for o in range(pos, pos + size, 18):
                v = int.from_bytes(buf[o + 9:o + 14], 'big')
                idx.setdefault(buf[o:o + 9], (v >> 30, v & 0x3FFFFFFF, struct.unpack_from('<I', buf, o + 14)[0]))
        return idx

    def read(self, ekey):
        archive, offset, size = self.idx[ekey[:9]]
        fh = self._handles.get(archive)
        if fh is None:
            fh = self._handles[archive] = open(self.data/'data'/f'data.{archive:03d}', 'rb')
        fh.seek(offset)
        return _blte(fh.read(size)[30:])

    def local_size(self, ekey):
        entry = self.idx.get(ekey[:9])
        return entry[2] if entry else None

    @staticmethod
    def _encoding(b):
        ck, ek = b[3], b[4]
        page = struct.unpack_from('>H', b, 5)[0] * 1024
        count = struct.unpack_from('>I', b, 9)[0]
        pos = 22 + struct.unpack_from('>I', b, 18)[0] + count * 32
        out = {}
        for p in range(count):
            o, end = pos + p * page, pos + (p + 1) * page
            while o < end and b[o]:
                out[b[o + 6:o + 6 + ck]] = b[o + 6 + ck:o + 6 + ck + ek]
                o += 6 + ck + ek * b[o]
        return out

    @staticmethod
    def _root(b):
        pos, version, files = 0, 0, []
        if b[:4] == b'TSFM':
            header_size, version = struct.unpack_from('<II', b, 4)
            pos = header_size if header_size < 100 else 12
            version = version if header_size < 100 else 0
        while pos < len(b):
            if version >= 2:
                n, locale, f1, f2 = struct.unpack_from('<IIII', b, pos)
                flags = f1 | f2 | (b[pos + 16] << 17)
                pos += 17
            else:
                n, flags, locale = struct.unpack_from('<III', b, pos)
                pos += 12
            deltas = struct.unpack_from(f'<{n}i', b, pos)
            pos += 4 * n
            fdid = -1
            for i, d in enumerate(deltas):
                fdid += 1 + d
                files.append((fdid, locale, b[pos + i * 16:pos + i * 16 + 16]))
            pos += 16 * n + (0 if flags & NO_NAME_HASH else 8 * n)
        return files

    def localized_db2(self):
        """Yield (fdid, locale flags, bytes) for every locally present locale-specific DB2."""
        shared = collections.Counter(loc for _, loc, _ in self.root).most_common(1)[0][0]
        for fdid, locale, ckey in self.root:
            ekey = self.enc.get(ckey) if locale != shared else None
            size = ekey and self.local_size(ekey)
            if not size or size > MAX_FILE:
                continue
            try:
                blob = self.read(ekey)
            except (zlib.error, AssertionError, struct.error):
                continue
            if blob[:3] == b'WDC':
                yield fdid, locale, blob


def _blte(b):
    assert b[:4] == b'BLTE', 'not a BLTE stream'
    header = struct.unpack_from('>I', b, 4)[0]
    if header == 0:
        chunks, pos = [len(b) - 8], 8
    else:
        n = int.from_bytes(b[9:12], 'big')
        chunks, pos = [struct.unpack_from('>I', b, 12 + i * 24)[0] for i in range(n)], header
    out = []
    for size in chunks:
        chunk, pos = b[pos:pos + size], pos + size
        mode = chunk[:1]
        if mode == b'N':
            out.append(chunk[1:])
        elif mode == b'Z':
            out.append(zlib.decompress(chunk[1:]))
        # 'E' (encrypted) and 'F' (frame) chunks are skipped
    return b''.join(out)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('needles', nargs='+', help='UTF-8 text to search for')
    ap.add_argument('--client', type=Path, default=DEFAULT_CLIENT, help=f'WoW install root (default: {DEFAULT_CLIENT})')
    ap.add_argument('--context', type=int, default=160, help='bytes of context on each side (default: 160)')
    args = ap.parse_args(argv)

    casc = Casc(args.client)
    print(f"client {casc.info.get('Version')} branch={casc.info.get('Branch')}", file=sys.stderr)
    needles = [n.encode() for n in args.needles]
    found = collections.Counter()
    tables = 0
    for fdid, locale, blob in casc.localized_db2():
        tables += 1
        for needle in needles:
            for m in re.finditer(re.escape(needle), blob):
                found[needle] += 1
                ctx = blob[max(0, m.start() - args.context):m.end() + args.context].split(b'\0')
                ctx = [c.decode('utf-8', 'replace') for c in ctx if c]
                print(f'fdid={fdid} locale={locale:#x} @{m.start()} {needle.decode()}: {ctx}')
    print(f'scanned {tables} DB2 tables; hits: '
          + ', '.join(f'{n.decode()}={found[n]}' for n in needles), file=sys.stderr)


if __name__ == '__main__':
    main()
