"""Unit tests for tools/wow_client_grep.py on synthetic data (no game client needed)."""
import importlib.util
from pathlib import Path
import struct
import unittest
import zlib

ROOT = Path(__file__).resolve().parent.parent
_spec = importlib.util.spec_from_file_location('wow_client_grep', ROOT/'tools'/'wow_client_grep.py')
grep = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(grep)


def blte(blocks):
    """Multi-block BLTE stream from (mode, payload, decoded size) triples."""
    table = b''.join(struct.pack('>II', 1 + len(p), size) + bytes(16) for _, p, size in blocks)
    header = 12 + len(table)
    return (b'BLTE' + struct.pack('>I', header) + b'\x0f' + len(blocks).to_bytes(3, 'big')
            + table + b''.join(mode + p for mode, p, _ in blocks))


def wdc5(sections):
    """Tiny WDC5 table with one inline string field, an ID list and a copy table.

    ``sections`` is a list of dicts: rows [(id, name)], copies [(new, src)],
    encrypted (bool: non-zero TACT key and all data zeroed, as _blte leaves it).
    """
    rs = 4
    total = sum(len(s['rows']) for s in sections)
    bodies, string_base, seen = [], 0, 0
    for s in sections:
        strings, records = b'\0', b''
        for i, (_, name) in enumerate(s['rows']):
            target = total * rs + string_base + len(strings)
            records += struct.pack('<I', target - (seen + i) * rs)
            strings += name.encode() + b'\0'
        ids = b''.join(struct.pack('<I', sid) for sid, _ in s['rows'])
        copies = b''.join(struct.pack('<II', *c) for c in s.get('copies', []))
        bodies.append((records, strings, ids, copies))
        string_base += len(strings)
        seen += len(s['rows'])
    head_size = 136 + 68 + 40 * len(sections) + 4 + 24
    out, offset = [], head_size
    for s, (records, strings, ids, copies) in zip(sections, bodies):
        out.append(struct.pack('<QIIIIIIII', 0xABCD if s.get('encrypted') else 0, offset,
                               len(s['rows']), len(strings), 0, len(ids), 0, 0, len(s.get('copies', []))))
        offset += len(records) + len(strings) + len(ids) + len(copies)
    header = (b'WDC5' + struct.pack('<I', 5) + bytes(128)
              + struct.pack('<9I', total, 1, rs, string_base, 0, 0, 0, 0, 0)
              + struct.pack('<HH', 4, 0)
              + struct.pack('<7I', 1, 0, 0, 24, 0, 0, len(sections)))
    meta = struct.pack('<hH', 0, 0) + struct.pack('<HHII3I', 0, 32, 0, 0, 0, 0, 0)
    data = b''
    for s, body in zip(sections, bodies):
        chunk = b''.join(body)
        data += bytes(len(chunk)) if s.get('encrypted') else chunk
    blob = header + b''.join(out) + meta + data
    assert len(header) + len(b''.join(out)) + len(meta) == head_size
    return blob


class BlteTests(unittest.TestCase):
    def test_encrypted_block_is_zero_filled_and_keeps_later_offsets(self):
        stats = grep._new_stats()
        data = grep._blte(blte([
            (b'N', b'head', 4),
            (b'E', b'\x08' + bytes(8) + b'\x04' + bytes(4) + b'S' + b'cipher', 10),
            (b'Z', zlib.compress('吐金'.encode()), 6),
        ]), stats)
        self.assertEqual(data, b'head' + bytes(10) + '吐金'.encode())
        self.assertEqual(data.index('吐金'.encode()), 14)
        self.assertEqual((stats['encrypted_blocks'], stats['encrypted_bytes']), (1, 10))

    def test_single_encrypted_block_without_size_is_an_error(self):
        with self.assertRaises(ValueError):
            grep._blte(b'BLTE' + bytes(4) + b'E' + bytes(20))

    def test_unknown_block_mode_is_an_error(self):
        with self.assertRaises(ValueError):
            grep._blte(blte([(b'F', b'frame', 5)]))


class Db2Tests(unittest.TestCase):
    def test_strings_by_id_across_sections_with_copy_table(self):
        blob = wdc5([
            {'rows': [(642, '圣盾术'), (871, '盾墙')], 'copies': [(9642, 642)]},
            {'rows': [(1, 'secret')], 'encrypted': True},
            {'rows': [(265773, '吐金')]},
        ])
        self.assertEqual(grep.db2_strings(blob),
                         {642: '圣盾术', 871: '盾墙', 9642: '圣盾术', 265773: '吐金'})

    def test_rejects_non_db2(self):
        with self.assertRaises(ValueError):
            grep.db2_strings(b'BLTE' + bytes(300))


class MatchTests(unittest.TestCase):
    def test_exact_matches_whole_strings_only(self):
        blob = '\0挣扎\0挣扎吧\0被困时挣扎\0'.encode()
        self.assertEqual(len(grep._pattern('挣扎'.encode(), exact=True).findall(blob)), 1)
        self.assertEqual(len(grep._pattern('挣扎'.encode(), exact=False).findall(blob)), 3)

    def test_context_does_not_cut_utf8_characters(self):
        blob = '\0活性黄金\0吐金\0熔化的黄金\0'.encode()
        start = blob.index('吐金'.encode())
        for width in range(1, 12):
            ctx = grep._context(blob, start, start + len('吐金'.encode()), width)
            self.assertTrue(all('�' not in c for c in ctx), (width, ctx))
            self.assertIn('吐金', ctx)


if __name__ == '__main__':
    unittest.main()
