"""Search official zhCN text in the local WoW client's data tables (read-only).

Decodes the locale-specific DB2 tables from the local CASC storage and prints
every hit with its neighbouring strings, so a name or mechanic can be checked
against the client's own text (Encounter Journal, spell names and descriptions).

    python3 tools/wow_client_grep.py 活性黄金 活化黄金
    python3 tools/wow_client_grep.py --exact 挣扎
    python3 tools/wow_client_grep.py --spell-id 265773,642,871
    python3 tools/wow_client_grep.py --client "/Applications/World of Warcraft" 蛇之风

The client is only opened for reading; decoded tables are cached per build in
the system temp directory. Background and limits: docs/wow-client.md.
"""
import argparse
import collections
import json
import os
import re
import struct
import sys
import tempfile
import zlib
from pathlib import Path

DEFAULT_CLIENT = Path('/Applications/World of Warcraft')
DEFAULT_CACHE = Path(tempfile.gettempdir())/'wow-client-grep'
MAX_FILE = 64 << 20          # skip encoded files larger than this
NO_NAME_HASH = 0x10000000    # root block flag: no name-hash array
ZHCN = 0x40                  # root locale flag for zhCN
SPELL_NAME_FDID = 1990283    # SpellName.db2: ID -> Name_lang


def read_build_info(client):
    """The active row of ``.build.info`` as a dict."""
    lines = (Path(client)/'.build.info').read_text(encoding='utf-8').splitlines()
    header = [h.split('!')[0] for h in lines[0].split('|')]
    rows = [dict(zip(header, ln.split('|'))) for ln in lines[1:] if ln]
    return next((r for r in rows if r.get('Active') == '1'), rows[0])


class Casc:
    def __init__(self, client: Path):
        self.client = client
        self.data = client/'Data'
        self.info = read_build_info(client)
        cfg = self._config(self.info['Build Key'])
        self.idx = self._indices()
        self._handles = {}
        self.enc = self._encoding(self.read(bytes.fromhex(cfg['encoding'][1])))
        self.root = self._root(self.read(self.enc[bytes.fromhex(cfg['root'][0])]))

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

    def read(self, ekey, stats=None):
        archive, offset, size = self.idx[ekey[:9]]
        fh = self._handles.get(archive)
        if fh is None:
            fh = self._handles[archive] = open(self.data/'data'/f'data.{archive:03d}', 'rb')
        fh.seek(offset)
        return _blte(fh.read(size)[30:], stats)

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

    def entries(self, fdid):
        """Return [(locale flags, ckey)] root entries for one FileDataID."""
        return [(loc, ckey) for f, loc, ckey in self.root if f == fdid]

    def read_fdid(self, fdid, locale=ZHCN, stats=None):
        """Decode one file, preferring the root entry tagged with ``locale``."""
        candidates = sorted(self.entries(fdid), key=lambda e: not e[0] & locale)
        for _, ckey in candidates:
            ekey = self.enc.get(ckey)
            if ekey and self.local_size(ekey):
                return self.read(ekey, stats)
        raise KeyError(f'fdid {fdid} is not present in the local client')

    def localized_db2(self, stats=None):
        """Yield (fdid, locale flags, bytes) for every locally present locale-specific DB2.

        Tables that fail to decode are counted in ``stats['failed']`` and reported
        on stderr instead of being dropped silently.
        """
        stats = stats if stats is not None else _new_stats()
        shared = collections.Counter(loc for _, loc, _ in self.root).most_common(1)[0][0]
        for fdid, locale, ckey in self.root:
            ekey = self.enc.get(ckey) if locale != shared else None
            size = ekey and self.local_size(ekey)
            if not size or size > MAX_FILE:
                continue
            local = _new_stats()
            try:
                blob = self.read(ekey, local)
            except (zlib.error, AssertionError, struct.error, ValueError) as exc:
                stats['failed'].append((fdid, f'{type(exc).__name__}: {exc}'))
                print(f'warning: fdid={fdid} locale={locale:#x} not decoded: {type(exc).__name__}: {exc}',
                      file=sys.stderr)
                continue
            if blob[:3] == b'WDC':                # count encrypted blocks of DB2 tables only
                stats['encrypted_blocks'] += local['encrypted_blocks']
                stats['encrypted_bytes'] += local['encrypted_bytes']
                yield fdid, locale, blob


def _new_stats():
    return {'encrypted_blocks': 0, 'encrypted_bytes': 0, 'failed': []}


def _blte(b, stats=None):
    """Decode a BLTE stream.

    Encrypted ('E') blocks are replaced by zeros of the block's declared decoded
    size, so every later byte keeps its real offset in the file. Encrypted
    content is usually unreleased; the zeroed bytes read as empty strings and
    zero IDs. Counts go to ``stats`` when given.
    """
    assert b[:4] == b'BLTE', 'not a BLTE stream'
    header = struct.unpack_from('>I', b, 4)[0]
    if header == 0:
        chunks, pos = [(len(b) - 8, None)], 8
    else:
        n = int.from_bytes(b[9:12], 'big')
        chunks = [struct.unpack_from('>II', b, 12 + i * 24) for i in range(n)]
        pos = header
    out = []
    for size, decoded in chunks:
        chunk, pos = b[pos:pos + size], pos + size
        mode = chunk[:1]
        if mode == b'N':
            out.append(chunk[1:])
        elif mode == b'Z':
            out.append(zlib.decompress(chunk[1:]))
        elif mode == b'E':
            if decoded is None:
                raise ValueError('encrypted single-block BLTE: decoded size unknown')
            out.append(bytes(decoded))
            if stats is not None:
                stats['encrypted_blocks'] += 1
                stats['encrypted_bytes'] += decoded
        else:
            raise ValueError(f'unsupported BLTE block mode {mode!r}')
    return b''.join(out)


# --- DB2 (WDC3/WDC4/WDC5) ------------------------------------------------

def db2_strings(blob, field=0):
    """Map record ID -> string of one inline string field of a WDC3+ table.

    Supports tables with an ID list and/or copy table (e.g. SpellName). Records
    of encrypted sections (non-zero TACT key, zero-filled by ``_blte``) are
    skipped. Sparse (offset-map) tables are not supported.
    """
    magic = blob[:4]
    if magic not in (b'WDC3', b'WDC4', b'WDC5'):
        raise ValueError(f'unsupported DB2 format {magic!r}')
    base = 136 if magic == b'WDC5' else 4      # WDC5 adds version + 128-byte schema string
    (record_count, field_count, record_size, _string_size, _table_hash, _layout_hash,
     _min_id, _max_id, _locale) = struct.unpack_from('<9I', blob, base)
    flags, id_index = struct.unpack_from('<HH', blob, base + 36)
    (_total_fields, _bitpacked, _lookup, storage_size, common_size, pallet_size,
     section_count) = struct.unpack_from('<7I', blob, base + 40)
    if flags & 1:
        raise ValueError('sparse (offset-map) DB2 tables are not supported')
    pos = base + 68
    sections = []
    for _ in range(section_count):
        (tact_key, offset, count, string_size, _records_end, id_size, rel_size,
         map_count, copy_count) = struct.unpack_from('<QIIIIIIII', blob, pos)
        sections.append(dict(key=tact_key, offset=offset, count=count, strings=string_size,
                             ids=id_size, copies=copy_count, rel=rel_size, maps=map_count))
        pos += 40
    pos += 4 * field_count                     # field structure (size, offset)
    storage = [struct.unpack_from('<HHII', blob, pos + 24 * i) for i in range(field_count)]
    bit_offset, _bits, _extra, compression = storage[field]
    if compression != 0 or bit_offset % 8:
        raise ValueError(f'field {field} is not an inline byte-aligned field')
    field_byte = bit_offset // 8

    # String offsets are relative to the field position in a virtual buffer of
    # all sections' records followed by all sections' string tables.
    total_records = sum(s['count'] for s in sections)
    strings = b''.join(blob[s['offset'] + s['count'] * record_size:
                            s['offset'] + s['count'] * record_size + s['strings']] for s in sections)
    out, seen = {}, 0
    for s in sections:
        start = s['offset']
        id_pos = start + s['count'] * record_size + s['strings']
        if s['key'] and not any(blob[start:id_pos]):
            seen += s['count']                 # encrypted, not decryptable locally
            continue
        if s['ids']:
            ids = struct.unpack_from(f'<{s["ids"] // 4}I', blob, id_pos)
        else:
            ids = [struct.unpack_from('<I', blob, start + i * record_size + id_index * 4)[0]
                   for i in range(s['count'])]  # inline ID, assumes uncompressed 4-byte fields
        for i in range(s['count']):
            value = struct.unpack_from('<I', blob, start + i * record_size + field_byte)[0]
            at = (seen + i) * record_size + field_byte + value - total_records * record_size
            if 0 <= at < len(strings):
                out[ids[i]] = strings[at:strings.find(b'\0', at)].decode('utf-8', 'replace')
        copy_pos = id_pos + s['ids']
        for k in range(s['copies']):
            new, src = struct.unpack_from('<II', blob, copy_pos + 8 * k)
            if src in out:
                out[new] = out[src]
        seen += s['count']
    return out


# --- decoded-table cache ---------------------------------------------------

class TableCache:
    """Decoded locale DB2 tables on disk, one directory per client build.

    Layout: ``<root>/<build key>/<fdid>-<locale>.db2`` plus ``manifest.json``,
    written only after a complete scan. A new client build gets a new key, so
    stale tables are never reused. Lives in the system temp directory by
    default, outside the repository and data/.
    """

    def __init__(self, root, client):
        self.client = client
        self.dir = Path(root)/read_build_info(client)['Build Key']
        self.manifest = self.dir/'manifest.json'
        self._casc = None

    @property
    def casc(self):
        if self._casc is None:
            self._casc = Casc(self.client)
        return self._casc

    def info(self):
        if self.manifest.exists():
            return json.loads(self.manifest.read_text(encoding='utf-8'))['info']
        return self.casc.info

    def tables(self, stats):
        if self.manifest.exists():
            meta = json.loads(self.manifest.read_text(encoding='utf-8'))
            for key in ('encrypted_blocks', 'encrypted_bytes'):
                stats[key] += meta['stats'][key]
            stats['failed'] += [tuple(f) for f in meta['stats']['failed']]
            for fdid, locale in meta['tables']:
                yield fdid, locale, (self.dir/f'{fdid}-{locale}.db2').read_bytes()
            return
        self.dir.mkdir(parents=True, exist_ok=True)
        local = _new_stats()
        listed = []
        for fdid, locale, blob in self.casc.localized_db2(local):
            _atomic_write(self.dir/f'{fdid}-{locale}.db2', blob)
            listed.append([fdid, locale])
            yield fdid, locale, blob
        for key in ('encrypted_blocks', 'encrypted_bytes'):
            stats[key] += local[key]
        stats['failed'] += local['failed']
        _atomic_write(self.manifest, json.dumps(
            {'info': self.casc.info, 'stats': local, 'tables': listed}, ensure_ascii=False).encode())

    def read_fdid(self, fdid, stats):
        if self.manifest.exists():
            listed = json.loads(self.manifest.read_text(encoding='utf-8'))['tables']
            hits = sorted((loc for f, loc in listed if f == fdid), key=lambda loc: not loc & ZHCN)
            if hits:
                return (self.dir/f'{fdid}-{hits[0]}.db2').read_bytes()
        return self.casc.read_fdid(fdid, stats=stats)


def _atomic_write(path, data):
    tmp = path.with_name(path.name + f'.{os.getpid()}.tmp')
    tmp.write_bytes(data)
    os.replace(tmp, path)


# --- output helpers --------------------------------------------------------

def _context(blob, start, end, width):
    """Return the strings around blob[start:end], cut on UTF-8 boundaries."""
    lo, hi = max(0, start - width), min(len(blob), end + width)
    while lo < start and blob[lo] & 0xC0 == 0x80:
        lo += 1
    while end < hi < len(blob) and blob[hi] & 0xC0 == 0x80:
        hi -= 1
    return [c.decode('utf-8', 'replace') for c in blob[lo:hi].split(b'\0') if c]


def _pattern(needle, exact):
    pat = re.escape(needle)
    return re.compile(b'(?<=\0)' + pat + b'(?=\0)' if exact else pat)


def _report(stats):
    if stats['encrypted_blocks']:
        print(f"note: {stats['encrypted_blocks']} encrypted BLTE blocks in the decoded tables zero-filled "
              f"({stats['encrypted_bytes']} bytes, usually unreleased content)", file=sys.stderr)
    if stats['failed']:
        print(f"warning: {len(stats['failed'])} files could not be decoded: "
              + ', '.join(str(f) for f, _ in stats['failed']), file=sys.stderr)


def _spell_ids(text):
    try:
        return [int(x) for x in text.split(',') if x.strip()]
    except ValueError:
        raise argparse.ArgumentTypeError(f'expected comma-separated spell IDs, got {text!r}')


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('needles', nargs='*', help='UTF-8 text to search for')
    ap.add_argument('--client', type=Path, default=DEFAULT_CLIENT, help=f'WoW install root (default: {DEFAULT_CLIENT})')
    ap.add_argument('--context', type=int, default=160, help='bytes of context on each side (default: 160)')
    ap.add_argument('--exact', action='store_true',
                    help='match whole strings only (NUL on both sides), not substrings')
    ap.add_argument('--spell-id', type=_spell_ids, action='extend', default=[], metavar='N[,N...]',
                    help=f'print the official name of these spell IDs (SpellName, fdid {SPELL_NAME_FDID})')
    ap.add_argument('--cache-dir', type=Path, default=DEFAULT_CACHE,
                    help=f'decoded-table cache, one subdirectory per client build (default: {DEFAULT_CACHE})')
    ap.add_argument('--no-cache', action='store_true', help='decode from the client every time')
    args = ap.parse_args(argv)
    if not args.needles and not args.spell_id:
        ap.error('give text to search for and/or --spell-id')

    if args.no_cache:
        casc = Casc(args.client)
        info, scan, read_fdid = casc.info, casc.localized_db2, lambda f, st: casc.read_fdid(f, stats=st)
    else:
        cache = TableCache(args.cache_dir, args.client)
        info, scan, read_fdid = cache.info(), cache.tables, cache.read_fdid
        print(f'cache {cache.dir}', file=sys.stderr)
    print(f"client {info.get('Version')} branch={info.get('Branch')}", file=sys.stderr)
    stats = _new_stats()
    status = 0
    if args.spell_id:
        names = db2_strings(read_fdid(SPELL_NAME_FDID, stats))
        for sid in args.spell_id:
            name = names.get(sid)
            print(f'spell {sid}\t{name if name is not None else "<not found>"}\tfdid={SPELL_NAME_FDID}')
            status = status or (name is None)
    if args.needles:
        needles = [n.encode() for n in args.needles]
        patterns = {n: _pattern(n, args.exact) for n in needles}
        found = collections.Counter()
        tables = 0
        for fdid, locale, blob in scan(stats):
            tables += 1
            for needle in needles:
                for m in patterns[needle].finditer(blob):
                    found[needle] += 1
                    ctx = _context(blob, m.start(), m.end(), args.context)
                    print(f'fdid={fdid} locale={locale:#x} @{m.start()} {needle.decode()}: {ctx}')
        print(f"scanned {tables} DB2 tables{' (exact)' if args.exact else ''}; hits: "
              + ', '.join(f'{n.decode()}={found[n]}' for n in needles), file=sys.stderr)
    _report(stats)
    return status


if __name__ == '__main__':
    sys.exit(main())
