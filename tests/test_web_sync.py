"""Tests for Phase 1 Master JSON export and Phase 3-4 Website API Sync (DPAPI, GET, POST)."""

from __future__ import annotations

import hashlib
import json
import tempfile
import threading
import unittest
import urllib.parse
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from fl27.studio import Catalog
from fl27.web_sync import (
    WEB_STAT_KEYS,
    ApiConfig,
    WebApiClient,
    WebSyncError,
    apply_web_commands_to_catalog,
    build_confirm_post_payload,
    default_league_mappings,
    export_master_players_json,
    protect_secret,
    unprotect_secret,
)


class _MockWebApiState:
    def __init__(self, expected_token: str, pending_payload: dict):
        self.expected_token = expected_token
        self.pending_payload = pending_payload
        self.last_sha256: str | None = None
        self.received_posts: list[tuple[dict, dict[str, str]]] = []


def _make_handler(state: _MockWebApiState):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format, *args):
            pass

        def _send_json(self, status: int, body: dict) -> None:
            raw = json.dumps(body, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def _check_auth(self) -> bool:
            auth = self.headers.get("Authorization", "")
            if auth != f"Bearer {state.expected_token}":
                self._send_json(401, {"ok": False, "error": "Invalid or unauthorized API token"})
                return False
            return True

        def do_GET(self) -> None:
            if not self._check_auth():
                return
            query = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(self.path).query))
            action = query.get("action")
            if action == "ping":
                self._send_json(
                    200,
                    {
                        "ok": True,
                        "leagueName": "273 Đấu Đá — PES Xóm League",
                        "pendingCount": len(state.pending_payload.get("commands", [])),
                        "lastEditSha256": state.last_sha256,
                    },
                )
            elif action == "pending_updates":
                body = dict(state.pending_payload)
                body["lastEditSha256"] = state.last_sha256
                self._send_json(200, body)
            else:
                self._send_json(404, {"ok": False, "error": f"Unknown GET action: {action}"})

        def do_POST(self) -> None:
            if not self._check_auth():
                return
            query = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(self.path).query))
            action = query.get("action")
            if action != "confirm_updates":
                self._send_json(404, {"ok": False, "error": f"Unknown POST action: {action}"})
                return
            length = int(self.headers.get("Content-Length", "0"))
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
            headers_snapshot = {k: v for k, v in self.headers.items()}
            state.received_posts.append((payload, headers_snapshot))

            if (
                state.last_sha256
                and payload.get("previousEditSha256") != state.last_sha256
                and not payload.get("forceSync")
            ):
                self._send_json(
                    409,
                    {
                        "ok": False,
                        "error": "Conflict: previousEditSha256 does not match server lastEditSha256",
                    },
                )
                return

            state.last_sha256 = payload["newEditSha256"]
            self._send_json(
                200,
                {
                    "ok": True,
                    "batchId": payload["batchId"],
                    "confirmedCommands": len(payload.get("commandResults", [])),
                    "updatedPlayersCount": len(payload.get("updatedPlayers", [])),
                },
            )

    return Handler


class WebSyncTests(unittest.TestCase):
    def test_phase3_dpapi_secret_roundtrip(self):
        secret = "273_live_bearer_secret_token_!@#$%^&*()"
        protected = protect_secret(secret)
        self.assertNotEqual(protected, secret)
        self.assertNotIn(secret, protected)
        self.assertTrue(protected.startswith(("dpapi:", "b64:")))
        self.assertEqual(unprotect_secret(protected), secret)
        self.assertEqual(protect_secret(""), "")
        self.assertEqual(unprotect_secret(""), "")

    def test_phase1_master_export_and_phase4_get_post_lifecycle(self):
        game_dir = Path(r"C:\Games\SP Football Life 2027")
        baseline = Path("data/p0/baseline/EDIT00000000")
        if not (game_dir.is_dir() and baseline.is_file()):
            self.skipTest("Cần bản cài FL27 cục bộ và baseline EDIT để chạy kiểm thử tích hợp.")

        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            save_dir = tmp_path / "save"
            save_dir.mkdir()
            edit_path = save_dir / "EDIT00000000"
            edit_path.write_bytes(baseline.read_bytes())

            cat = Catalog(game_dir, edit_path)
            mappings = default_league_mappings(cat)
            self.assertEqual(len(mappings), 11)
            mapped_pes_ids = {m.pes_team_id for m in mappings}
            mapped_web_ids = {m.web_team_id for m in mappings}

            out_dir = tmp_path / "desktop"
            json_path, master = export_master_players_json(cat, mappings, out_dir)
            self.assertTrue(json_path.is_file())
            self.assertEqual(master["totalPlayers"], len(cat.players))
            self.assertEqual(master["leagueTeamsCount"], 11)
            self.assertEqual(
                master["leaguePlayersCount"] + master["freeAgentsCount"], master["totalPlayers"]
            )
            self.assertGreater(master["leaguePlayersCount"], 200)

            for entry in master["players"]:
                self.assertEqual(tuple(entry["stats"].keys()), WEB_STAT_KEYS)
                self.assertTrue(all(40 <= v <= 99 for v in entry["stats"].values()))
                if entry["isFreeAgent"]:
                    self.assertEqual(entry["team"], -1)
                    self.assertIsNone(entry["pesTeamId"])
                    self.assertEqual(entry["shirt"], 0)
                else:
                    self.assertIn(entry["team"], mapped_web_ids)
                    self.assertIn(entry["pesTeamId"], mapped_pes_ids)
                    self.assertGreaterEqual(entry["shirt"], 1)

            arsenal_squad = [pid for pid, _ in cat.club_squad(101)]
            stat_pid = next(
                pid
                for pid in arsenal_squad
                if cat.players[pid].rating.registered_position != 0
                and 65 <= cat.players[pid].rating.overall <= 84
            )
            target_ovr = cat.players[stat_pid].rating.overall + 2

            recruit_pid = next(
                pid
                for pid, pl in cat.players.items()
                if pl.rating.registered_position != 0
                and (cat.player_club(pid)[0] is None or cat.player_club(pid)[0].tid not in mapped_pes_ids)
            )

            liv_pid = next(
                pid for pid, _ in cat.club_squad(103) if cat.players[pid].rating.registered_position != 0
            )
            mci_pid = next(
                pid for pid, _ in cat.club_squad(173) if cat.players[pid].rating.registered_position != 0
            )

            pending_get_payload = {
                "ok": True,
                "schemaVersion": "1.0",
                "batchId": "batch_test_2026_01",
                "commands": [
                    {
                        "commandId": "cmd_stat_1",
                        "type": "update_stats",
                        "catalogId": stat_pid,
                        "targetOvr": target_ovr,
                    },
                    {
                        "commandId": "cmd_tr_2",
                        "type": "transfer",
                        "catalogId": recruit_pid,
                        "toTeam": 3,
                        "preferredShirt": 88,
                    },
                    {
                        "commandId": "cmd_sw_3",
                        "type": "swap",
                        "playerA": {"catalogId": liv_pid, "preferredShirtAtNewClub": 77},
                        "playerB": {"catalogId": mci_pid, "preferredShirtAtNewClub": 66},
                    },
                    {
                        "commandId": "cmd_bad_4",
                        "type": "update_stats",
                        "catalogId": 999999999,
                        "targetOvr": 80,
                    },
                ],
            }

            state = _MockWebApiState("secret_token_273", pending_get_payload)
            state.last_sha256 = cat.hash.hex()
            server = HTTPServer(("127.0.0.1", 0), _make_handler(state))
            port = server.server_port
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                api_url = f"http://127.0.0.1:{port}/api.php?module=tool_sync"

                bad_client = WebApiClient(ApiConfig(api_url=api_url, token="wrong_token"))
                with self.assertRaises(WebSyncError) as ctx401:
                    bad_client.ping()
                self.assertEqual(ctx401.exception.status_code, 401)

                client = WebApiClient(ApiConfig(api_url=api_url, token="secret_token_273"))
                ping_resp = client.ping()
                self.assertTrue(ping_resp["ok"])
                self.assertEqual(ping_resp["pendingCount"], 4)

                get_resp = client.fetch_pending_updates()
                session = apply_web_commands_to_catalog(cat, get_resp, mappings)
                self.assertEqual(session.batch_id, "batch_test_2026_01")
                self.assertEqual(session.completed_count, 3)
                self.assertEqual(session.rejected_count, 1)
                self.assertIn(stat_pid, cat.drafts)
                self.assertEqual(len(cat.transfer_records), 2)

                prev_sha = cat.hash.hex()
                save_res = cat.save_to_game(save_dir, max_backups=3)
                new_sha = hashlib.sha256(save_res.edit_path.read_bytes()).hexdigest()
                self.assertNotEqual(prev_sha, new_sha)

                post_payload = build_confirm_post_payload(
                    cat,
                    mappings,
                    previous_sha256=prev_sha,
                    new_sha256=new_sha,
                    session=session,
                    force_sync=False,
                )
                post_resp = client.confirm_updates(post_payload)
                self.assertTrue(post_resp["ok"])
                self.assertEqual(len(state.received_posts), 1)

                sent_body, sent_headers = state.received_posts[0]
                self.assertEqual(
                    sent_headers.get("Idempotency-Key"), f"batch_test_2026_01:{new_sha}"
                )
                self.assertEqual(len(sent_body["commandResults"]), 4)
                by_id = {p["catalogId"]: p for p in sent_body["updatedPlayers"]}
                self.assertEqual(by_id[stat_pid]["rating"], target_ovr)
                self.assertGreater(len(by_id[stat_pid]["changedStats"]), 0)
                self.assertEqual(by_id[recruit_pid]["team"], 3)
                self.assertEqual(by_id[recruit_pid]["pesTeamId"], 102)
                self.assertFalse(by_id[recruit_pid]["isFreeAgent"])
                self.assertEqual(by_id[liv_pid]["team"], 0)
                self.assertEqual(by_id[mci_pid]["team"], 1)

                stale_payload = dict(post_payload, previousEditSha256="0" * 64, forceSync=False)
                with self.assertRaises(WebSyncError) as ctx409:
                    client.confirm_updates(stale_payload)
                self.assertEqual(ctx409.exception.status_code, 409)

                forced_resp = client.confirm_updates(dict(stale_payload, forceSync=True))
                self.assertTrue(forced_resp["ok"])
            finally:
                server.shutdown()
                server.server_close()


if __name__ == "__main__":
    unittest.main()
