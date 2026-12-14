"""Player.bin to EDIT field conversion for the FL27 27.1.2 PC snapshot."""
import struct

from fl27.formats.edit import ABILITY_FIELDS
from fl27.vendor.rating import decode_playerbin_record

STYLES = ("None|Goal Poacher|Dummy Runner|Fox in the Box|Target Man|Creative Playmaker|"
          "Prolific Winger|Roaming Flank|Cross Specialist|Classic No. 10|Hole Player|Box-to-Box|"
          "The Destroyer|Orchestrator|Anchor Man|Offensive Full-back|Full-back Finisher|"
          "Defensive Full-back|Build Up|Extra Frontman|Offensive Goalkeeper|Defensive Goalkeeper").split("|")
STYLE_ORDER = (0,1,2,3,6,9,10,11,14,12,19,15,17,4,5,18,20,21,7,8,13,16)
FLAG_NAMES = ("Trickster|Mazing Run|Speeding Bullet|Incisive Run|Long Ball Expert|Early Cross|Long Ranger|"
              "Scissors Feint|Double Touch|Flip Flap|Marseille Turn|Sombrero|Cross Over Turn|Cut Behind & Turn|"
              "Scotch Move|Step On Ball Control|Heading|Long Range Drive|Chip Shot Control|Long Range Shooting|"
              "Knuckle Shot|Dipping Shot|Rising Shots|Acrobatic Finishing|Heel Trick|First-time Shot|One-touch Pass|"
              "Through Passing|Weighted Pass|Pinpoint Crossing|Outside Curler|Rabona|No Look Pass|Low Lofted Pass|"
              "GK Low Punt|GK High Punt|Long Throw|GK Long Throw|Penalty Specialist|GK Penalty Saver|Gamesmanship|"
              "Man Marking|Track Back|Interception|Acrobatic Clear|Captaincy|Super-sub|Fighting Spirit").split("|")
FLAG_BITS = (489,531,526,510,529,447,520,519,523,485,497,482,287,528,525,500,495,527,506,518,513,
             494,499,524,505,511,507,487,484,483,493,515,512,488,490,496,521,522,501,502,491,504,
             517,503,530,492,516,486)
GRADE_BITS = (333,335,337,339,341,343,345,347,349,372,352,354,356)
ABILITY_BITS = tuple((off*8+shift, 7) for off, shift in ABILITY_FIELDS)
CONDITION_BITS = ((126,2),(318,2),(252,3),(327,2))


def bits(row, start, width):
    at, shift = divmod(start, 8)
    size = (shift + width + 7) // 8
    return int.from_bytes(row[at:at+size], "little") >> shift & ((1 << width)-1)


def put(row, start, width, value):
    if not 0 <= value < 1 << width:
        raise ValueError(f"Giá trị {value} vượt trường {width} bit.")
    at, shift = divmod(start, 8)
    size = (shift + width + 7) // 8
    mask = ((1 << width)-1) << shift
    word = int.from_bytes(row[at:at+size], "little")
    row[at:at+size] = ((word & ~mask) | value << shift).to_bytes(size, "little")


def name_at(row, start, size):
    return row[start:start+size].partition(b"\0")[0].decode("utf8", "backslashreplace")


def from_cpk(row):
    pid = struct.unpack_from("<I", row, 8)[0]
    record = bytearray(312)
    for at in (0,4,240):
        struct.pack_into("<I", record, at, pid)
    rating = decode_playerbin_record(row, 0)
    for (at,width), val in zip(ABILITY_BITS, rating.abilities + rating.goalkeeping, strict=True):
        put(record, at, width, val)
    for at, grade in zip(GRADE_BITS, rating.position_grades, strict=True):
        put(record, at, 2, grade)
    for to, source, width in (
        (64,233,9),(126,454,2),(252,438,3),(318,462,2),(327,458,2),(269,434,4),
        (381,514,1),(382,509,1),(156,426,4),(188,430,4),(220,422,4),(279,123,5),
        (309,441,3),(312,448,3),(315,444,3),(284,451,3),(329,382,2),(331,480,2),(96,242,8)
    ):
        put(record, to, width, bits(row, source, width))
    put(record, 80, 8, bits(row,216,8)+100)
    put(record, 88, 8, bits(row,256,7)+30)
    put(record, 263, 6, bits(row,408,6)+15)
    style = bits(row,155,5)
    if style >= len(STYLE_ORDER):
        raise ValueError(f"Mã phong cách chưa hỗ trợ: {style}")
    put(record, 274, 5, STYLE_ORDER[style])
    for i, source in enumerate(FLAG_BITS):
        put(record, 383+i, 1, bits(row,source,1))
    for dest, source in ((54,251),(115,129),(176,190)):
        record[dest:dest+61] = row[source:source+61]
    return record


def effective(base, edit):
    if base is None or edit is None:
        return bytes(edit if base is None else base)
    merged = bytearray(base)
    groups = ((375, ABILITY_BITS + CONDITION_BITS), (351, ((269,4),)),
              (374, tuple((v,2) for v in GRADE_BITS)), (377, ((274,5),)),
              (376, tuple((i,1) for i in range(390,431))),
              (378, tuple((i,1) for i in range(383,390))),
              (287, ((64,16),(80,8),(88,8),(263,6),(381,1))))
    for flag, fields in groups:
        if bits(edit, flag, 1):
            for at, width in fields:
                put(merged, at, width, bits(edit,at,width))
    if bits(edit,255,1):
        merged[54:240] = edit[54:240]
    return bytes(merged)
