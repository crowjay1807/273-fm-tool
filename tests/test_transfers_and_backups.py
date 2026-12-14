import json
import os
import struct
import tempfile
import time
import unittest
import zlib
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QMimeData, QPoint, Qt
from PySide6.QtTest import QTest
from unittest.mock import patch
from PySide6.QtWidgets import QApplication

from fl27.desktop import (
    APP_TITLE,
    FOOTER_SIGNATURE,
    PLAYER_MIME,
    RELOAD_GAME_NOTICE,
    Window,
    _decode_player_mime,
    load_app_icon,
    load_brand_pixmap,
)
from fl27.formats.edit import ABILITY_FIELDS, DATA_SIZE, Edit
from fl27.players import put
from fl27.studio import Catalog, Player, list_edit_backups
from fl27.transfers import (
    GAMEPLAN_STRIDE,
    GAMEPLAN_TABLE_START,
    LEAGUE_CLASSIC,
    LEAGUE_FREE_AGENT,
    MAX_SQUAD,
    MIN_CLUB_SQUAD,
    REGION_EUROPE,
    REGION_OTHER,
    ROSTER_STRIDE,
    ROSTER_TABLE_START,
    TEAM_STRIDE,
    TEAM_TABLE_START,
    apply_swap_step,
    apply_transfer_step,
    load_teams,
    replay_transfers,
    verify_team_invariants,
)
from fl27.vendor.rating import PlayerAbilities


def _synthetic_player(pid: int, pos: int, ovr_attr: int = 75) -> Player:
    profile = PlayerAbilities(pos, (2,) * 13, (ovr_attr,) * 20, (ovr_attr,) * 5, 2)
    rec = bytearray(312)
    for off in (0, 4, 240):
        struct.pack_into("<I", rec, off, pid)
    name_bytes = f"Player {pid}".encode("utf-8")
    rec[54 : 54 + len(name_bytes)] = name_bytes
    for (off, shift), val in zip(ABILITY_FIELDS, (ovr_attr,) * 25, strict=True):
        put(rec, off * 8 + shift, 7, val)
    return Player(pid, bytes(rec), profile, (), "fixture", None)


def _synthetic_cpk_team(tid: int, name: str, is_national: bool = False) -> bytes:
    row = bytearray(1532)
    struct.pack_into("<I", row, 8, tid)
    encoded = name.encode("utf-8")[:69]
    row[368 : 368 + len(encoded)] = encoded
    if is_national:
        put(row, 671, 1, 1)
    return bytes(row)


def _build_edit_with_teams(team_specs: list[tuple[int, str, list[tuple[int, int]]]]) -> bytearray:
    data = bytearray(DATA_SIZE)
    count = len(team_specs)
    struct.pack_into("<H", data, 100, count)
    struct.pack_into("<H", data, 112, count)
    struct.pack_into("<H", data, 116, count)

    for idx, (tid, name, squad) in enumerate(team_specs):
        at_t = TEAM_TABLE_START + idx * TEAM_STRIDE
        at_r = ROSTER_TABLE_START + idx * ROSTER_STRIDE
        at_g = GAMEPLAN_TABLE_START + idx * GAMEPLAN_STRIDE

        struct.pack_into("<I", data, at_t, tid)
        encoded = name.encode("utf-8")[:69]
        data[at_t + 104 : at_t + 104 + len(encoded)] = encoded

        struct.pack_into("<I", data, at_r, tid)
        pids = [p for p, _ in squad] + [0] * (MAX_SQUAD - len(squad))
        shirts = [s for _, s in squad] + [0] * (MAX_SQUAD - len(squad))
        struct.pack_into("<40I", data, at_r + 4, *pids)
        struct.pack_into("<40H", data, at_r + 164, *shirts)

        struct.pack_into("<I", data, at_g, tid)
        if squad:
            data[at_g + 484 : at_g + 524] = bytes(range(MAX_SQUAD))
            data[at_g + 524 : at_g + 534] = bytes([1, 2, 2, 2, 2, 2, 0xFF, 0xFF, 0xFF, 3])
        else:
            data[at_g + 484 : at_g + 524] = bytes([0xFF] * MAX_SQUAD)
            data[at_g + 524 : at_g + 534] = bytes([0xFF] * 10)
    return data


def _wrap_edit(data: bytes) -> Edit:
    meta = bytearray(208)
    struct.pack_into("<4I", meta, 64, len(data), 3, 5, 1)
    meta[144:148] = b"EDIT"
    meta[176:197] = b"SP Football Life 2027"
    return Edit(bytes(range(64)) * 5, bytes(meta), b"hello", b"abc", data, b"X\0")


class TransferAndBackupTests(unittest.TestCase):
    def setUp(self):
        self.players: dict[int, Player] = {}
        club_a_squad = []
        for slot in range(18):
            pid = 1000 + slot
            pos = 0 if slot in (0, 11) else 5
            self.players[pid] = _synthetic_player(pid, pos, 76 + (slot % 8))
            club_a_squad.append((pid, slot + 1))

        club_b_squad = []
        for slot in range(17):
            pid = 2000 + slot
            pos = 0 if slot == 0 else 8
            self.players[pid] = _synthetic_player(pid, pos, 74 + (slot % 7))
            club_b_squad.append((pid, slot + 1))

        nat_squad = [(1000, 1), (1003, 23)] + [(2001 + i, i + 2) for i in range(15)] + [(2000, 12)]

        self.players[9001] = _synthetic_player(9001, 12, 82)

        self.cpk_teams = {
            50: _synthetic_cpk_team(50, "Ecuador", is_national=True),
            101: _synthetic_cpk_team(101, "Chelsea FC", is_national=False),
            102: _synthetic_cpk_team(102, "Arsenal FC", is_national=False),
            140: _synthetic_cpk_team(140, "ML Default Europe", is_national=False),
        }
        self.base_data = _build_edit_with_teams(
            [
                (50, "Ecuador", nat_squad),
                (101, "Chelsea FC", club_a_squad),
                (102, "Arsenal FC", club_b_squad),
                (140, "-", [(9001, 9)]),
            ]
        )
        self.players[9002] = _synthetic_player(9002, 9, 80)
        self.team_infos = load_teams(self.base_data, self.cpk_teams)

    def test_starter_and_starting_gk_transfers_preserve_gameplan_and_national_team(self):
        data = bytearray(self.base_data)
        rec_gk = apply_transfer_step(data, self.team_infos, self.players, {}, 1000, 102, None)
        self.assertEqual(rec_gk.from_tid, 101)
        self.assertEqual(rec_gk.to_tid, 102)
        verify_team_invariants(data, self.team_infos[101], self.players)
        verify_team_invariants(data, self.team_infos[102], self.players)

        rec_pk = apply_transfer_step(data, self.team_infos, self.players, {}, 1003, 102, 25)
        self.assertEqual(rec_pk.shirt, 25)
        verify_team_invariants(data, self.team_infos[101], self.players)
        verify_team_invariants(data, self.team_infos[102], self.players)

        nat_pids = struct.unpack_from("<40I", data, ROSTER_TABLE_START + 0 * ROSTER_STRIDE + 4)
        self.assertIn(1003, nat_pids)

    def test_free_agent_signing_and_release(self):
        data = bytearray(self.base_data)
        rec_in = apply_transfer_step(data, self.team_infos, self.players, {}, 9002, 101, 99)
        self.assertIsNone(rec_in.from_tid)
        self.assertEqual(rec_in.to_tid, 101)
        self.assertEqual(rec_in.shirt, 99)

        rec_out = apply_transfer_step(data, self.team_infos, self.players, {}, 9002, None, None)
        self.assertEqual(rec_out.from_tid, 101)
        self.assertIsNone(rec_out.to_tid)
        verify_team_invariants(data, self.team_infos[101], self.players)

    def test_boundaries_last_gk_min_squad_max_squad_duplicate_shirt_and_internal_team(self):
        data = bytearray(self.base_data)
        with self.assertRaisesRegex(ValueError, "GK"):
            apply_transfer_step(data, self.team_infos, self.players, {}, 2000, 101, None)

        apply_transfer_step(data, self.team_infos, self.players, {}, 2001, None, None)
        with self.assertRaisesRegex(ValueError, str(MIN_CLUB_SQUAD)):
            apply_transfer_step(data, self.team_infos, self.players, {}, 2002, None, None)

        with self.assertRaisesRegex(ValueError, "Số áo"):
            apply_transfer_step(bytearray(self.base_data), self.team_infos, self.players, {}, 9002, 101, 1)

        with self.assertRaisesRegex(ValueError, "không hỗ trợ"):
            apply_transfer_step(bytearray(self.base_data), self.team_infos, self.players, {}, 9001, 101, None)

        full_data = bytearray(self.base_data)
        for extra in range(22):
            extra_pid = 5000 + extra
            self.players[extra_pid] = _synthetic_player(extra_pid, 6, 72)
            apply_transfer_step(full_data, self.team_infos, self.players, {}, extra_pid, 101, None)
        self.players[5999] = _synthetic_player(5999, 6, 72)
        with self.assertRaisesRegex(ValueError, str(MAX_SQUAD)):
            apply_transfer_step(full_data, self.team_infos, self.players, {}, 5999, 101, None)

    def test_atomic_swap_at_squad_caps_gk_swap_and_vacated_shirt(self):
        data = bytearray(self.base_data)
        for extra in range(22):
            extra_pid = 6000 + extra
            self.players[extra_pid] = _synthetic_player(extra_pid, 6, 73)
            apply_transfer_step(data, self.team_infos, self.players, {}, extra_pid, 101, None)
        apply_transfer_step(data, self.team_infos, self.players, {}, 2016, None, None)

        rec = apply_swap_step(data, self.team_infos, self.players, {}, 1001, 2, 2001, 2)
        self.assertTrue(rec.is_swap)
        self.assertEqual(rec.shirt, 2)
        self.assertEqual(rec.swap_to_shirt, 2)
        verify_team_invariants(data, self.team_infos[101], self.players)
        verify_team_invariants(data, self.team_infos[102], self.players)

        with self.assertRaisesRegex(ValueError, "GK"):
            apply_swap_step(bytearray(data), self.team_infos, self.players, {}, 1002, None, 2000, None)
        rec_gk = apply_swap_step(data, self.team_infos, self.players, {}, 1000, 1, 2000, 1)
        self.assertEqual(rec_gk.swap_pid, 2000)
        verify_team_invariants(data, self.team_infos[101], self.players)
        verify_team_invariants(data, self.team_infos[102], self.players)

    def test_real_catalog_backup_rotation_keeps_max_3_and_ui_elements(self):
        game_dir = Path(r"C:\Games\SP Football Life 2027")
        baseline = Path("data/p0/baseline/EDIT00000000")
        if not (game_dir.is_dir() and baseline.is_file()):
            self.skipTest("Cần bản cài FL27 cục bộ và baseline EDIT để chạy kiểm thử tích hợp.")

        app = QApplication.instance() or QApplication([])
        window = Window(autoload=False)
        self.assertEqual(APP_TITLE, "273 FM Tool v1.0.0")
        self.assertEqual(window.windowTitle(), "273 FM Tool v1.0.0")
        self.assertFalse(window.windowIcon().isNull())
        self.assertFalse(load_brand_pixmap(60).isNull())
        self.assertFalse(load_app_icon().isNull())
        initial_mode = window.theme_mode
        window.toggle_theme_mode()
        self.assertNotEqual(window.theme_mode, initial_mode)
        window.toggle_theme_mode()
        self.assertEqual(window.theme_mode, initial_mode)
        self.assertEqual(FOOTER_SIGNATURE, "Jay Ho - Vua Bóng Đá 273")
        self.assertEqual(window.footer_credit.text(), "Jay Ho - Vua Bóng Đá 273")
        self.assertFalse(hasattr(window, "credit_label"))
        self.assertEqual(window.update_btn.text(), "Update")
        self.assertEqual(window.main_tabs.count(), 3)
        self.assertEqual(window.main_tabs.tabText(0), "Chỉnh sửa cầu thủ")
        self.assertEqual(window.main_tabs.tabText(1), "Chỉnh sửa đội bóng")
        self.assertEqual(window.main_tabs.tabText(2), "Config")
        self.assertEqual(window.team_tabs.count(), 1)
        self.assertEqual(window.team_tabs.tabText(0), "Transfer")
        self.assertEqual(window.op_tabs.count(), 3)

        with tempfile.TemporaryDirectory() as tmp:
            save_dir = Path(tmp) / "save"
            save_dir.mkdir()
            edit_file = save_dir / "EDIT00000000"
            edit_file.write_bytes(baseline.read_bytes())

            self.assertTrue(window.load(game_dir, save_dir, diagnostic=True))
            cat = window.catalog

            self.assertTrue(window.main_tabs.widget(2).isAncestorOf(window.open_btn))
            self.assertEqual(window.save_location.text(), str(edit_file))
            picker = window.left_club_picker
            picker.select_target(102)
            self.assertFalse(picker.club_combo.itemIcon(picker.club_combo.currentIndex()).isNull())
            self.assertFalse(picker.league_combo.itemIcon(picker.league_combo.currentIndex()).isNull())
            window.main_tabs.setCurrentIndex(1)
            window.show()
            app.processEvents()
            view = window.left_squad_table
            cell = view.visualRect(view.model().index(0, 0)).center()
            with patch.object(view, "startDrag") as start:
                QTest.mousePress(view.viewport(), Qt.LeftButton, pos=cell)
                QTest.mouseMove(view.viewport(), cell + QPoint(22, 0))
                QTest.mouseMove(view.viewport(), cell + QPoint(35, 0))
                QTest.mouseRelease(view.viewport(), Qt.LeftButton, pos=cell + QPoint(35, 0))
                start.assert_called_once()

            eu_leagues = cat.leagues_in_region(REGION_EUROPE)
            self.assertIn("Premier League", eu_leagues)
            self.assertIn("Bundesliga", eu_leagues)
            other_leagues = cat.leagues_in_region(REGION_OTHER, include_free_agent=True)
            self.assertIn(LEAGUE_CLASSIC, other_leagues)
            self.assertIn(LEAGUE_FREE_AGENT, other_leagues)
            self.assertEqual(len(cat.clubs_in_league(REGION_OTHER, LEAGUE_CLASSIC)), 11)

            window.op2_scout_model.search(
                exclude_tid=102, query="", pos_index=5, stat_index=16, min_val=90, max_val=99
            )
            self.assertGreater(window.op2_scout_model.rowCount(), 0)

            was_fav = 102 in window.favourite_clubs
            window._toggle_favourite_club(102)
            self.assertEqual(102 in window.favourite_clubs, not was_fav)
            window._toggle_favourite_club(102)

            p67 = next(pl for pl in cat.players.values() if pl.rating.overall == 67)
            row67 = window.model.ids.index(p67.pid)
            window.table.selectRow(row67)
            orig67 = p67.rating.abilities + p67.rating.goalkeeping
            self.assertTrue(all(b.property("diffState") == "same" for b in window.spins))

            window.target.setValue(70)
            window.propose()
            self.assertEqual(window.target.value(), 70)
            states_up = [b.property("diffState") for b in window.spins]
            self.assertIn("up", states_up)
            self.assertNotIn("down", states_up)
            self.assertIn("same", states_up)

            window.target.setValue(67)
            window.propose()
            self.assertEqual(window.values(), orig67)
            self.assertNotIn(p67.pid, cat.drafts)
            self.assertTrue(all(b.property("diffState") == "same" for b in window.spins))

            window.target.setValue(65)
            window.propose()
            states_dn = [b.property("diffState") for b in window.spins]
            self.assertIn("down", states_dn)
            self.assertNotIn("up", states_dn)
            window.revert()

            mime = QMimeData()
            mime.setData(PLAYER_MIME, json.dumps({"pid": 91818, "source": "op2"}).encode("utf-8"))
            self.assertEqual(_decode_player_mime(mime), (91818, "op2"))

            window.left_club_picker.select_target(102)
            window._on_drop_recruit_to_left(91818, "op2")
            self.assertEqual(cat.player_club(91818)[0].tid, 102)

            window.op1_dest_picker.select_target(101)
            window._on_drop_transfer_out_op1(91818, "left")
            self.assertEqual(cat.player_club(91818)[0].tid, 101)

            window.swap_picker_1.select_target(102)
            window.swap_picker_2.select_target(109)
            p_rm = cat.club_squad(109)[5][0]
            window._on_drop_swap(pid_from_1=143196, pid_from_2=p_rm)
            self.assertEqual(cat.player_club(143196)[0].tid, 109)
            self.assertEqual(cat.player_club(p_rm)[0].tid, 102)

            for pid, boost in ((143196, 2), (91818, 1)):
                p = cat.players[pid]
                vals = list(p.rating.abilities + p.rating.goalkeeping)
                idx = 16 if pid == 143196 else 21
                vals[idx] = min(99, vals[idx] + boost)
                cat.drafts[pid] = tuple(vals)

            desktop_dir = Path(tmp) / "Desktop"
            res1 = cat.save_to_game(max_backups=3, export_json_dir=desktop_dir)
            self.assertEqual(res1.updated_players, 2)
            self.assertEqual(res1.applied_transfers, 2)
            self.assertEqual(len(res1.kept_backups), 1)
            self.assertTrue(res1.backup_path.name.endswith(".bak"))
            self.assertIsNotNone(res1.json_path)
            self.assertTrue(res1.json_path.is_file())

            exported_json = json.loads(res1.json_path.read_text(encoding="utf-8"))
            self.assertEqual(exported_json["status"], "applied")
            self.assertEqual(exported_json["summary"]["updated_players_count"], 2)
            self.assertEqual(exported_json["summary"]["transfers_count"], 2)
            self.assertEqual(
                {t["type"] for t in exported_json["transfers"]},
                {"transfer", "swap"},
            )

            for extra_step in range(3):
                cat.reload_save(edit_file)
                p = cat.players[91818]
                vals = list(p.rating.abilities + p.rating.goalkeeping)
                vals[21] = 84 + extra_step
                cat.drafts = {91818: tuple(vals)}
                time.sleep(0.01)
                res = cat.save_to_game(max_backups=3)

            baks = list_edit_backups(save_dir, "EDIT00000000")
            self.assertEqual(len(baks), 3)
            self.assertEqual(len(res.kept_backups), 3)

            cat.drafts = {91818: tuple(vals)}
            with self.assertRaisesRegex(ValueError, "thay đổi"):
                cat.save_to_game(max_backups=3)

        self.assertIn("mở game để nạp dữ liệu mới", RELOAD_GAME_NOTICE)


if __name__ == "__main__":
    unittest.main()
