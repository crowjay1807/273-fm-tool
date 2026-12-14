import hashlib
import json
import os
import struct
import tempfile
import zlib
from collections import defaultdict
from dataclasses import dataclass, replace
from datetime import datetime, timezone
from pathlib import Path

from fl27.formats.edit import CAPACITY, STRIDE, TABLE_START, Edit
from fl27.players import ABILITY_BITS, CONDITION_BITS, STYLES, bits, effective, from_cpk, name_at, put
from fl27.transfers import (
    LEAGUE_CLASSIC,
    LEAGUE_FREE_AGENT,
    LEAGUE_OTHER_CLUBS,
    REGION_ORDER,
    REGION_OTHER,
    TeamInfo,
    TransferRecord,
    find_player_club,
    load_teams,
    read_all_rosters,
    read_team_squad,
    replay_transfers,
    verify_team_invariants,
)
from fl27.vendor.cpk import read_file
from fl27.vendor.rating import (
    ABILITY_NAMES,
    GOALKEEPING_NAMES,
    POSITION_NAMES,
    decode_edit_player,
)

ALL_STAT_KEYS = ABILITY_NAMES + GOALKEEPING_NAMES


def table(archive, name, stride):
    wrapped = read_file(archive, "common/etc/pesdb/" + name + ".bin")
    if len(wrapped) < 16 or wrapped[3:8] != b"WESYS":
        raise ValueError(f"{name}: định dạng chưa hỗ trợ.")
    size, expected = struct.unpack_from("<II", wrapped, 8)
    if size != len(wrapped) - 16 or expected > 128 * 1024**2:
        raise ValueError(f"{name}: kích thước sai.")
    stream = zlib.decompressobj()
    body = stream.decompress(wrapped[16:], expected + 1)
    if not stream.eof or stream.unused_data or len(body) != expected or expected % stride:
        raise ValueError(f"{name}: bảng bị cắt hoặc dư dữ liệu.")
    return (body[i : i + stride] for i in range(0, expected, stride))


def by_id(rows, offset):
    result = {}
    for row in rows:
        key = struct.unpack_from("<I", row, offset)[0]
        if key in result:
            raise ValueError(f"ID trùng {key}; cần đối chiếu nguồn trước khi sửa.")
        result[key] = row
    return result


def validate_game_dir(game_dir: str | Path) -> Path:
    game = Path(game_dir).resolve()
    if not game.is_dir():
        raise ValueError(f"Thư mục game không tồn tại: {game}")
    download = game / "download"
    for archive_name in ("data_s26272.cpk", "data_s2627.cpk"):
        if not (download / archive_name).is_file():
            raise ValueError(
                f"Không tìm thấy {archive_name} trong {download}. Hãy chọn đúng thư mục cài đặt SP Football Life 2027."
            )
    return game


def resolve_save_file(save_path: str | Path) -> Path:
    path = Path(save_path).resolve()
    if path.is_file():
        return path
    if not path.is_dir():
        raise ValueError(f"Thư mục hoặc file save không tồn tại: {path}")
    primary = path / "EDIT00000000"
    if primary.is_file():
        return primary
    candidates = sorted(
        f for f in path.iterdir()
        if f.is_file() and f.name.startswith("EDIT") and not f.name.endswith(".bak")
    )
    if len(candidates) == 1:
        return candidates[0]
    if len(candidates) > 1:
        raise ValueError(
            f"Có nhiều file EDIT trong {path}: {', '.join(c.name for c in candidates)}. Hãy giữ đúng file EDIT00000000."
        )
    raise ValueError(f"Không tìm thấy file EDIT00000000 trong thư mục save: {path}")


def list_edit_backups(save_dir: str | Path, edit_name: str = "EDIT00000000") -> list[Path]:
    folder = Path(save_dir).resolve()
    if not folder.is_dir():
        return []
    prefix = edit_name + "."
    backups = [
        f for f in folder.iterdir()
        if f.is_file()
        and (f.name == f"{edit_name}.bak" or (f.name.startswith(prefix) and f.name.endswith(".bak")))
    ]
    backups.sort(key=lambda f: (f.stat().st_mtime_ns, f.name), reverse=True)
    return backups


@dataclass
class Player:
    pid: int
    record: bytes
    rating: object
    teams: tuple
    source: str
    raw_base: bytes | None

    @property
    def name(self):
        return name_at(self.record, 54, 61)


@dataclass(frozen=True)
class SaveResult:
    edit_path: Path
    backup_path: Path | None
    kept_backups: tuple[Path, ...]
    updated_players: int
    applied_transfers: int
    json_path: Path | None = None


def rerate(profile, values):
    return replace(profile, abilities=tuple(values[:20]), goalkeeping=tuple(values[20:]))


class Catalog:
    def __init__(self, game, save):
        self.game = validate_game_dir(game)
        self.save = resolve_save_file(save)
        download = self.game / "download"
        archive = download / "data_s26272.cpk"
        self._base_players = by_id(table(archive, "Player", 312), 8)
        self._cpk_teams = by_id(table(archive, "Team", 1532), 8)
        self.countries = {
            bits(r, 10, 9): name_at(r, 288, 70)
            for r in table(download / "data_s2627.cpk", "Country", 1420)
        }
        self._raw_assignments = [
            struct.unpack("<IIII", row) for row in table(archive, "PlayerAssignment", 16)
        ]
        self.last_exported_payload: dict | None = None
        self.reload_save(self.save)

    def reload_save(self, save_path: str | Path | None = None) -> None:
        if save_path is not None:
            self.save = resolve_save_file(save_path)
        blob = self.save.read_bytes()
        self.hash = hashlib.sha256(blob).digest()
        self.edit = Edit.unpack(blob)
        data = self.edit.data
        self.count = struct.unpack_from("<H", data, 96)[0]
        if self.count > CAPACITY:
            raise ValueError("Số bản ghi EDIT không hợp lệ.")
        slots = range(TABLE_START, TABLE_START + self.count * STRIDE, STRIDE)
        self.offsets = {struct.unpack_from("<I", data, i)[0]: i for i in slots}
        if len(self.offsets) != self.count:
            raise ValueError("Trùng ID trong EDIT.")

        self.team_infos: dict[int, TeamInfo] = load_teams(
            data, self._cpk_teams, self.game / "download" / "data_s2627.cpk"
        )
        self._cpk_only_rosters: dict[int, list[tuple[int, int]]] = defaultdict(list)
        for _, pid, tid, flags in self._raw_assignments:
            if tid not in self.team_infos:
                self._cpk_only_rosters[tid].append((pid, (flags & 1023) + 1))

        base = self._base_players
        self.players: dict[int, Player] = {}
        self.unsupported: dict[int, str] = {}
        for pid in sorted(base.keys() | self.offsets.keys()):
            at = self.offsets.get(pid)
            saved = data[at : at + STRIDE] if at is not None else None
            try:
                record = effective(from_cpk(base[pid]) if pid in base else None, saved)
                rating = decode_edit_player(record, 0)
                if any(not 40 <= x <= 99 for x in rating.abilities + rating.goalkeeping):
                    raise ValueError("Chỉ số ngoài miền 40–99")
                self.players[pid] = Player(
                    pid,
                    record,
                    rating,
                    (),
                    "CPK + EDIT" if saved else "CPK",
                    base.get(pid),
                )
            except (ValueError, IndexError) as exc:
                self.unsupported[pid] = str(exc)

        self.drafts: dict[int, tuple[int, ...]] = {}
        self.transfer_steps: list[tuple] = []
        self.transfer_records: list[TransferRecord] = []
        self._working_data = bytearray(self.edit.data)
        self._club_by_player: dict[int, tuple[TeamInfo, int]] = {}
        self._national_by_player: dict[int, list[tuple[TeamInfo, int]]] = {}
        self.refresh_memberships()

    @property
    def save_dir(self) -> Path:
        return self.save.parent

    @property
    def has_pending_changes(self) -> bool:
        return bool(self.drafts or self.transfer_steps)

    def playable_clubs(self) -> list[TeamInfo]:
        return sorted(
            (info for info in self.team_infos.values() if info.playable_club),
            key=lambda info: info.name.casefold(),
        )

    def leagues_in_region(self, region: str, include_free_agent: bool = True) -> list[str]:
        if region == REGION_OTHER:
            leagues = []
            if any(c.region == REGION_OTHER and c.league == LEAGUE_CLASSIC for c in self.playable_clubs()):
                leagues.append(LEAGUE_CLASSIC)
            if include_free_agent:
                leagues.append(LEAGUE_FREE_AGENT)
            if any(c.region == REGION_OTHER and c.league == LEAGUE_OTHER_CLUBS for c in self.playable_clubs()):
                leagues.append(LEAGUE_OTHER_CLUBS)
            return leagues
        priority = {
            "Premier League": 0,
            "LaLiga": 1,
            "Serie A TIM": 2,
            "Bundesliga": 3,
            "Ligue 1": 4,
        }
        seen = []
        for info in self.team_infos.values():
            if info.playable_club and info.region == region and info.league not in seen:
                seen.append(info.league)
        return sorted(
            seen,
            key=lambda lg: (
                1 if lg.startswith("Other ") else 0,
                priority.get(lg, 50),
                lg.casefold(),
            ),
        )

    def clubs_in_league(self, region: str, league: str) -> list[TeamInfo]:
        return sorted(
            (
                info
                for info in self.team_infos.values()
                if info.playable_club and info.region == region and info.league == league
            ),
            key=lambda info: info.name.casefold(),
        )

    def club_squad(self, tid: int) -> list[tuple[int, int]]:
        info = self.team_infos[tid]
        return read_team_squad(self._working_data, info)

    def player_club(self, pid: int) -> tuple[TeamInfo | None, int | None]:
        entry = self._club_by_player.get(pid)
        return entry if entry is not None else (None, None)

    def player_national_teams(self, pid: int) -> list[tuple[TeamInfo, int]]:
        return list(self._national_by_player.get(pid, ()))

    def refresh_memberships(self) -> None:
        rosters = read_all_rosters(self._working_data, self.team_infos)
        membership: dict[int, list[str]] = defaultdict(list)
        club_map: dict[int, tuple[TeamInfo, int]] = {}
        nat_map: dict[int, list[tuple[TeamInfo, int]]] = defaultdict(list)

        for tid, squad in self._cpk_only_rosters.items():
            tname = (
                name_at(self._cpk_teams[tid], 368, 70)
                if tid in self._cpk_teams
                else f"Team {tid}"
            )
            for pid, num in squad:
                membership[pid].append(f"{tname} (#{num})")

        for tid, squad in rosters.items():
            info = self.team_infos[tid]
            for pid, num in squad:
                membership[pid].append(f"{info.name} (#{num})")
                if info.is_national:
                    nat_map[pid].append((info, num))
                else:
                    club_map[pid] = (info, num)

        self._club_by_player = club_map
        self._national_by_player = dict(nat_map)
        for pid, player in self.players.items():
            player.teams = tuple(membership.get(pid, ()))

    def stage_transfer(
        self, pid: int, to_tid: int | None, shirt: int | None = None
    ) -> TransferRecord | None:
        orig_info, _, orig_shirt = find_player_club(self.edit.data, self.team_infos, pid)
        orig_tid = orig_info.tid if orig_info is not None else None
        involved_in_swap = any(
            len(step) == 5 and pid in (step[1], step[3]) for step in self.transfer_steps
        )
        had_prior_single = (not involved_in_swap) and any(
            len(step) == 3 and step[0] == pid for step in self.transfer_steps
        )

        if had_prior_single:
            without_pid = [s for s in self.transfer_steps if not (len(s) == 3 and s[0] == pid)]
            if to_tid == orig_tid and (to_tid is None or shirt is None or shirt == orig_shirt):
                try:
                    working, records = replay_transfers(
                        self.edit.data, self.team_infos, self.players, self.drafts, without_pid
                    )
                    self.transfer_steps = without_pid
                    self.transfer_records = records
                    self._working_data = working
                    self.refresh_memberships()
                    return None
                except ValueError:
                    pass
            else:
                collapsed = without_pid + [(pid, to_tid, shirt)]
                try:
                    working, records = replay_transfers(
                        self.edit.data, self.team_infos, self.players, self.drafts, collapsed
                    )
                    self.transfer_steps = collapsed
                    self.transfer_records = records
                    self._working_data = working
                    self.refresh_memberships()
                    return records[-1]
                except ValueError:
                    pass

        candidate = self.transfer_steps + [(pid, to_tid, shirt)]
        working, records = replay_transfers(
            self.edit.data, self.team_infos, self.players, self.drafts, candidate
        )
        self.transfer_steps = candidate
        self.transfer_records = records
        self._working_data = working
        self.refresh_memberships()
        return records[-1]

    def stage_swap(
        self,
        pid_a: int,
        shirt_a_at_b: int | None,
        pid_b: int,
        shirt_b_at_a: int | None,
    ) -> TransferRecord:
        candidate = self.transfer_steps + [("swap", pid_a, shirt_a_at_b, pid_b, shirt_b_at_a)]
        working, records = replay_transfers(
            self.edit.data, self.team_infos, self.players, self.drafts, candidate
        )
        self.transfer_steps = candidate
        self.transfer_records = records
        self._working_data = working
        self.refresh_memberships()
        return records[-1]

    def undo_transfer_at(self, index: int) -> None:
        if not (0 <= index < len(self.transfer_steps)):
            raise ValueError("Mục chuyển nhượng không tồn tại.")
        candidate = [step for i, step in enumerate(self.transfer_steps) if i != index]
        working, records = replay_transfers(
            self.edit.data, self.team_infos, self.players, self.drafts, candidate
        )
        self.transfer_steps = candidate
        self.transfer_records = records
        self._working_data = working
        self.refresh_memberships()

    def clear_transfers(self) -> None:
        self.transfer_steps = []
        self.transfer_records = []
        self._working_data = bytearray(self.edit.data)
        self.refresh_memberships()

    def _pack_pending_edit(self) -> tuple[bytes, list[TransferRecord]]:
        if not self.has_pending_changes:
            raise ValueError("Chưa có bản nháp cầu thủ hoặc chuyển nhượng nào để xuất.")
        if not self.save.is_file() or hashlib.sha256(self.save.read_bytes()).digest() != self.hash:
            raise ValueError("Save nguồn đã thay đổi bên ngoài công cụ. Hãy quét lại trước khi xuất.")

        data, applied_records = replay_transfers(
            self.edit.data, self.team_infos, self.players, self.drafts, self.transfer_steps
        )
        count = self.count
        expected = {}
        for pid, values in sorted(self.drafts.items()):
            player = self.players[pid]
            if len(values) != 25 or any(type(v) is not int or not 40 <= v <= 99 for v in values):
                raise ValueError("Cần đủ 25 chỉ số nguyên từ 40 đến 99.")
            at = self.offsets.get(pid)
            if at is None:
                at = TABLE_START + STRIDE * count
                if count >= CAPACITY or any(data[at : at + STRIDE]):
                    raise ValueError("Slot EDIT không trống.")
                record = bytearray(player.record)
                count += 1
            else:
                record = bytearray(data[at : at + STRIDE])
            for start, width in CONDITION_BITS:
                put(record, start, width, bits(player.record, start, width))
            for (start, width), value in zip(ABILITY_BITS, values, strict=True):
                put(record, start, width, value)
            put(record, 375, 1, 1)
            data[at : at + STRIDE] = record
            expected[at] = (pid, values)

        struct.pack_into("<H", data, 96, count)
        changed = replace(self.edit, data=bytes(data))
        packed = changed.pack()
        unpacked = Edit.unpack(packed)
        if unpacked != changed:
            raise ValueError("Kiểm tra đóng gói EDIT thất bại.")

        for at, (pid, values) in expected.items():
            actual_pid = struct.unpack_from("<I", unpacked.data, at)[0]
            actual_vals = tuple(bits(unpacked.data[at : at + 312], s, w) for s, w in ABILITY_BITS)
            if actual_pid != pid or actual_vals != tuple(values):
                raise ValueError(f"Kiểm tra đọc lại chỉ số thất bại: ID {pid}")

        touched_tids = set()
        for rec in applied_records:
            if rec.from_tid is not None:
                touched_tids.add(rec.from_tid)
            if rec.to_tid is not None:
                touched_tids.add(rec.to_tid)
        for tid in touched_tids:
            info = self.team_infos[tid]
            if info.playable_club:
                verify_team_invariants(unpacked.data, info, self.players)

        return packed, applied_records

    def _player_snapshot_dict(self, pid: int) -> dict:
        p = self.players[pid]
        vals = self.drafts.get(pid, p.rating.abilities + p.rating.goalkeeping)
        rating = rerate(p.rating, vals) if pid in self.drafts else p.rating
        return {
            "id": pid,
            "name": p.name,
            "position": POSITION_NAMES[rating.registered_position],
            "ovr": rating.overall,
        }

    def _club_snapshot_dict(self, tid: int | None, shirt: int | None) -> dict | None:
        if tid is None:
            return None
        info = self.team_infos.get(tid)
        return {
            "id": tid,
            "name": info.name if info is not None else f"Team {tid}",
            "region": info.region if info is not None else None,
            "league": info.league if info is not None else None,
            "shirt": shirt,
        }

    def build_transaction_payload(
        self,
        status: str = "staged",
        edit_path: Path | None = None,
        new_sha256: str | None = None,
        backup_path: Path | None = None,
    ) -> dict:
        """Build a structured UTF-8 JSON-serializable summary of all player updates and transfers."""
        player_updates = []
        for pid, after_vals in sorted(self.drafts.items(), key=lambda kv: kv[0]):
            p = self.players[pid]
            before_vals = p.rating.abilities + p.rating.goalkeeping
            after_rating = rerate(p.rating, after_vals)
            style_code = bits(p.record, 274, 5)
            style_name = STYLES[style_code] if style_code < len(STYLES) else str(style_code)

            changed_attrs = {}
            before_map = {}
            after_map = {}
            for key, old_v, new_v in zip(ALL_STAT_KEYS, before_vals, after_vals, strict=True):
                before_map[key] = old_v
                after_map[key] = new_v
                if new_v != old_v:
                    changed_attrs[key] = {
                        "before": old_v,
                        "after": new_v,
                        "delta": new_v - old_v,
                    }

            club_info, club_shirt = self.player_club(pid)
            nats = self.player_national_teams(pid)
            player_updates.append(
                {
                    "player_id": pid,
                    "name": p.name,
                    "registered_position": POSITION_NAMES[p.rating.registered_position],
                    "playing_style": style_name,
                    "current_club": self._club_snapshot_dict(
                        club_info.tid if club_info else None, club_shirt
                    ),
                    "national_teams": [
                        {"id": ni.tid, "name": ni.name, "shirt": ns} for ni, ns in nats
                    ],
                    "ovr_before": p.rating.overall,
                    "ovr_after": after_rating.overall,
                    "ovr_delta": after_rating.overall - p.rating.overall,
                    "changed_attributes": changed_attrs,
                    "attributes_before": before_map,
                    "attributes_after": after_map,
                }
            )

        transfers_list = []
        for rec in self.transfer_records:
            if rec.is_swap and rec.swap_pid is not None:
                transfers_list.append(
                    {
                        "type": "swap",
                        "player_a": self._player_snapshot_dict(rec.pid),
                        "from_club_a": self._club_snapshot_dict(rec.from_tid, rec.from_shirt),
                        "to_club_b": self._club_snapshot_dict(rec.to_tid, rec.shirt),
                        "player_b": self._player_snapshot_dict(rec.swap_pid),
                        "from_club_b": self._club_snapshot_dict(rec.to_tid, rec.swap_from_shirt),
                        "to_club_a": self._club_snapshot_dict(rec.from_tid, rec.swap_to_shirt),
                    }
                )
            else:
                transfers_list.append(
                    {
                        "type": "transfer",
                        "player": self._player_snapshot_dict(rec.pid),
                        "from_club": self._club_snapshot_dict(rec.from_tid, rec.from_shirt),
                        "to_club": self._club_snapshot_dict(rec.to_tid, rec.shirt),
                    }
                )

        return {
            "schema_version": "1.0",
            "tool": "273 FM Tool v1.0.0",
            "status": status,
            "exported_at": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
            "save_file": {
                "path": str(edit_path or self.save),
                "previous_sha256": self.hash.hex(),
                "new_sha256": new_sha256,
                "backup_file": backup_path.name if backup_path is not None else None,
            },
            "summary": {
                "updated_players_count": len(player_updates),
                "transfers_count": len(transfers_list),
                "total_transactions": len(player_updates) + len(transfers_list),
            },
            "player_updates": player_updates,
            "transfers": transfers_list,
        }

    def export_transactions_json(
        self,
        target_dir: str | Path,
        payload: dict | None = None,
    ) -> Path:
        """Write transaction summary JSON to `target_dir` (typically Desktop) and return path."""
        if payload is None:
            if self.has_pending_changes:
                payload = self.build_transaction_payload(status="staged")
            elif self.last_exported_payload is not None:
                payload = self.last_exported_payload
            else:
                raise ValueError("Chưa có giao dịch nào để xuất file JSON.")

        folder = Path(target_dir).resolve()
        folder.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        candidate = folder / f"273_transactions_{stamp}.json"
        seq = 1
        while candidate.exists():
            seq += 1
            candidate = folder / f"273_transactions_{stamp}-{seq}.json"

        encoded = json.dumps(payload, indent=2, ensure_ascii=False).encode("utf-8")
        with candidate.open("xb") as stream:
            stream.write(encoded)
            stream.flush()
            os.fsync(stream.fileno())
        return candidate

    def save_to_game(
        self,
        target: str | Path | None = None,
        max_backups: int = 3,
        export_json_dir: str | Path | None = None,
    ) -> SaveResult:
        """Write updated EDIT directly to the save folder and rotate `.bak` backups (keep max 3)."""
        if max_backups < 1:
            raise ValueError("Số lượng bản sao lưu tối thiểu phải từ 1 trở lên.")

        if target is None:
            target_edit = self.save
        else:
            resolved = Path(target).resolve()
            if resolved.is_dir():
                target_edit = resolved / self.save.name
            else:
                target_edit = resolved

        if target_edit.is_relative_to(self.game):
            raise ValueError("Không được ghi file save trực tiếp vào thư mục cài đặt game.")
        if target_edit.name.endswith(".bak"):
            raise ValueError("Không được chọn file .bak làm đích xuất EDIT.")

        packed, applied_records = self._pack_pending_edit()
        save_dir = target_edit.parent
        save_dir.mkdir(parents=True, exist_ok=True)

        tmp_fd, tmp_raw = tempfile.mkstemp(prefix=f".{target_edit.name}.tmp-", dir=save_dir)
        tmp_path = Path(tmp_raw)
        backup_path: Path | None = None
        try:
            with os.fdopen(tmp_fd, "wb") as stream:
                stream.write(packed)
                stream.flush()
                os.fsync(stream.fileno())
            if tmp_path.read_bytes() != packed:
                raise ValueError("Kiểm tra ghi tạm file EDIT thất bại.")

            if target_edit.exists():
                old_bytes = target_edit.read_bytes()
                stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
                candidate = save_dir / f"{target_edit.name}.{stamp}.bak"
                seq = 1
                while candidate.exists():
                    seq += 1
                    candidate = save_dir / f"{target_edit.name}.{stamp}-{seq}.bak"
                with candidate.open("xb") as bstream:
                    bstream.write(old_bytes)
                    bstream.flush()
                    os.fsync(bstream.fileno())
                if candidate.read_bytes() != old_bytes:
                    candidate.unlink(missing_ok=True)
                    raise ValueError("Không thể xác minh dữ liệu file backup (.bak).")
                backup_path = candidate

            try:
                os.replace(tmp_path, target_edit)
            except OSError as exc:
                if backup_path is not None:
                    backup_path.unlink(missing_ok=True)
                raise ValueError(
                    "Không thể ghi đè file EDIT trong thư mục save (có thể game đang mở). "
                    "Hãy đóng game trước khi xuất dữ liệu."
                ) from exc

            if target_edit.read_bytes() != packed:
                raise ValueError("Đọc lại file EDIT sau khi lưu thất bại.")
        finally:
            tmp_path.unlink(missing_ok=True)

        all_backups = list_edit_backups(save_dir, target_edit.name)
        if backup_path is not None and backup_path in all_backups:
            all_backups.remove(backup_path)
            all_backups.insert(0, backup_path)
        kept = all_backups[:max_backups]
        for stale in all_backups[max_backups:]:
            stale.unlink(missing_ok=True)

        new_sha256 = hashlib.sha256(packed).hexdigest()
        payload = self.build_transaction_payload(
            status="applied",
            edit_path=target_edit,
            new_sha256=new_sha256,
            backup_path=backup_path,
        )
        self.last_exported_payload = payload
        json_path: Path | None = None
        if export_json_dir is not None:
            json_path = self.export_transactions_json(export_json_dir, payload=payload)

        return SaveResult(
            edit_path=target_edit,
            backup_path=backup_path,
            kept_backups=tuple(kept),
            updated_players=len(self.drafts),
            applied_transfers=len(applied_records),
            json_path=json_path,
        )

    def export(self, parent):
        """Export packed EDIT into a fresh subfolder inside an external directory."""
        parent = Path(parent).resolve()
        if parent.is_relative_to(self.game) or parent.is_relative_to(self.save.parent):
            raise ValueError("Chọn thư mục xuất riêng bên ngoài game và thư mục save nguồn.")
        packed, _ = self._pack_pending_edit()
        folder = Path(tempfile.mkdtemp(prefix="273-FMT-Edit-", dir=parent))
        output = folder / "EDIT00000000"
        try:
            with output.open("xb") as stream:
                stream.write(packed)
                stream.flush()
                os.fsync(stream.fileno())
            if output.read_bytes() != packed:
                raise ValueError("Đọc lại tệp xuất thất bại.")
        except BaseException:
            output.unlink(missing_ok=True)
            raise
        return output
