"""PES PC EDIT container and narrow, fixed-size changes for the P0 probe."""

import struct
from dataclasses import dataclass, replace

import numpy as np


MASTER = bytes.fromhex(
    "cef798b8718231b5325dfbc7301ba4adf84fd4d85c4b0e6b4f3eac61f22815c9"
    "0c43105597c13f00d3674f3b63731f9d28e479b733331366b87109925e902c05"
)
DATA_SIZE = 10995800
TABLE_START = 0x7C
STRIDE = 312
CAPACITY = 30000


def _rotate(value, count):
    return (value >> count) | (value << (32 - count))


def _stream(data, key):
    """MT init_by_array followed by the PES five-word mixing schedule."""
    if not data:
        return b""
    count = (len(data) + 3) // 4
    rng = np.random.RandomState(np.frombuffer(key, dtype="<u4"))
    words = rng.randint(0, 2**32, count + 4, dtype=np.uint32)
    mask = words[4:].copy()
    if count > 4:
        for lag, rotation in enumerate((13, 6, 27, 10), 1):
            mask[4:] ^= _rotate(words[8-lag:count+4-lag], rotation)
    state = [int(n) for n in words[:4]]
    for i in range(min(count, 4)):
        nxt = int(words[i + 4])
        a, b, c, d = state
        mask[i] = nxt ^ a ^ b ^ c ^ d
        state = [_rotate(b, 15) & 0xffffffff, _rotate(c, 21) & 0xffffffff,
                 _rotate(d, 25) & 0xffffffff, _rotate(nxt, 13) & 0xffffffff]
    padded = data + bytes((-len(data)) % 4)
    return (np.frombuffer(padded, dtype="<u4") ^ mask).astype("<u4").tobytes()[:len(data)]


def _xor(a, b):
    return bytes(x ^ y for x, y in zip(a, b, strict=True))


def _header(data):
    reversed_key = b"".join(MASTER[i:i+8][::-1] for i in range(0, 64, 8))
    return _stream(data[:256], _xor(data[256:], reversed_key)) + data[256:]


def _key(header, section):
    key = struct.pack("<Q", section) * 8
    for i in range(0, 320, 64):
        key = _xor(key, header[i:i+64])
    return key


@dataclass(frozen=True)
class Edit:
    header: bytes
    metadata: bytes
    description: bytes
    logo: bytes
    data: bytes
    serial: bytes

    @classmethod
    def unpack(cls, blob):
        if len(blob) < 528:
            raise ValueError("Container EDIT bị cắt ngắn.")
        header = _header(blob[:320])
        metadata = _stream(blob[320:528], _key(header, 208))
        size, logo, description, serial = struct.unpack_from("<4I", metadata, 64)
        lengths = description, logo, size, serial * 2
        if 528 + sum(lengths) != len(blob) or size != DATA_SIZE:
            raise ValueError("Kích thước hoặc phiên bản EDIT chưa hỗ trợ.")
        if (metadata[144:176].rstrip(b"\0"), metadata[176:208].rstrip(b"\0")) != (
            b"EDIT", b"SP Football Life 2027"
        ):
            raise ValueError("Header không nhận diện được EDIT của FL27.")
        at = 528
        parts = []
        for i, length in enumerate(lengths):
            parts.append(_stream(blob[at:at+length], _key(header, i)))
            at += length
        return cls(header, metadata, *parts)

    def pack(self):
        sections = self.description, self.logo, self.data, self.serial
        encoded = [_header(self.header), _stream(self.metadata, _key(self.header, 208))]
        encoded.extend(_stream(section, _key(self.header, i)) for i, section in enumerate(sections))
        return b"".join(encoded)


def locate(data, player_id):
    if len(data) != DATA_SIZE:
        raise ValueError("Độ dài bảng EDIT chưa hỗ trợ.")
    count = struct.unpack_from("<H", data, 0x60)[0]
    if count > CAPACITY:
        raise ValueError("Số lượng cầu thủ vượt dung lượng bảng.")
    offsets = []
    for index in range(count):
        at = TABLE_START + STRIDE * index
        if struct.unpack_from("<I", data, at)[0] == player_id:
            offsets.append(at)
    if len(offsets) > 1:
        raise ValueError("ID trùng trong các bản ghi đang dùng.")
    return offsets[0] if offsets else None


def catching(data, at):
    return (struct.unpack_from("<H", data, at + 0x1E)[0] >> 5) & 127


def change_catching(edit, player_id, before, after):
    if not (40 <= before <= 99 and 40 <= after <= 99):
        raise ValueError("GK Catching phải nằm trong khoảng 40–99.")
    at = locate(edit.data, player_id)
    if at is None:
        raise ValueError("Cần mẫu bản ghi do game tạo cho ID này.")
    if not edit.data[at + 0x2E] & 0x80:
        raise ValueError("Bản ghi chưa bật cờ chỉnh thuộc tính.")
    if catching(edit.data, at) != before:
        raise ValueError("Chỉ số hiện tại khác giá trị dự kiến.")
    data = bytearray(edit.data)
    word = struct.unpack_from("<H", data, at + 0x1E)[0]
    struct.pack_into("<H", data, at + 0x1E, (word & ~(127 << 5)) | (after << 5))
    return replace(edit, data=bytes(data))


ABILITY_FIELDS = (
    (14, 0), (14, 7), (40, 0), (16, 0), (16, 7), (17, 6), (18, 5),
    (37, 6), (20, 0), (20, 7), (21, 6), (22, 5), (45, 5), (24, 0),
    (24, 7), (25, 6), (26, 5), (36, 0), (28, 0), (28, 7), (29, 6),
    (30, 5), (36, 7), (44, 6), (32, 0),
)
OBSERVED_83 = (52, 53, 56, 60, 67, 72, 50, 53, 54, 55, 69, 67, 80, 82, 77,
               69, 64, 55, 59, 56, 80, 83, 78, 82, 79)


def import_observed_record(baseline, sample):
    """Reproduce a first edit using the entire game-created slot from a paired save."""
    if locate(baseline.data, 91818) is not None:
        raise ValueError("Save gốc đã có bản ghi Stejskal.")
    count = struct.unpack_from("<H", baseline.data, 0x60)[0]
    donor_at = locate(sample.data, 91818)
    if count != 0 or struct.unpack_from("<H", sample.data, 0x60)[0] != 1 or donor_at != TABLE_START:
        raise ValueError("Mẫu P0 cần đúng một bản ghi mới cho Stejskal.")
    record = sample.data[donor_at:donor_at + STRIDE]
    if any(baseline.data[TABLE_START:TABLE_START + STRIDE]):
        raise ValueError("Slot đích chứa byte chưa biết.")
    if not record[46] & 0x80:
        raise ValueError("Mẫu chưa bật cờ chỉnh thuộc tính.")
    abilities = tuple((struct.unpack_from("<H", record, offset)[0] >> shift) & 127
                      for offset, shift in ABILITY_FIELDS)
    if abilities != OBSERVED_83:
        raise ValueError("Các chỉ số trên bản mẫu không khớp bộ đối chứng 82 → 83.")
    result = bytearray(baseline.data)
    struct.pack_into("<H", result, 0x60, 1)
    result[TABLE_START:TABLE_START + STRIDE] = record
    return replace(baseline, data=bytes(result))
