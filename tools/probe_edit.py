"""Run the FL27 P0 experiment entirely in a new local working directory."""

import argparse
import hashlib
import json
import struct
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from fl27.formats.edit import Edit, catching, change_catching, import_observed_record, locate


def digest(data):
    return hashlib.sha256(data).hexdigest()


def save_copy(folder, name, blob):
    target = folder / name / "EDIT00000000"
    target.parent.mkdir()
    with target.open("xb") as stream:
        stream.write(blob)
    if target.read_bytes() != blob:
        raise ValueError(f"Bản sao sai hash: {target}")
    return target


BASELINE_HASH = "0b96a7702aae5da5e2dcedca0ee2bec079c27d908dfc5847f677a059bc08dbb0"


def probe(source, sample=None):
    root = ROOT / "data" / "p0"
    root.mkdir(parents=True, exist_ok=True)
    folder = Path(tempfile.mkdtemp(prefix="run-", dir=root))
    blob = source.read_bytes()
    copy = save_copy(folder, "original", blob)
    edit = Edit.unpack(copy.read_bytes())
    if edit.pack() != blob:
        raise ValueError("Round-trip không khớp.")
    at = locate(edit.data, 91818)
    report = {
        "source": str(source.resolve()), "source_sha256": digest(blob),
        "container_bytes": len(blob), "data_bytes": len(edit.data),
        "data_sha256": digest(edit.data), "roundtrip_byte_identical": True,
        "active_player_records": struct.unpack_from("<H", edit.data, 0x60)[0],
        "player_id": 91818, "record_offset": at, "game_validation": "pending",
    }
    if sample is not None:
        if digest(blob) != BASELINE_HASH:
            raise ValueError("Chế độ mẫu ghép yêu cầu bản gốc P0 đã ghi hash.")
        sample_blob = sample.read_bytes()
        donor = Edit.unpack(sample_blob)
        if donor.pack() != sample_blob:
            raise ValueError("Round-trip của mẫu 83 thất bại.")
        candidate = import_observed_record(edit, donor)
        path = save_copy(folder, "catching-83", candidate.pack())
        checked = Edit.unpack(path.read_bytes())
        if checked != candidate or catching(checked.data, locate(checked.data, 91818)) != 83:
            raise ValueError("Không đọc lại được bản 83.")
        reverted = change_catching(checked, 91818, 83, 82)
        back = save_copy(folder, "catching-82", reverted.pack())
        if Edit.unpack(back.read_bytes()) != reverted:
            raise ValueError("Không đọc lại được bản 82.")
        report.update(status="sample_based_candidates_verified_offline",
                      sample_sha256=digest(sample_blob), candidate_sha256=digest(path.read_bytes()),
                      reverted_ability_sha256=digest(back.read_bytes()),
                      donor_other_data_bytes_different=sum(a != b for a, b in zip(donor.data, checked.data)),
                      restoration_copy_sha256=digest(copy.read_bytes()))
    elif at is None:
        report["status"] = "needs_game_created_record"
    else:
        before = catching(edit.data, at)
        report.update(before=before, ability_override=bool(edit.data[at + 0x2E] & 0x80))
        if before in (82, 83) and report["ability_override"]:
            after = 83 if before == 82 else 82
            changed = change_catching(edit, 91818, before, after)
            path = save_copy(folder, f"catching-{after}", changed.pack())
            checked = Edit.unpack(path.read_bytes())
            if checked != changed or change_catching(checked, 91818, after, before).pack() != blob:
                raise ValueError("Kiểm tra bản chỉnh hoặc khôi phục thất bại.")
            report.update(status="candidate_verified_offline", after=after,
                          candidate_sha256=digest(path.read_bytes()), restored_byte_identical=True)
        else:
            report["status"] = "unexpected_baseline_or_override_flag"
    if digest(source.read_bytes()) != report["source_sha256"]:
        raise ValueError("Tệp nguồn đã thay đổi trong khi kiểm tra.")
    report_path = folder / "report.json"
    report_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(report_path)
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Kiểm tra P0 trên bản sao EDIT.")
    parser.add_argument("source", type=Path)
    parser.add_argument("--sample", type=Path, help="Bản sao do game lưu sau khi đổi Stejskal lên 83.")
    try:
        args = parser.parse_args()
        probe(args.source, args.sample)
    except (OSError, ValueError) as exc:
        parser.exit(2, f"Lỗi: {exc}\n")
