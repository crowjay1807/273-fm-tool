import struct
import unittest
from dataclasses import replace

from fl27.formats.edit import (
    ABILITY_FIELDS, OBSERVED_83, CAPACITY, DATA_SIZE, STRIDE, TABLE_START, Edit, _stream,
    catching, change_catching, import_observed_record, locate,
)


def fixture():
    data = bytearray(DATA_SIZE)
    struct.pack_into("<H", data, 0x60, 2)
    for i, pid in enumerate((91818, 7511)):
        at = TABLE_START + STRIDE * i
        struct.pack_into("<I", data, at, pid)
        struct.pack_into("<H", data, at + 30, (82 << 5) | 0xA01F)
        data[at + 46] = 0x80
    meta = bytearray(208)
    struct.pack_into("<4I", meta, 64, len(data), 3, 5, 1)
    meta[144:148] = b"EDIT"
    meta[176:197] = b"SP Football Life 2027"
    return Edit(bytes(range(64)) * 5, bytes(meta), b"hello", b"abc", bytes(data), b"X\0")


class EditTests(unittest.TestCase):
    def test_reference_stream_and_partial_word(self):
        expected = bytes.fromhex("4917363bdbb9c25670a51787bb1cbbe1f82ce800c6ba8d5c5e4839396ed0b9d7")
        for n in range(33):
            self.assertEqual(_stream(bytes(n), bytes(range(64))), expected[:n])

    def test_roundtrip_with_control_player(self):
        edit = fixture()
        baseline = edit.pack()
        self.assertEqual(Edit.unpack(baseline), edit)
        changed = Edit.unpack(change_catching(edit, 91818, 82, 83).pack())
        at = locate(edit.data, 91818)
        self.assertEqual(catching(changed.data, at), 83)
        expected = bytearray(edit.data)
        expected[at + 30] ^= 0x20
        self.assertEqual(changed, replace(edit, data=bytes(expected)))
        self.assertEqual(change_catching(changed, 91818, 83, 82).pack(), baseline)

    def test_missing_duplicate_and_invalid_count(self):
        edit = fixture()
        with self.assertRaises(ValueError):
            change_catching(edit, 1, 82, 83)
        data = bytearray(edit.data)
        struct.pack_into("<I", data, TABLE_START + STRIDE, 91818)
        with self.assertRaises(ValueError):
            locate(data, 91818)
        struct.pack_into("<H", data, 0x60, CAPACITY + 1)
        with self.assertRaises(ValueError):
            locate(data, 91818)

    def test_guarded_edits(self):
        edit = fixture()
        for before, after in ((81, 83), (82, 100), (39, 83)):
            with self.assertRaises(ValueError):
                change_catching(edit, 91818, before, after)
        data = bytearray(edit.data)
        data[TABLE_START + 46] = 0
        with self.assertRaises(ValueError):
            change_catching(replace(edit, data=bytes(data)), 91818, 82, 83)

    def test_import_preserves_unknown_bytes_and_rejects_other_edits(self):
        baseline = replace(fixture(), data=bytes(DATA_SIZE))
        data = bytearray(baseline.data)
        data[96] = 1
        struct.pack_into("<I", data, TABLE_START, 91818)
        data[TABLE_START + 46] = 128
        data[TABLE_START + 200] = 37
        data[-1] = 42
        for (offset, shift), value in zip(ABILITY_FIELDS, OBSERVED_83, strict=True):
            at = TABLE_START + offset
            word = struct.unpack_from("<H", data, at)[0]
            struct.pack_into("<H", data, at, (word & ~(127 << shift)) | (value << shift))
        donor = replace(baseline, data=bytes(data))
        result = import_observed_record(baseline, donor)
        data[-1] = 0
        self.assertEqual(result.data, data)
        with self.assertRaises(ValueError):
            import_observed_record(baseline, change_catching(donor, 91818, 83, 81))

    def test_bad_container(self):
        blob = fixture().pack()
        for bad in (blob[:100], blob[:-1], blob + b"x", bytes(528)):
            with self.assertRaises(ValueError):
                Edit.unpack(bad)
