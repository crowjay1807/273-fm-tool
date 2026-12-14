"""Club transfer, atomic swap, and Nation/Region -> League -> Club hierarchy for FL27 EDIT00000000."""

import struct
import zlib
from dataclasses import dataclass
from pathlib import Path

from fl27.players import bits, name_at
from fl27.vendor.cpk import read_file

TEAM_TABLE_START = 0x8ED2FC
TEAM_STRIDE = 588
ROSTER_TABLE_START = 0x9D4648
ROSTER_STRIDE = 284
EDIT_DRAW_START = 0xA08650
GAMEPLAN_TABLE_START = 0xA09880
GAMEPLAN_STRIDE = 628

MIN_CLUB_SQUAD = 16
MAX_SQUAD = 40
OPTIONAL_ROLE_INDICES = (6, 7, 8)

REGION_FAVOURITES = "★ Yêu thích"
REGION_EUROPE = "Châu Âu (Europe)"
REGION_AMERICAS = "Châu Mỹ (Americas)"
REGION_ASIA = "Châu Á (Asia)"
REGION_OTHER = "Other"

REGION_ORDER = (
    REGION_EUROPE,
    REGION_AMERICAS,
    REGION_ASIA,
    REGION_OTHER,
)

LEAGUE_CLASSIC = "Classic Teams"
LEAGUE_FREE_AGENT = "Free Agent"
LEAGUE_OTHER_CLUBS = "Other Clubs"

_DRAW_BLOCK_COMP_IDS: dict[int, int] = {
    0: 9,
    1: 66,
    2: 12,
    3: 68,
    4: 10,
    5: 69,
    6: 13,
    7: 11,
    8: 67,
    9: 14,
    10: 111,
    11: 114,
    12: 117,
    13: 119,
    14: 137,
    15: 128,
    16: 21,
    17: 90,
    18: 22,
    19: 23,
    20: 122,
    21: 125,
    22: 139,
    23: 39,
    24: 40,
    25: 41,
}

_DRAW_BLOCK_OTHER_GROUPS: dict[int, tuple[str, str]] = {
    26: (REGION_ASIA, "Other Asian Teams (AFC)"),
    27: (REGION_EUROPE, "Other European Teams"),
    28: (REGION_EUROPE, "Other European Teams"),
    30: (REGION_AMERICAS, "Other American Teams"),
    33: (REGION_OTHER, LEAGUE_OTHER_CLUBS),
}

_FALLBACK_COMP_META: dict[int, tuple[str, str]] = {
    9: (REGION_EUROPE, "Premier League"),
    66: (REGION_EUROPE, "EFL Championship"),
    12: (REGION_EUROPE, "Ligue 1"),
    68: (REGION_EUROPE, "Ligue 2 BKT"),
    10: (REGION_EUROPE, "Serie A TIM"),
    69: (REGION_EUROPE, "Serie BKT"),
    13: (REGION_EUROPE, "Eredivisie"),
    11: (REGION_EUROPE, "LaLiga"),
    67: (REGION_EUROPE, "LaLiga 2"),
    14: (REGION_EUROPE, "Liga Portugal Betclic"),
    39: (REGION_EUROPE, "Bundesliga"),
    111: (REGION_EUROPE, "Jupiler Pro League"),
    114: (REGION_EUROPE, "Mir Russian Premier Liga"),
    117: (REGION_EUROPE, "Super League (Greece)"),
    119: (REGION_EUROPE, "Trendyol Süper Lig"),
    137: (REGION_EUROPE, "Scottish Premiership"),
    128: (REGION_EUROPE, "3F Superliga"),
    21: (REGION_AMERICAS, "Brasileirão Série A"),
    90: (REGION_AMERICAS, "Brasileirão Série B"),
    22: (REGION_AMERICAS, "Liga Profesional de Fútbol"),
    23: (REGION_AMERICAS, "Liga de Primera"),
    122: (REGION_AMERICAS, "Liga BetPlay DIMAYOR"),
    40: (REGION_AMERICAS, "Major League Soccer"),
    41: (REGION_ASIA, "J1 League"),
    139: (REGION_ASIA, "Saudi Pro League"),
    125: (REGION_ASIA, "CFA Super League"),
}


@dataclass(frozen=True)
class TeamInfo:
    tid: int
    index: int
    name: str
    is_national: bool
    playable_club: bool
    is_classic: bool = False
    region: str = REGION_OTHER
    league: str = LEAGUE_OTHER_CLUBS


@dataclass(frozen=True)
class TransferRecord:
    pid: int
    from_tid: int | None
    from_shirt: int | None
    to_tid: int | None
    shirt: int | None
    swap_pid: int | None = None
    swap_from_shirt: int | None = None
    swap_to_shirt: int | None = None

    @property
    def is_swap(self) -> bool:
        return self.swap_pid is not None


def _read_cpk_competition_meta(cpk_base_path: Path | None) -> dict[int, tuple[str, str]]:
    """Read official region flag & display title per Competition ID from data_s2627.cpk."""
    meta = dict(_FALLBACK_COMP_META)
    if cpk_base_path is None or not cpk_base_path.is_file():
        return meta
    try:
        comp_wrapped = read_file(cpk_base_path, "common/etc/pesdb/Competition.bin")
        reg_wrapped = read_file(cpk_base_path, "common/etc/pesdb/CompetitionRegulation.bin")
        if comp_wrapped[3:8] != b"WESYS" or reg_wrapped[3:8] != b"WESYS":
            return meta
        comp_body = zlib.decompress(comp_wrapped[16:])
        reg_body = zlib.decompress(reg_wrapped[16:])
    except Exception:
        return meta

    titles: dict[int, str] = {}
    for idx in range(0, len(reg_body), 2352):
        if idx + 135 > len(reg_body):
            break
        row = reg_body[idx : idx + 2352]
        cid = row[8]
        title = name_at(row, 20, 115).strip()
        if cid not in titles and title:
            titles[cid] = title

    region_by_flag = {2: REGION_EUROPE, 3: REGION_ASIA, 4: REGION_AMERICAS}
    for idx in range(0, len(comp_body), 36):
        if idx + 36 > len(comp_body):
            break
        row = comp_body[idx : idx + 36]
        cid = row[5]
        if cid not in _FALLBACK_COMP_META:
            continue
        fallback_region, fallback_title = _FALLBACK_COMP_META[cid]
        region = region_by_flag.get(row[6] & 7, fallback_region)
        title = titles.get(cid) or fallback_title
        if cid == 117 and title == "Super League":
            title = "Super League (Greece)"
        if title in ("First Phase", "Regular Season", "MLS First Round", "Liga BetPlay DIMAYOR I"):
            title = fallback_title
        meta[cid] = (region, title)
    return meta


def _extract_draw_club_mapping(
    edit_data: bytes | bytearray, cpk_base_path: Path | None
) -> dict[int, tuple[str, str]]:
    """Map club tid -> (region, league_name) from EDIT Draw table 0xA08650..0xA09880."""
    mapping: dict[int, tuple[str, str]] = {}
    if len(edit_data) < GAMEPLAN_TABLE_START or EDIT_DRAW_START >= GAMEPLAN_TABLE_START:
        return mapping
    comp_meta = _read_cpk_competition_meta(cpk_base_path)
    total_u32 = (GAMEPLAN_TABLE_START - EDIT_DRAW_START) // 4
    draw_u32 = struct.unpack_from(f"<{total_u32}I", edit_data, EDIT_DRAW_START)

    for blk_idx in range(total_u32 // 32):
        chunk = draw_u32[blk_idx * 32 : (blk_idx + 1) * 32]
        tids = [t for t in chunk if t not in (0, 0x0003FFFF)]
        if not tids:
            continue
        if blk_idx in _DRAW_BLOCK_COMP_IDS:
            cid = _DRAW_BLOCK_COMP_IDS[blk_idx]
            region, league = comp_meta.get(cid, _FALLBACK_COMP_META[cid])
        elif blk_idx in _DRAW_BLOCK_OTHER_GROUPS:
            region, league = _DRAW_BLOCK_OTHER_GROUPS[blk_idx]
        else:
            region, league = (REGION_OTHER, LEAGUE_OTHER_CLUBS)
        for tid in tids:
            mapping[tid] = (region, league)
    return mapping


def load_teams(
    edit_data: bytes | bytearray,
    cpk_teams: dict[int, bytes],
    cpk_base_path: Path | None = None,
) -> dict[int, TeamInfo]:
    """Read and cross-check the 3 parallel team tables (Team, Roster, GamePlan) and league hierarchy."""
    team_count = struct.unpack_from("<H", edit_data, 100)[0]
    roster_count = struct.unpack_from("<H", edit_data, 112)[0]
    gameplan_count = struct.unpack_from("<H", edit_data, 116)[0]
    if not (team_count == roster_count == gameplan_count):
        raise ValueError(
            f"Số lượng đội trong EDIT không khớp ({team_count} / {roster_count} / {gameplan_count})."
        )
    if ROSTER_TABLE_START + team_count * ROSTER_STRIDE > GAMEPLAN_TABLE_START:
        raise ValueError("Bảng đội hình EDIT vượt biên.")
    if GAMEPLAN_TABLE_START + team_count * GAMEPLAN_STRIDE > len(edit_data):
        raise ValueError("Bảng chiến thuật EDIT vượt biên.")

    draw_mapping = _extract_draw_club_mapping(edit_data, cpk_base_path)
    infos: dict[int, TeamInfo] = {}
    for i in range(team_count):
        at_t = TEAM_TABLE_START + i * TEAM_STRIDE
        at_r = ROSTER_TABLE_START + i * ROSTER_STRIDE
        at_g = GAMEPLAN_TABLE_START + i * GAMEPLAN_STRIDE
        tid_t = struct.unpack_from("<I", edit_data, at_t)[0]
        tid_r = struct.unpack_from("<I", edit_data, at_r)[0]
        tid_g = struct.unpack_from("<I", edit_data, at_g)[0]
        if not tid_r or tid_t != tid_r or tid_g != tid_r:
            raise ValueError(f"ID đội không đồng nhất tại mục {i} ({tid_t}, {tid_r}, {tid_g}).")
        if tid_r in infos:
            raise ValueError(f"Trùng ID đội {tid_r} trong EDIT.")

        cpk_row = cpk_teams.get(tid_r)
        raw_edit_name = name_at(edit_data, at_t + 104, 70)
        edit_name = raw_edit_name.strip()
        raw_cpk_name = name_at(cpk_row, 368, 70) if cpk_row is not None else ""
        cpk_name = raw_cpk_name.strip()
        display_name = edit_name if (edit_name and raw_edit_name != "-") else (cpk_name or f"Team {tid_r}")
        is_national = bool(bits(cpk_row, 671, 1)) if cpk_row is not None else False

        pids = struct.unpack_from("<40I", edit_data, at_r + 4)
        squad_len = sum(1 for p in pids if p != 0)
        lineup = list(edit_data[at_g + 484 : at_g + 524])
        playable_club = (
            not is_national
            and raw_edit_name != "-"
            and squad_len > 0
            and sorted(lineup) == list(range(MAX_SQUAD))
        )

        is_classic = playable_club and (
            "classic" in display_name.casefold()
            or "classic" in cpk_name.casefold()
            or raw_cpk_name.startswith(" ")
        )
        if is_classic:
            region, league = (REGION_OTHER, LEAGUE_CLASSIC)
        elif tid_r in draw_mapping:
            region, league = draw_mapping[tid_r]
        else:
            region, league = (REGION_OTHER, LEAGUE_OTHER_CLUBS)

        infos[tid_r] = TeamInfo(
            tid=tid_r,
            index=i,
            name=display_name,
            is_national=is_national,
            playable_club=playable_club,
            is_classic=is_classic,
            region=region,
            league=league,
        )
    return infos


def read_team_squad(edit_data: bytes | bytearray, info: TeamInfo) -> list[tuple[int, int]]:
    """Return active (pid, shirt) list for one team."""
    at_r = ROSTER_TABLE_START + info.index * ROSTER_STRIDE
    pids = struct.unpack_from("<40I", edit_data, at_r + 4)
    shirts = struct.unpack_from("<40H", edit_data, at_r + 164)
    return [(pid, shirt) for pid, shirt in zip(pids, shirts) if pid]


def read_all_rosters(
    edit_data: bytes | bytearray, team_infos: dict[int, TeamInfo]
) -> dict[int, list[tuple[int, int]]]:
    return {tid: read_team_squad(edit_data, info) for tid, info in team_infos.items()}


def find_player_club(
    edit_data: bytes | bytearray, team_infos: dict[int, TeamInfo], pid: int
) -> tuple[TeamInfo | None, int | None, int | None]:
    """Locate a player's current non-national team, slot index, and shirt number."""
    for info in team_infos.values():
        if info.is_national:
            continue
        at_r = ROSTER_TABLE_START + info.index * ROSTER_STRIDE
        pids = struct.unpack_from("<40I", edit_data, at_r + 4)
        if pid in pids:
            slot = pids.index(pid)
            shirt = struct.unpack_from("<H", edit_data, at_r + 164 + slot * 2)[0]
            return info, slot, shirt
    return None, None, None


def suggest_shirt(used_shirts: set[int], preferred: int | None = None) -> int:
    if preferred is not None and 1 <= preferred <= 99 and preferred not in used_shirts:
        return preferred
    for number in range(1, 100):
        if number not in used_shirts:
            return number
    raise ValueError("Không còn số áo trống trong khoảng 1–99.")


def _player_pos_and_ovr(pid: int, players: dict[int, object], drafts: dict[int, tuple[int, ...]]) -> tuple[int, int]:
    player = players.get(pid)
    if player is None:
        return -1, 40
    profile = player.rating
    draft = drafts.get(pid)
    if draft is not None:
        from dataclasses import replace

        profile = replace(profile, abilities=tuple(draft[:20]), goalkeeping=tuple(draft[20:]))
    return profile.registered_position, profile.overall


def verify_team_invariants(
    edit_data: bytes | bytearray, info: TeamInfo, players: dict[int, object]
) -> None:
    """Verify binary Roster + GamePlan invariants for a playable club."""
    at_r = ROSTER_TABLE_START + info.index * ROSTER_STRIDE
    at_g = GAMEPLAN_TABLE_START + info.index * GAMEPLAN_STRIDE
    pids = list(struct.unpack_from("<40I", edit_data, at_r + 4))
    shirts = list(struct.unpack_from("<40H", edit_data, at_r + 164))

    active_indices = [idx for idx, p in enumerate(pids) if p != 0]
    n = len(active_indices)
    if active_indices != list(range(n)):
        raise ValueError(f"{info.name}: danh sách cầu thủ có khe trống không hợp lệ.")
    if not (MIN_CLUB_SQUAD <= n <= MAX_SQUAD):
        raise ValueError(f"{info.name}: quân số {n} nằm ngoài giới hạn {MIN_CLUB_SQUAD}–{MAX_SQUAD}.")
    if any(s != 0 for s in shirts[n:]):
        raise ValueError(f"{info.name}: dữ liệu số áo dư ở slot trống.")
    if len(set(pids[:n])) != n:
        raise ValueError(f"{info.name}: trùng cầu thủ trong cùng đội bóng.")
    if any(not (1 <= s <= 99) for s in shirts[:n]) or len(set(shirts[:n])) != n:
        raise ValueError(f"{info.name}: số áo không hợp lệ hoặc bị trùng.")

    gk_slots = [
        idx for idx, p in enumerate(pids[:n])
        if p in players and players[p].rating.registered_position == 0
    ]
    if not gk_slots:
        raise ValueError(f"{info.name}: đội bóng phải còn ít nhất 1 thủ môn (GK).")

    lineup = list(edit_data[at_g + 484 : at_g + 524])
    if sorted(lineup) != list(range(MAX_SQUAD)):
        raise ValueError(f"{info.name}: thứ tự đội hình GamePlan không phải hoán vị 0..39.")
    if sorted(lineup[:n]) != list(range(n)) or lineup[n:] != list(range(n, MAX_SQUAD)):
        raise ValueError(f"{info.name}: GamePlan trỏ vào slot cầu thủ trống.")

    p0 = pids[lineup[0]]
    if p0 in players and players[p0].rating.registered_position != 0:
        raise ValueError(f"{info.name}: vị trí thủ môn chính thức (lineup[0]) không phải GK.")

    xi = set(lineup[:11])
    for role_idx in range(10):
        role_slot = edit_data[at_g + 524 + role_idx]
        if role_slot != 0xFF and role_slot not in xi:
            raise ValueError(f"{info.name}: vai trò cố định #{role_idx} nằm ngoài đội hình xuất phát.")


def _remove_player_from_club(
    data: bytearray,
    info: TeamInfo,
    slot: int,
    players: dict[int, object],
    drafts: dict[int, tuple[int, ...]],
) -> None:
    at_r = ROSTER_TABLE_START + info.index * ROSTER_STRIDE
    at_g = GAMEPLAN_TABLE_START + info.index * GAMEPLAN_STRIDE
    pids = list(struct.unpack_from("<40I", data, at_r + 4))
    shirts = list(struct.unpack_from("<40H", data, at_r + 164))
    flags = list(data[at_r + 244 : at_r + 284])

    n = sum(1 for p in pids if p != 0)
    if n <= MIN_CLUB_SQUAD:
        raise ValueError(
            f"Không thể chuyển cầu thủ khỏi {info.name}: đội bóng cần tối thiểu {MIN_CLUB_SQUAD} cầu thủ (hiện có {n})."
        )
    remaining_pids = [p for idx, p in enumerate(pids[:n]) if idx != slot]
    remaining_gks = [
        p for p in remaining_pids
        if p in players and players[p].rating.registered_position == 0
    ]
    if not remaining_gks:
        raise ValueError(
            f"Không thể chuyển thủ môn cuối cùng khỏi {info.name}: mỗi đội phải có ít nhất 1 GK."
        )

    removed_pid = pids[slot]
    removed_pos, _ = _player_pos_and_ovr(removed_pid, players, drafts)

    lineup = list(data[at_g + 484 : at_g + 524])
    roles = list(data[at_g + 524 : at_g + 534])
    active_lineup = lineup[:n]
    rank = active_lineup.index(slot)

    if rank < 11:
        bench_indices = list(range(11, n))
        need_gk = (rank == 0)

        def sub_priority(bench_rank: int) -> tuple[int, int, int]:
            cand_pid = pids[active_lineup[bench_rank]]
            pos, ovr = _player_pos_and_ovr(cand_pid, players, drafts)
            if need_gk:
                return (1 if pos == 0 else 0, ovr, -bench_rank)
            return (
                2 if pos == removed_pos else (1 if pos != 0 else 0),
                ovr,
                -bench_rank,
            )

        chosen_bench_rank = max(bench_indices, key=sub_priority)
        replacement_old_slot = active_lineup[chosen_bench_rank]
        active_lineup[rank] = replacement_old_slot
        del active_lineup[chosen_bench_rank]
    else:
        del active_lineup[rank]

    def remap_slot(s: int) -> int:
        return s if s < slot else s - 1

    new_active_lineup = [remap_slot(s) for s in active_lineup]
    new_lineup = new_active_lineup + list(range(n - 1, MAX_SQUAD))

    new_pids = remaining_pids + [0] * (MAX_SQUAD - (n - 1))
    outfield_xi = [
        s for s in new_lineup[:11]
        if _player_pos_and_ovr(new_pids[s], players, drafts)[0] != 0
    ] or new_lineup[:11]
    fallback_role_slot = max(
        outfield_xi,
        key=lambda s: (_player_pos_and_ovr(new_pids[s], players, drafts)[1], -s),
    )

    new_roles = []
    for role_idx, rv in enumerate(roles):
        if rv == 0xFF:
            new_roles.append(0xFF)
        elif rv == slot:
            if role_idx in OPTIONAL_ROLE_INDICES:
                new_roles.append(0xFF)
            else:
                promoted_new_slot = new_lineup[rank] if rank < 11 else fallback_role_slot
                if _player_pos_and_ovr(new_pids[promoted_new_slot], players, drafts)[0] == 0:
                    promoted_new_slot = fallback_role_slot
                new_roles.append(promoted_new_slot)
        else:
            new_roles.append(remap_slot(rv))

    del pids[slot]
    pids.append(0)
    del shirts[slot]
    shirts.append(0)
    del flags[slot]
    flags.append(0)

    struct.pack_into("<40I", data, at_r + 4, *pids)
    struct.pack_into("<40H", data, at_r + 164, *shirts)
    data[at_r + 244 : at_r + 284] = bytes(flags)
    data[at_g + 484 : at_g + 524] = bytes(new_lineup)
    data[at_g + 524 : at_g + 534] = bytes(new_roles)

    verify_team_invariants(data, info, players)


def _add_player_to_club(
    data: bytearray,
    info: TeamInfo,
    pid: int,
    shirt: int | None,
    preferred_shirt: int | None,
    players: dict[int, object],
) -> int:
    at_r = ROSTER_TABLE_START + info.index * ROSTER_STRIDE
    at_g = GAMEPLAN_TABLE_START + info.index * GAMEPLAN_STRIDE
    pids = list(struct.unpack_from("<40I", data, at_r + 4))
    shirts = list(struct.unpack_from("<40H", data, at_r + 164))
    flags = list(data[at_r + 244 : at_r + 284])

    n = sum(1 for p in pids if p != 0)
    if n >= MAX_SQUAD:
        raise ValueError(
            f"Không thể chuyển cầu thủ đến {info.name}: đội bóng đã đủ tối đa {MAX_SQUAD} cầu thủ."
        )
    if pid in pids[:n]:
        raise ValueError(f"Cầu thủ đã có trong danh sách của {info.name}.")

    used_shirts = set(shirts[:n])
    if shirt is None:
        chosen_shirt = suggest_shirt(used_shirts, preferred_shirt)
    else:
        if not (1 <= shirt <= 99):
            raise ValueError("Số áo phải nằm trong khoảng 1–99.")
        if shirt in used_shirts:
            raise ValueError(f"Số áo #{shirt} tại {info.name} đã có cầu thủ khác sử dụng.")
        chosen_shirt = shirt

    pids[n] = pid
    shirts[n] = chosen_shirt
    flags[n] = 0

    lineup = list(data[at_g + 484 : at_g + 524])
    if n in lineup:
        lineup.remove(n)
    lineup.insert(n, n)

    struct.pack_into("<40I", data, at_r + 4, *pids)
    struct.pack_into("<40H", data, at_r + 164, *shirts)
    data[at_r + 244 : at_r + 284] = bytes(flags)
    data[at_g + 484 : at_g + 524] = bytes(lineup)

    verify_team_invariants(data, info, players)
    return chosen_shirt


def _replace_player_in_club(
    data: bytearray,
    info: TeamInfo,
    slot: int,
    new_pid: int,
    shirt: int | None,
    preferred_shirt: int | None,
    players: dict[int, object],
    drafts: dict[int, tuple[int, ...]],
) -> int:
    """Replace `slot` in `info` with `new_pid` in place (preserving squad count, even at 16 or 40)."""
    at_r = ROSTER_TABLE_START + info.index * ROSTER_STRIDE
    at_g = GAMEPLAN_TABLE_START + info.index * GAMEPLAN_STRIDE
    pids = list(struct.unpack_from("<40I", data, at_r + 4))
    shirts = list(struct.unpack_from("<40H", data, at_r + 164))
    flags = list(data[at_r + 244 : at_r + 284])

    n = sum(1 for p in pids if p != 0)
    old_pid = pids[slot]
    old_pos, _ = _player_pos_and_ovr(old_pid, players, drafts)
    new_pos, _ = _player_pos_and_ovr(new_pid, players, drafts)

    if new_pid in (p for idx, p in enumerate(pids[:n]) if idx != slot):
        raise ValueError(f"Cầu thủ đã có trong danh sách của {info.name}.")

    used_other_shirts = {s for idx, s in enumerate(shirts[:n]) if idx != slot}
    if shirt is None:
        chosen_shirt = suggest_shirt(used_other_shirts, preferred_shirt)
    else:
        if not (1 <= shirt <= 99):
            raise ValueError("Số áo phải nằm trong khoảng 1–99.")
        if shirt in used_other_shirts:
            raise ValueError(f"Số áo #{shirt} tại {info.name} đã có cầu thủ khác sử dụng.")
        chosen_shirt = shirt

    pids[slot] = new_pid
    shirts[slot] = chosen_shirt
    flags[slot] = 0

    gks = [p for p in pids[:n] if p in players and players[p].rating.registered_position == 0]
    if not gks:
        raise ValueError(
            f"Không thể trao đổi: {info.name} sẽ không còn thủ môn (GK) nào sau khi đổi."
        )

    lineup = list(data[at_g + 484 : at_g + 524])
    roles = list(data[at_g + 524 : at_g + 534])
    rank = lineup.index(slot)

    if rank == 0 and new_pos != 0:
        gk_ranks = [
            r for r in range(1, n)
            if _player_pos_and_ovr(pids[lineup[r]], players, drafts)[0] == 0
        ]
        best_gk_rank = max(
            gk_ranks,
            key=lambda r: (_player_pos_and_ovr(pids[lineup[r]], players, drafts)[1], -r),
        )
        lineup[0], lineup[best_gk_rank] = lineup[best_gk_rank], lineup[0]
    elif 1 <= rank < 11 and new_pos == 0:
        outfield_bench = [
            r for r in range(11, n)
            if _player_pos_and_ovr(pids[lineup[r]], players, drafts)[0] != 0
        ]
        if outfield_bench:
            best_sub_rank = max(
                outfield_bench,
                key=lambda r: (
                    1 if _player_pos_and_ovr(pids[lineup[r]], players, drafts)[0] == old_pos else 0,
                    _player_pos_and_ovr(pids[lineup[r]], players, drafts)[1],
                    -r,
                ),
            )
            lineup[rank], lineup[best_sub_rank] = lineup[best_sub_rank], lineup[rank]

    xi = set(lineup[:11])
    outfield_xi = [
        s for s in lineup[:11] if _player_pos_and_ovr(pids[s], players, drafts)[0] != 0
    ] or lineup[:11]
    fallback_role_slot = max(
        outfield_xi,
        key=lambda s: (_player_pos_and_ovr(pids[s], players, drafts)[1], -s),
    )
    for role_idx, rv in enumerate(roles):
        if rv != 0xFF and rv not in xi:
            roles[role_idx] = 0xFF if role_idx in OPTIONAL_ROLE_INDICES else fallback_role_slot

    struct.pack_into("<40I", data, at_r + 4, *pids)
    struct.pack_into("<40H", data, at_r + 164, *shirts)
    data[at_r + 244 : at_r + 284] = bytes(flags)
    data[at_g + 484 : at_g + 524] = bytes(lineup)
    data[at_g + 524 : at_g + 534] = bytes(roles)

    verify_team_invariants(data, info, players)
    return chosen_shirt


def apply_transfer_step(
    data: bytearray,
    team_infos: dict[int, TeamInfo],
    players: dict[int, object],
    drafts: dict[int, tuple[int, ...]],
    pid: int,
    to_tid: int | None,
    shirt: int | None = None,
) -> TransferRecord:
    """Apply one club transfer (Club↔Club, Club→Free Agent, Free Agent→Club) onto `data`."""
    if pid not in players:
        raise ValueError(f"Không tìm thấy cầu thủ ID {pid}.")

    from_info, from_slot, from_shirt = find_player_club(data, team_infos, pid)
    if from_info is not None and not from_info.playable_club:
        raise ValueError(
            f"Cầu thủ thuộc đội mặc định hệ thống ({from_info.name}), không hỗ trợ chuyển nhượng."
        )

    from_tid = from_info.tid if from_info is not None else None
    if to_tid is None:
        if from_tid is None:
            raise ValueError("Cầu thủ hiện đã là cầu thủ tự do (Free Agent).")
        _remove_player_from_club(data, from_info, from_slot, players, drafts)
        return TransferRecord(pid=pid, from_tid=from_tid, from_shirt=from_shirt, to_tid=None, shirt=None)

    to_info = team_infos.get(to_tid)
    if to_info is None or not to_info.playable_club:
        raise ValueError("Đội bóng đích không hợp lệ hoặc không phải CLB có thể chuyển nhượng.")
    if to_tid == from_tid:
        raise ValueError(f"Cầu thủ hiện đã thuộc {to_info.name}. Hãy chọn đội bóng đích khác.")

    if from_info is not None:
        _remove_player_from_club(data, from_info, from_slot, players, drafts)

    chosen_shirt = _add_player_to_club(
        data, to_info, pid, shirt=shirt, preferred_shirt=from_shirt, players=players
    )
    return TransferRecord(
        pid=pid,
        from_tid=from_tid,
        from_shirt=from_shirt,
        to_tid=to_tid,
        shirt=chosen_shirt,
    )


def apply_swap_step(
    data: bytearray,
    team_infos: dict[int, TeamInfo],
    players: dict[int, object],
    drafts: dict[int, tuple[int, ...]],
    pid_a: int,
    shirt_a_at_b: int | None,
    pid_b: int,
    shirt_b_at_a: int | None,
) -> TransferRecord:
    """Atomically exchange `pid_a` (Club A) and `pid_b` (Club B) in place."""
    if pid_a == pid_b:
        raise ValueError("Hãy chọn 2 cầu thủ khác nhau để trao đổi.")
    if pid_a not in players or pid_b not in players:
        raise ValueError("Không tìm thấy cầu thủ cần trao đổi.")

    info_a, slot_a, from_shirt_a = find_player_club(data, team_infos, pid_a)
    info_b, slot_b, from_shirt_b = find_player_club(data, team_infos, pid_b)
    if info_a is None or not info_a.playable_club:
        raise ValueError("Cầu thủ thứ nhất không thuộc câu lạc bộ hợp lệ để trao đổi.")
    if info_b is None or not info_b.playable_club:
        raise ValueError("Cầu thủ thứ hai không thuộc câu lạc bộ hợp lệ để trao đổi.")
    if info_a.tid == info_b.tid:
        raise ValueError("Hai cầu thủ đang thuộc cùng một CLB. Hãy chọn 2 CLB riêng biệt.")

    chosen_b_at_a = _replace_player_in_club(
        data,
        info_a,
        slot_a,
        new_pid=pid_b,
        shirt=shirt_b_at_a,
        preferred_shirt=from_shirt_b,
        players=players,
        drafts=drafts,
    )
    chosen_a_at_b = _replace_player_in_club(
        data,
        info_b,
        slot_b,
        new_pid=pid_a,
        shirt=shirt_a_at_b,
        preferred_shirt=from_shirt_a,
        players=players,
        drafts=drafts,
    )
    return TransferRecord(
        pid=pid_a,
        from_tid=info_a.tid,
        from_shirt=from_shirt_a,
        to_tid=info_b.tid,
        shirt=chosen_a_at_b,
        swap_pid=pid_b,
        swap_from_shirt=from_shirt_b,
        swap_to_shirt=chosen_b_at_a,
    )


def replay_transfers(
    base_edit_data: bytes | bytearray,
    team_infos: dict[int, TeamInfo],
    players: dict[int, object],
    drafts: dict[int, tuple[int, ...]],
    steps: list[tuple],
) -> tuple[bytearray, list[TransferRecord]]:
    """Replay an ordered list of transfer/swap steps on a copy of `base_edit_data`."""
    working = bytearray(base_edit_data)
    records: list[TransferRecord] = []
    for step in steps:
        if len(step) == 3:
            pid, to_tid, shirt = step
            records.append(apply_transfer_step(working, team_infos, players, drafts, pid, to_tid, shirt))
        elif len(step) == 5 and step[0] == "swap":
            _, pid_a, shirt_a_at_b, pid_b, shirt_b_at_a = step
            records.append(
                apply_swap_step(
                    working,
                    team_infos,
                    players,
                    drafts,
                    pid_a,
                    shirt_a_at_b,
                    pid_b,
                    shirt_b_at_a,
                )
            )
        else:
            raise ValueError(f"Bước chuyển nhượng không hợp lệ: {step!r}")
    return working, records
