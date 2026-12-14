"""Phase 1 Master JSON exporter and Phase 3-4 Website API client (GET/POST + DPAPI)."""

from __future__ import annotations

import base64
import ctypes
import ctypes.wintypes
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from fl27.growth import interpolate
from fl27.players import FLAG_NAMES, STYLES, bits, name_at
from fl27.studio import Catalog, rerate
from fl27.vendor.rating import POSITION_NAMES

WEB_STAT_KEYS: tuple[str, ...] = (
    "OA", "BC", "DRI", "TP", "LP", "LoP", "FIN", "HEAD", "SPT", "CURL",
    "SPD", "ACC", "KP", "JUMP", "PC", "BAL", "STA", "DA", "BW", "AGG",
    "GKA", "GKC", "GKP", "GKR", "GKRch",
)

DEFAULT_LEAGUE_CLUB_PRESETS: tuple[tuple[int, int, str], ...] = (
    (0, 173, "Manchester City FC"),
    (1, 103, "Liverpool FC"),
    (2, 125, "AS Roma"),
    (3, 102, "Chelsea FC"),
    (4, 121, "AC Milan"),
    (5, 108, "FC Barcelona"),
    (6, 127, "Bayern München"),
    (7, 100, "Manchester United FC"),
    (8, 109, "Real Madrid CF"),
    (9, 179, "Tottenham Hotspur"),
    (11, 101, "Arsenal FC"),
)


@dataclass(frozen=True)
class LeagueTeamMapping:
    web_team_id: int
    pes_team_id: int
    name: str

    def to_dict(self) -> dict:
        return {
            "webTeamId": self.web_team_id,
            "pesTeamId": self.pes_team_id,
            "name": self.name,
        }

    @classmethod
    def from_dict(cls, raw: dict) -> LeagueTeamMapping:
        return cls(
            web_team_id=int(raw["webTeamId"]),
            pes_team_id=int(raw["pesTeamId"]),
            name=str(raw.get("name") or f"Team {raw['pesTeamId']}"),
        )


@dataclass(frozen=True)
class ApiConfig:
    api_url: str = ""
    token: str = ""
    timeout_sec: int = 15

    @property
    def is_configured(self) -> bool:
        return bool(self.api_url.strip() and self.token.strip())


@dataclass
class CommandOutcome:
    command_id: str
    cmd_type: str
    status: str
    error: str | None = None
    pids: tuple[int, ...] = ()

    def to_api_dict(self) -> dict:
        return {
            "commandId": self.command_id,
            "status": self.status,
            "error": self.error,
        }


@dataclass
class WebBatchSession:
    batch_id: str
    server_last_sha256: str | None
    outcomes: list[CommandOutcome] = field(default_factory=list)
    command_pids: set[int] = field(default_factory=set)

    @property
    def completed_count(self) -> int:
        return sum(1 for o in self.outcomes if o.status == "completed")

    @property
    def rejected_count(self) -> int:
        return sum(1 for o in self.outcomes if o.status == "rejected")


class _DATA_BLOB(ctypes.Structure):
    _fields_ = [
        ("cbData", ctypes.wintypes.DWORD),
        ("pbData", ctypes.POINTER(ctypes.c_char)),
    ]


def protect_secret(plain_text: str) -> str:
    """Encrypt API token with Windows DPAPI (CurrentUser scope), returning ASCII string."""
    if not plain_text:
        return ""
    raw = plain_text.encode("utf-8")
    if sys.platform == "win32":
        try:
            crypt32 = ctypes.windll.crypt32
            kernel32 = ctypes.windll.kernel32
            buf = ctypes.create_string_buffer(raw, len(raw))
            in_blob = _DATA_BLOB(len(raw), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
            out_blob = _DATA_BLOB()
            if crypt32.CryptProtectData(
                ctypes.byref(in_blob),
                "273FMT_API_TOKEN",
                None,
                None,
                None,
                0x01,
                ctypes.byref(out_blob),
            ):
                try:
                    encrypted = ctypes.string_at(out_blob.pbData, out_blob.cbData)
                    return "dpapi:" + base64.b64encode(encrypted).decode("ascii")
                finally:
                    kernel32.LocalFree(out_blob.pbData)
        except Exception:
            pass
    return "b64:" + base64.b64encode(raw).decode("ascii")


def unprotect_secret(stored_text: str) -> str:
    """Decrypt API token previously protected by `protect_secret`."""
    if not stored_text:
        return ""
    if stored_text.startswith("dpapi:") and sys.platform == "win32":
        try:
            raw = base64.b64decode(stored_text[6:].encode("ascii"))
            crypt32 = ctypes.windll.crypt32
            kernel32 = ctypes.windll.kernel32
            buf = ctypes.create_string_buffer(raw, len(raw))
            in_blob = _DATA_BLOB(len(raw), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
            out_blob = _DATA_BLOB()
            if crypt32.CryptUnprotectData(
                ctypes.byref(in_blob),
                None,
                None,
                None,
                None,
                0x01,
                ctypes.byref(out_blob),
            ):
                try:
                    plain = ctypes.string_at(out_blob.pbData, out_blob.cbData)
                    return plain.decode("utf-8")
                finally:
                    kernel32.LocalFree(out_blob.pbData)
        except Exception:
            return ""
    if stored_text.startswith("b64:"):
        try:
            return base64.b64decode(stored_text[4:].encode("ascii")).decode("utf-8")
        except Exception:
            return ""
    return stored_text


def default_league_mappings(catalog: Catalog | None = None) -> list[LeagueTeamMapping]:
    mappings = []
    for web_id, pes_id, fallback_name in DEFAULT_LEAGUE_CLUB_PRESETS:
        name = fallback_name
        if catalog is not None and pes_id in catalog.team_infos:
            name = catalog.team_infos[pes_id].name
        mappings.append(LeagueTeamMapping(web_team_id=web_id, pes_team_id=pes_id, name=name))
    return mappings


def _summary_triad(position: int, vals: tuple[int, ...]) -> tuple[int, int, int]:
    """Compute (attack, defense, speed) summary scores for Web player cards."""
    speed = int(round((vals[10] + vals[11]) / 2.0))
    if position == 0:
        attack = int(round((vals[0] + vals[4] + vals[5]) / 3.0))
        defense = int(round((vals[20] + vals[21] + vals[22] + vals[23] + vals[24]) / 5.0))
    else:
        attack = int(round((vals[0] + vals[1] + vals[2] + vals[6]) / 4.0))
        defense = int(round((vals[14] + vals[17] + vals[18] + vals[19]) / 4.0))
    return attack, defense, speed


def serialize_web_player(
    catalog: Catalog,
    pid: int,
    pes_to_league_map: dict[int, LeagueTeamMapping],
    use_draft: bool = True,
    include_diff_from_base: bool = False,
) -> dict:
    """Serialize one player into the exact schema shared with 273.sainted.vn."""
    p = catalog.players[pid]
    r = p.record
    base_vals = p.rating.abilities + p.rating.goalkeeping
    vals = catalog.drafts.get(pid, base_vals) if use_draft else base_vals
    rating = rerate(p.rating, vals) if (use_draft and pid in catalog.drafts) else p.rating

    pos_idx = rating.registered_position
    pos_name = POSITION_NAMES[pos_idx]
    alt_positions = [
        POSITION_NAMES[i]
        for i, grade in enumerate(rating.position_grades)
        if i != pos_idx and grade >= 1
    ]

    style_code = bits(r, 274, 5)
    style_name = STYLES[style_code] if style_code < len(STYLES) else str(style_code)
    country_id = bits(r, 64, 16)
    nationality = catalog.countries.get(country_id, str(country_id))
    foot = "L" if bits(r, 381, 1) else "R"
    weak_foot = [bits(r, 126, 2) + 1, bits(r, 318, 2) + 1]
    form = bits(r, 252, 3) + 1
    injury = bits(r, 327, 2) + 1
    skills = [n for i, n in enumerate(FLAG_NAMES[7:], 390) if bits(r, i, 1)]
    com_styles = [n for i, n in enumerate(FLAG_NAMES[:7], 383) if bits(r, i, 1)]

    club_info, club_shirt = catalog.player_club(pid)
    if club_info is not None and club_info.tid in pes_to_league_map:
        mapped = pes_to_league_map[club_info.tid]
        web_team = mapped.web_team_id
        pes_tid = club_info.tid
        is_free_agent = False
        shirt = int(club_shirt or 0)
    else:
        web_team = -1
        pes_tid = None
        is_free_agent = True
        shirt = 0

    attack, defense, speed = _summary_triad(pos_idx, vals)
    stats_dict = {k: int(v) for k, v in zip(WEB_STAT_KEYS, vals, strict=True)}

    entry = {
        "catalogId": pid,
        "name": p.name,
        "shirtName": name_at(r, 115, 61),
        "nationality": nationality,
        "age": bits(r, 263, 6),
        "height": int(r[10]),
        "weight": int(r[11]),
        "foot": foot,
        "weakFoot": weak_foot,
        "form": form,
        "injury": injury,
        "position": pos_name,
        "altPositions": alt_positions,
        "style": style_name,
        "rating": rating.overall,
        "team": web_team,
        "pesTeamId": pes_tid,
        "isFreeAgent": is_free_agent,
        "shirt": shirt,
        "attack": attack,
        "defense": defense,
        "speed": speed,
        "stats": stats_dict,
        "skills": skills,
        "comStyles": com_styles,
    }

    if include_diff_from_base:
        entry["ratingBefore"] = p.rating.overall
        changed_stats = {}
        for k, old_v, new_v in zip(WEB_STAT_KEYS, base_vals, vals, strict=True):
            if new_v != old_v:
                changed_stats[k] = {
                    "before": int(old_v),
                    "after": int(new_v),
                    "delta": int(new_v - old_v),
                }
        entry["changedStats"] = changed_stats

    return entry


def build_master_players_payload(
    catalog: Catalog, league_teams: list[LeagueTeamMapping]
) -> dict:
    """Build the single Phase 1 Master JSON payload containing all 27,003 players."""
    pes_map = {m.pes_team_id: m for m in league_teams}
    web_ids = [m.web_team_id for m in league_teams]
    if len(set(web_ids)) != len(web_ids):
        raise ValueError("Trùng Web Team ID trong danh sách đội bóng của giải.")
    if len(pes_map) != len(league_teams):
        raise ValueError("Trùng CLB trong game (PES Team ID) trong danh sách đội giải.")

    players_list = [
        serialize_web_player(catalog, pid, pes_map, use_draft=True, include_diff_from_base=False)
        for pid in sorted(catalog.players.keys())
    ]
    in_league_count = sum(1 for item in players_list if not item["isFreeAgent"])

    return {
        "schemaVersion": "1.0",
        "tool": "273 FM Tool v1.0.0",
        "gameVersion": "SP Football Life 2027 (27.1.2)",
        "exportedAt": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
        "editSha256": catalog.hash.hex(),
        "totalPlayers": len(players_list),
        "leaguePlayersCount": in_league_count,
        "freeAgentsCount": len(players_list) - in_league_count,
        "leagueTeamsCount": len(league_teams),
        "leagueTeams": [m.to_dict() for m in league_teams],
        "players": players_list,
    }


def export_master_players_json(
    catalog: Catalog,
    league_teams: list[LeagueTeamMapping],
    target_dir: str | Path,
) -> tuple[Path, dict]:
    """Write Phase 1 Master JSON (all 27,003 players) to `target_dir` (e.g. Desktop)."""
    payload = build_master_players_payload(catalog, league_teams)
    folder = Path(target_dir).resolve()
    folder.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    out_path = folder / f"273_master_players_{stamp}.json"
    seq = 1
    while out_path.exists():
        seq += 1
        out_path = folder / f"273_master_players_{stamp}-{seq}.json"

    encoded = json.dumps(payload, indent=2, ensure_ascii=False).encode("utf-8")
    with out_path.open("xb") as stream:
        stream.write(encoded)
        stream.flush()
        os.fsync(stream.fileno())
    return out_path, payload


class WebSyncError(RuntimeError):
    def __init__(self, message: str, status_code: int | None = None, body: dict | None = None):
        super().__init__(message)
        self.status_code = status_code
        self.body = body


def _build_action_url(base_url: str, action: str) -> str:
    cleaned = base_url.strip()
    if not cleaned:
        raise WebSyncError("Chưa cấu hình Link API Website.")
    parsed = urllib.parse.urlsplit(cleaned)
    if parsed.scheme not in ("http", "https") or not parsed.netloc:
        raise WebSyncError(f"Link API không hợp lệ (cần http:// hoặc https://): {cleaned}")
    q = dict(urllib.parse.parse_qsl(parsed.query, keep_blank_values=True))
    q["action"] = action
    new_query = urllib.parse.urlencode(q)
    return urllib.parse.urlunsplit((parsed.scheme, parsed.netloc, parsed.path, new_query, ""))


class WebApiClient:
    def __init__(self, config: ApiConfig):
        self.config = config

    def _request(
        self,
        method: str,
        action: str,
        payload: dict | None = None,
        extra_headers: dict[str, str] | None = None,
    ) -> dict:
        if not self.config.is_configured:
            raise WebSyncError("Chưa nhập đủ Link API và Auth Token trong mục Config API.")

        url = _build_action_url(self.config.api_url, action)
        headers = {
            "Authorization": f"Bearer {self.config.token.strip()}",
            "Accept": "application/json",
            "X-Tool-Schema": "1.0",
            "User-Agent": "273FootballManagementTool/1.0",
        }
        if extra_headers:
            headers.update(extra_headers)

        data_bytes = None
        if payload is not None:
            headers["Content-Type"] = "application/json; charset=utf-8"
            data_bytes = json.dumps(payload, ensure_ascii=False).encode("utf-8")

        req = urllib.request.Request(url, data=data_bytes, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=self.config.timeout_sec) as resp:
                raw = resp.read().decode("utf-8", "replace")
                parsed = json.loads(raw) if raw.strip() else {}
                if isinstance(parsed, dict) and parsed.get("ok") is False:
                    raise WebSyncError(
                        str(parsed.get("error") or "Website API trả về trạng thái thất bại."),
                        status_code=resp.status,
                        body=parsed,
                    )
                return parsed
        except urllib.error.HTTPError as exc:
            err_raw = exc.read().decode("utf-8", "replace")
            err_json = None
            detail = f"HTTP {exc.code}"
            try:
                err_json = json.loads(err_raw)
                if isinstance(err_json, dict) and err_json.get("error"):
                    detail = f"HTTP {exc.code}: {err_json['error']}"
            except Exception:
                if err_raw.strip():
                    detail = f"HTTP {exc.code}: {err_raw.strip()[:240]}"
            raise WebSyncError(detail, status_code=exc.code, body=err_json) from exc
        except urllib.error.URLError as exc:
            raise WebSyncError(f"Không kết nối được tới Website API: {exc.reason}") from exc
        except json.JSONDecodeError as exc:
            raise WebSyncError("Phản hồi từ Website API không phải định dạng JSON hợp lệ.") from exc

    def ping(self) -> dict:
        return self._request("GET", "ping")

    def fetch_pending_updates(self) -> dict:
        return self._request("GET", "pending_updates")

    def confirm_updates(self, payload: dict) -> dict:
        idem_key = f"{payload['batchId']}:{payload['newEditSha256']}"
        return self._request(
            "POST",
            "confirm_updates",
            payload=payload,
            extra_headers={"Idempotency-Key": idem_key},
        )


def _resolve_pes_tid_from_cmd(
    pes_tid_field,
    web_team_field,
    web_to_pes: dict[int, int],
) -> int | None:
    if pes_tid_field is not None:
        tid = int(pes_tid_field)
        return None if tid <= 0 else tid
    if web_team_field is not None:
        wt = int(web_team_field)
        if wt < 0:
            return None
        if wt in web_to_pes:
            return web_to_pes[wt]
        raise ValueError(f"Web Team ID {wt} chưa được ánh xạ với CLB nào trong 11 đội của giải.")
    return None


def apply_web_commands_to_catalog(
    catalog: Catalog,
    get_response: dict,
    league_teams: list[LeagueTeamMapping],
) -> WebBatchSession:
    """Apply `GET ?action=pending_updates` commands onto `catalog` drafts and transfers."""
    data_root = get_response.get("data") if isinstance(get_response.get("data"), dict) else get_response
    batch_id = str(
        data_root.get("batchId")
        or data_root.get("batch_id")
        or f"batch_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    )
    last_sha = data_root.get("lastEditSha256") or data_root.get("last_confirmed_edit_sha256")
    commands = data_root.get("commands") or []
    if not isinstance(commands, list):
        raise ValueError("Trường 'commands' từ GET API không phải danh sách hợp lệ.")

    web_to_pes = {m.web_team_id: m.pes_team_id for m in league_teams}
    session = WebBatchSession(batch_id=batch_id, server_last_sha256=last_sha)

    for idx, cmd in enumerate(commands):
        if not isinstance(cmd, dict):
            continue
        cmd_id = str(cmd.get("commandId") or cmd.get("command_id") or f"cmd_{idx+1}")
        cmd_type = str(cmd.get("type") or "").strip()

        try:
            if cmd_type in ("update_stats", "update_ovr"):
                pid = int(cmd.get("catalogId") or cmd.get("pes_player_id"))
                if pid not in catalog.players:
                    raise ValueError(f"Không tìm thấy cầu thủ catalogId={pid} trong game.")
                p = catalog.players[pid]
                origin = p.rating.abilities + p.rating.goalkeeping
                custom = cmd.get("customStats") or cmd.get("custom_attributes")

                if isinstance(custom, dict) and custom:
                    working = list(catalog.drafts.get(pid, origin))
                    key_to_idx = {k: i for i, k in enumerate(WEB_STAT_KEYS)}
                    for k, val in custom.items():
                        if k not in key_to_idx:
                            raise ValueError(f"Mã chỉ số không hợp lệ: {k}")
                        iv = int(val)
                        if not 40 <= iv <= 99:
                            raise ValueError(f"Chỉ số {k}={iv} vượt ngoài miền 40–99.")
                        working[key_to_idx[k]] = iv
                    new_vals = tuple(working)
                else:
                    raw_target = cmd.get("targetOvr") if "targetOvr" in cmd else cmd.get("target_ovr")
                    if raw_target is None:
                        raise ValueError("Lệnh update_stats thiếu targetOvr.")
                    target_ovr = int(raw_target)
                    new_vals, achieved = interpolate(
                        p, origin, target_ovr, catalog.players.values()
                    )
                    if achieved != target_ovr:
                        raise ValueError(
                            f"Không thể đạt đúng OVR {target_ovr} trong giới hạn vị trí (đạt tối đa {achieved})."
                        )

                if new_vals == origin:
                    catalog.drafts.pop(pid, None)
                else:
                    catalog.drafts[pid] = new_vals
                session.outcomes.append(
                    CommandOutcome(cmd_id, cmd_type, "completed", None, (pid,))
                )
                session.command_pids.add(pid)

            elif cmd_type == "transfer":
                pid = int(cmd.get("catalogId") or cmd.get("pes_player_id"))
                if pid not in catalog.players:
                    raise ValueError(f"Không tìm thấy cầu thủ catalogId={pid} trong game.")
                to_pes_tid = _resolve_pes_tid_from_cmd(
                    cmd.get("toPesTeamId", cmd.get("to_pes_team_id")),
                    cmd.get("toTeam", cmd.get("to_web_team")),
                    web_to_pes,
                )
                pref_shirt = cmd.get("preferredShirt", cmd.get("preferred_shirt"))
                pref_shirt = int(pref_shirt) if pref_shirt not in (None, "", 0) else None

                if to_pes_tid is not None and pref_shirt is not None:
                    used = {s for _, s in catalog.club_squad(to_pes_tid)}
                    if pref_shirt in used:
                        pref_shirt = None

                catalog.stage_transfer(pid, to_pes_tid, pref_shirt)
                session.outcomes.append(
                    CommandOutcome(cmd_id, cmd_type, "completed", None, (pid,))
                )
                session.command_pids.add(pid)

            elif cmd_type == "swap":
                pa = cmd.get("playerA") or {}
                pb = cmd.get("playerB") or {}
                pid_a = int(pa.get("catalogId") or cmd.get("pes_player_id_a"))
                pid_b = int(pb.get("catalogId") or cmd.get("pes_player_id_b"))
                pref_a = pa.get("preferredShirtAtNewClub")
                pref_b = pb.get("preferredShirtAtNewClub")
                pref_a = int(pref_a) if pref_a not in (None, "", 0) else None
                pref_b = int(pref_b) if pref_b not in (None, "", 0) else None

                club_a, _ = catalog.player_club(pid_a)
                club_b, _ = catalog.player_club(pid_b)
                if club_b is not None and pref_a is not None:
                    used_b = {s for p_id, s in catalog.club_squad(club_b.tid) if p_id != pid_b}
                    if pref_a in used_b:
                        pref_a = None
                if club_a is not None and pref_b is not None:
                    used_a = {s for p_id, s in catalog.club_squad(club_a.tid) if p_id != pid_a}
                    if pref_b in used_a:
                        pref_b = None

                catalog.stage_swap(pid_a, pref_a, pid_b, pref_b)
                session.outcomes.append(
                    CommandOutcome(cmd_id, cmd_type, "completed", None, (pid_a, pid_b))
                )
                session.command_pids.update((pid_a, pid_b))

            else:
                raise ValueError(f"Loại lệnh chưa hỗ trợ: {cmd_type!r}")

        except (ValueError, KeyError, TypeError) as exc:
            session.outcomes.append(
                CommandOutcome(cmd_id, cmd_type or "unknown", "rejected", str(exc), ())
            )

    return session


def build_confirm_post_payload(
    catalog: Catalog,
    league_teams: list[LeagueTeamMapping],
    previous_sha256: str,
    new_sha256: str,
    session: WebBatchSession | None = None,
    force_sync: bool = False,
) -> dict:
    """Build the Phase 4 `POST ?action=confirm_updates` payload after saving EDIT00000000."""
    pes_map = {m.pes_team_id: m for m in league_teams}
    batch_id = (
        session.batch_id
        if session is not None
        else f"manual_{datetime.now().strftime('%Y%m%d_%H%M%S')}"
    )

    touched_pids: set[int] = set(catalog.drafts.keys())
    for rec in catalog.transfer_records:
        touched_pids.add(rec.pid)
        if rec.swap_pid is not None:
            touched_pids.add(rec.swap_pid)
    if session is not None:
        touched_pids.update(session.command_pids)

    updated_players = [
        serialize_web_player(
            catalog,
            pid,
            pes_map,
            use_draft=True,
            include_diff_from_base=True,
        )
        for pid in sorted(touched_pids)
        if pid in catalog.players
    ]

    cmd_pids = session.command_pids if session is not None else set()
    manual_player_ids = sorted(pid for pid in catalog.drafts if pid not in cmd_pids)
    manual_transfers = []
    for rec in catalog.transfer_records:
        involved = {rec.pid} | ({rec.swap_pid} if rec.swap_pid is not None else set())
        if not involved.issubset(cmd_pids):
            manual_transfers.append(
                {
                    "type": "swap" if rec.is_swap else "transfer",
                    "catalogId": rec.pid,
                    "swapCatalogId": rec.swap_pid,
                    "fromPesTeamId": rec.from_tid,
                    "toPesTeamId": rec.to_tid,
                    "shirt": rec.shirt,
                    "swapToShirt": rec.swap_to_shirt,
                }
            )

    return {
        "schemaVersion": "1.0",
        "batchId": batch_id,
        "forceSync": force_sync,
        "previousEditSha256": previous_sha256,
        "newEditSha256": new_sha256,
        "completedAt": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
        "commandResults": [o.to_api_dict() for o in (session.outcomes if session else ())],
        "updatedPlayers": updated_players,
        "manualTransactions": {
            "playerUpdates": manual_player_ids,
            "transfers": manual_transfers,
        },
    }
