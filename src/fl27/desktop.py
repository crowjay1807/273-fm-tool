"""Windows desktop editor for 273 FM Tool v1.0.0."""

import ctypes
import json
import os
import sys
import unicodedata
from pathlib import Path

os.environ.setdefault("QT_API", "pyside6")

from PySide6.QtCore import (
    QAbstractTableModel,
    QMimeData,
    QModelIndex,
    QSettings,
    QSize,
    QStandardPaths,
    Qt,
    QTimer,
    Signal,
)
from PySide6.QtGui import QColor, QDrag, QFont, QGuiApplication, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import (
    QAbstractItemView,
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QSplitter,
    QTabWidget,
    QTableView,
    QTableWidget,
    QTableWidgetItem,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from fl27.badges import game_badges
from fl27.growth import interpolate
from fl27.players import FLAG_NAMES, STYLES, bits, name_at
from fl27.studio import Catalog, list_edit_backups, rerate, resolve_save_file, validate_game_dir
from fl27.transfers import (
    LEAGUE_CLASSIC,
    LEAGUE_FREE_AGENT,
    MAX_SQUAD,
    MIN_CLUB_SQUAD,
    REGION_EUROPE,
    REGION_FAVOURITES,
    REGION_ORDER,
    REGION_OTHER,
    suggest_shirt,
)
from fl27.vendor.rating import ABILITY_NAMES, GOALKEEPING_NAMES, POSITION_NAMES, position_rating
from fl27.web_sync import (
    ApiConfig,
    LeagueTeamMapping,
    WebApiClient,
    WebBatchSession,
    WebSyncError,
    apply_web_commands_to_catalog,
    build_confirm_post_payload,
    default_league_mappings,
    export_master_players_json,
    protect_secret,
    unprotect_secret,
)

try:
    import qdarktheme
except Exception:
    qdarktheme = None

try:
    import qtawesome as qta
except Exception:
    qta = None

APP_TITLE = "273 FM Tool v1.0.0"
SETTINGS_APP_KEY = "273 Football Management Tool"
FOOTER_SIGNATURE = "Jay Ho - Vua Bóng Đá 273"
PLAYER_MIME = "application/x-273fmt-player"
RELOAD_GAME_NOTICE = (
    "GHI CHÚ QUAN TRỌNG: Hãy mở game để nạp dữ liệu mới trước khi thực hiện thay đổi tiếp theo!"
)


def qta_icon(icon_name: str, color: str | None = None) -> QIcon:
    if qta is None:
        return QIcon()
    try:
        kwargs = {"color": color} if color else {}
        return qta.icon(icon_name, **kwargs)
    except Exception:
        return QIcon()


def apply_modern_theme(app: QApplication | None, mode: str = "dark") -> None:
    if app is None:
        return
    is_dark = mode != "light"
    if is_dark:
        extra_qss = """
        QWidget { font-family: 'Segoe UI', 'Inter', sans-serif; font-size: 10pt; }
        QFrame#headerCard {
            background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #111c33, stop:1 #182642);
            border: 1px solid #2b3f66;
            border-radius: 10px;
        }
        QLabel#title { color: #f8fafc; font-size: 15.5pt; font-weight: 800; letter-spacing: 0.3px; }
        QLabel#subtitleBadge {
            color: #fbbf24; font-size: 8.5pt; font-weight: 700;
            background: rgba(245, 158, 11, 0.14); border: 1px solid rgba(251, 191, 36, 0.35);
            border-radius: 4px; padding: 2px 8px;
        }
        QLabel#sectionTitle { color: #f8fafc; font-size: 13pt; font-weight: 700; }
        QLabel#scoreBadge {
            color: #fbbf24; font-size: 11pt; font-weight: 800;
            background: rgba(245, 158, 11, 0.14); border: 1px solid rgba(251, 191, 36, 0.35);
            border-radius: 6px; padding: 4px 10px;
        }
        QLabel#accentBanner { color: #38bdf8; font-weight: 700; }
        QCheckBox#accentCheck { color: #fbbf24; font-weight: 650; }
        QLabel#footerCredit { color: #fbbf24; font-weight: 700; padding: 0 10px; }
        QLabel#previous { color: #94a3b8; }
        QLabel#scanPreview {
            background: #132238; border: 1px solid #264063;
            border-radius: 6px; padding: 9px; color: #e2e8f0;
        }
        QLabel#noticeBanner {
            background: #2e2109; border: 1px solid #b45309;
            border-radius: 6px; padding: 9px; color: #fde68a;
        }
        QFrame#noticeFrame { background: #2e2109; border: 1px solid #d97706; border-radius: 7px; }
        QLabel#noticeText { color: #fde68a; font-weight: 650; }
        QPushButton { padding: 6px 13px; border-radius: 6px; font-weight: 600; }
        QPushButton#primary:enabled {
            background: #f59e0b; color: #0b1120; font-weight: 750;
            border: 1px solid #fbbf24;
        }
        QPushButton#primary:hover:enabled { background: #fbbf24; color: #090e1a; }
        QTabBar::tab { padding: 8px 15px; font-weight: 650; }
        QGroupBox { font-weight: 700; border: 1px solid #344558; background: #202a36; border-radius: 12px; margin-top: 12px; padding: 10px 4px 3px; }
        QGroupBox::title { subcontrol-origin: margin; left: 12px; padding: 0 5px; }
        QTableView, QTableWidget {
            selection-background-color: #1d4ed8; selection-color: #ffffff;
            alternate-background-color: rgba(255, 255, 255, 0.025);
        }
        QHeaderView::section { font-weight: 700; padding: 6px; }
        """
    else:
        extra_qss = """
        QWidget { font-family: 'Segoe UI', 'Inter', sans-serif; font-size: 10pt; }
        QFrame#headerCard {
            background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #ffffff, stop:1 #f0f6ff);
            border: 1px solid #cbd5e1;
            border-radius: 10px;
        }
        QLabel#title { color: #0f2742; font-size: 15.5pt; font-weight: 800; letter-spacing: 0.3px; }
        QLabel#subtitleBadge {
            color: #92400e; font-size: 8.5pt; font-weight: 700;
            background: #fef3c7; border: 1px solid #f59e0b;
            border-radius: 4px; padding: 2px 8px;
        }
        QLabel#sectionTitle { color: #0f2742; font-size: 13pt; font-weight: 700; }
        QLabel#scoreBadge {
            color: #0f2742; font-size: 11pt; font-weight: 800;
            background: #fef3c7; border: 1px solid #f59e0b;
            border-radius: 6px; padding: 4px 10px;
        }
        QLabel#accentBanner { color: #0369a1; font-weight: 700; }
        QCheckBox#accentCheck { color: #0f2742; font-weight: 650; }
        QLabel#footerCredit { color: #0f2742; font-weight: 700; padding: 0 10px; }
        QLabel#previous { color: #475569; }
        QLabel#scanPreview {
            background: #eff6ff; border: 1px solid #bfdbfe;
            border-radius: 6px; padding: 9px; color: #1e3a8a;
        }
        QLabel#noticeBanner {
            background: #fffbeb; border: 1px solid #f59e0b;
            border-radius: 6px; padding: 9px; color: #78350f;
        }
        QFrame#noticeFrame { background: #fffbeb; border: 1px solid #f59e0b; border-radius: 7px; }
        QLabel#noticeText { color: #78350f; font-weight: 650; }
        QPushButton { padding: 6px 13px; border-radius: 6px; font-weight: 600; }
        QPushButton#primary:enabled {
            background: #0f2742; color: #fbbf24; font-weight: 750;
            border: 1px solid #1e3a5f;
        }
        QPushButton#primary:hover:enabled { background: #16375c; color: #fde68a; }
        QTabBar::tab { padding: 8px 15px; font-weight: 650; }
        QGroupBox { font-weight: 700; border: 1px solid #c7d4e1; background: #f9fbff; border-radius: 12px; margin-top: 12px; padding: 10px 4px 3px; }
        QGroupBox::title { subcontrol-origin: margin; left: 12px; padding: 0 5px; }
        QTableView, QTableWidget {
            selection-background-color: #0284c7; selection-color: #ffffff;
        }
        QHeaderView::section { font-weight: 700; padding: 6px; }
        """

    if qdarktheme is not None:
        theme_key = "dark" if is_dark else "light"
        primary_hex = "#f59e0b" if is_dark else "#0284c7"
        app.setPalette(qdarktheme.load_palette(theme_key))
        base_qss = qdarktheme.load_stylesheet(
            theme_key,
            corner_shape="rounded",
            custom_colors={"primary": primary_hex},
        )
        app.setStyleSheet(base_qss + "\n" + extra_qss)
    else:
        app.setStyle("Fusion")
        app.setStyleSheet(extra_qss)


def resolve_desktop_dir() -> Path:
    loc = QStandardPaths.writableLocation(QStandardPaths.DesktopLocation)
    if loc:
        p = Path(loc)
        if p.is_dir():
            return p
    fallback = Path.home() / "Desktop"
    return fallback if fallback.is_dir() else Path.home()

LABELS = [
    s.replace("_", " ").title().replace("Gk ", "GK ")
    for s in ABILITY_NAMES + GOALKEEPING_NAMES
]
LABELS[8], LABELS[22] = "Set Piece Taking", "GK Parrying"


def asset_path(filename: str) -> Path:
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent))
    candidate = base / "assets" / filename
    if candidate.is_file():
        return candidate
    return Path(__file__).resolve().parent / "assets" / filename


def load_brand_pixmap(size: int) -> QPixmap:
    path = asset_path("logo.png")
    pix = QPixmap(str(path))
    if pix.isNull():
        return pix
    screen = QGuiApplication.primaryScreen()
    dpr = screen.devicePixelRatio() if screen is not None else 1.0
    target_px = max(1, int(round(size * dpr)))
    scaled = pix.scaled(target_px, target_px, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    scaled.setDevicePixelRatio(dpr)
    return scaled


def load_app_icon() -> QIcon:
    ico = asset_path("icon.ico")
    if ico.is_file():
        return QIcon(str(ico))
    png = asset_path("logo.png")
    return QIcon(str(png)) if png.is_file() else QIcon()


def fold(text: str) -> str:
    return "".join(
        c for c in unicodedata.normalize("NFD", text.casefold()) if not unicodedata.combining(c)
    )


def _involved_in_transfers(catalog: Catalog, pid: int) -> bool:
    return any(pid in (rec.pid, rec.swap_pid) for rec in catalog.transfer_records)


def _effective_values_and_rating(catalog: Catalog, pid: int):
    p = catalog.players[pid]
    draft = catalog.drafts.get(pid)
    if draft:
        return draft, rerate(p.rating, draft)
    return p.rating.abilities + p.rating.goalkeeping, p.rating


class RosterModel(QAbstractTableModel):
    """Main player list model for Player Editor tab."""

    def __init__(self, catalog: Catalog):
        super().__init__()
        self.catalog = catalog
        self.all_ids = sorted(catalog.players, key=lambda pid: fold(catalog.players[pid].name))
        self.labels: dict[int, str] = {}
        self.ids = list(self.all_ids)
        self._query = ""
        self.rebuild_index()

    def rebuild_index(self) -> None:
        self.labels = {
            p.pid: fold(f"{p.name} {p.pid} {' '.join(p.teams)}")
            for p in self.catalog.players.values()
        }
        self.filter(self._query)

    def filter(self, text: str) -> None:
        self._query = text
        terms = fold(text).split()
        self.beginResetModel()
        self.ids = [
            pid for pid in self.all_ids if all(term in self.labels[pid] for term in terms)
        ]
        self.endResetModel()

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.ids)

    def columnCount(self, parent=QModelIndex()):
        return 4

    def headerData(self, index, orientation, role):
        if role == Qt.DisplayRole and orientation == Qt.Horizontal:
            return ("Cầu thủ", "Vị trí", "OVR", "Đội bóng")[index]
        return None

    def data(self, index, role):
        if role != Qt.DisplayRole or not index.isValid():
            return None
        p = self.catalog.players[self.ids[index.row()]]
        _, rating = _effective_values_and_rating(self.catalog, p.pid)
        markers = ""
        if p.pid in self.catalog.drafts:
            markers += " *"
        if _involved_in_transfers(self.catalog, p.pid):
            markers += " ⇄"
        return (
            p.name + markers,
            POSITION_NAMES[rating.registered_position],
            rating.overall,
            " · ".join(p.teams) or "Free Agent",
        )[index.column()]


class TransferPlayerModel(QAbstractTableModel):
    def flags(self, index):
        flags = super().flags(index)
        if index.isValid():
            flags |= Qt.ItemIsDragEnabled
        return flags


class SquadTableModel(TransferPlayerModel):
    """Team squad table model (supports a playable Club tid or 'FREE' for Free Agents)."""

    def __init__(self, catalog: Catalog):
        super().__init__()
        self.catalog = catalog
        self.team_target: int | str | None = None
        self.query = ""
        self.rows: list[tuple[int, int | None]] = []

    def set_target(self, team_target: int | str | None, query: str = "") -> None:
        self.team_target = team_target
        self.query = query
        self.refresh()

    def set_query(self, query: str) -> None:
        self.query = query
        self.refresh()

    def refresh(self) -> None:
        terms = fold(self.query).split()
        self.beginResetModel()
        items: list[tuple[int, int | None]] = []
        if isinstance(self.team_target, int) and self.team_target in self.catalog.team_infos:
            for pid, shirt in self.catalog.club_squad(self.team_target):
                if pid in self.catalog.players:
                    p = self.catalog.players[pid]
                    pos_name = POSITION_NAMES[p.rating.registered_position]
                    hay = fold(f"{p.name} {pid} {pos_name} #{shirt}")
                    if all(t in hay for t in terms):
                        items.append((pid, shirt))
        elif self.team_target == "FREE":
            for pid, p in self.catalog.players.items():
                club_info, _ = self.catalog.player_club(pid)
                if club_info is not None:
                    continue
                pos_name = POSITION_NAMES[p.rating.registered_position]
                hay = fold(f"{p.name} {pid} {pos_name}")
                if all(t in hay for t in terms):
                    items.append((pid, None))
            items.sort(
                key=lambda pair: (
                    -_effective_values_and_rating(self.catalog, pair[0])[1].overall,
                    fold(self.catalog.players[pair[0]].name),
                )
            )
        self.rows = items
        self.endResetModel()

    def pid_at(self, row: int) -> int | None:
        return self.rows[row][0] if 0 <= row < len(self.rows) else None

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return 4

    def headerData(self, index, orientation, role):
        if role == Qt.DisplayRole and orientation == Qt.Horizontal:
            return ("Cầu thủ", "Vị trí", "OVR", "Số áo")[index]
        return None

    def data(self, index, role):
        if role != Qt.DisplayRole or not index.isValid():
            return None
        pid, shirt = self.rows[index.row()]
        p = self.catalog.players[pid]
        _, rating = _effective_values_and_rating(self.catalog, pid)
        markers = ""
        if pid in self.catalog.drafts:
            markers += " *"
        if _involved_in_transfers(self.catalog, pid):
            markers += " ⇄"
        return (
            p.name + markers,
            POSITION_NAMES[rating.registered_position],
            rating.overall,
            f"#{shirt}" if shirt is not None else "Free",
        )[index.column()]


class ScoutTableModel(TransferPlayerModel):
    """Operation 2 model: search players from other teams by Name / Stat / Position."""

    def __init__(self, catalog: Catalog):
        super().__init__()
        self.catalog = catalog
        self.exclude_tid: int | None = None
        self.query = ""
        self.pos_index: int = -1
        self.stat_index: int = -1
        self.min_val: int = 40
        self.max_val: int = 120
        self.ids: list[int] = []

    def search(
        self,
        exclude_tid: int | None,
        query: str,
        pos_index: int,
        stat_index: int,
        min_val: int,
        max_val: int,
    ) -> None:
        self.exclude_tid = exclude_tid
        self.query = query
        self.pos_index = pos_index
        self.stat_index = stat_index
        self.min_val = min(min_val, max_val)
        self.max_val = max(min_val, max_val)

        terms = fold(query).split()
        scored: list[tuple[int, int, str, int]] = []
        for pid, p in self.catalog.players.items():
            club_info, _ = self.catalog.player_club(pid)
            if club_info is not None and not club_info.playable_club:
                continue
            if exclude_tid is not None and club_info is not None and club_info.tid == exclude_tid:
                continue

            vals, rating = _effective_values_and_rating(self.catalog, pid)
            if pos_index >= 0 and rating.registered_position != pos_index:
                continue

            metric = rating.overall if stat_index < 0 else vals[stat_index]
            if not (self.min_val <= metric <= self.max_val):
                continue

            if terms:
                club_label = club_info.name if club_info is not None else "free agent"
                hay = fold(f"{p.name} {pid} {club_label} {POSITION_NAMES[rating.registered_position]}")
                if not all(t in hay for t in terms):
                    continue
            scored.append((metric, rating.overall, fold(p.name), pid))

        scored.sort(key=lambda item: (-item[0], -item[1], item[2]))
        self.beginResetModel()
        self.ids = [item[3] for item in scored]
        self.endResetModel()

    def pid_at(self, row: int) -> int | None:
        return self.ids[row] if 0 <= row < len(self.ids) else None

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.ids)

    def columnCount(self, parent=QModelIndex()):
        return 5

    def headerData(self, index, orientation, role):
        if role == Qt.DisplayRole and orientation == Qt.Horizontal:
            stat_header = "OVR" if self.stat_index < 0 else LABELS[self.stat_index]
            return ("Cầu thủ", "Vị trí", "OVR", stat_header, "CLB hiện tại")[index]
        return None

    def data(self, index, role):
        if role != Qt.DisplayRole or not index.isValid():
            return None
        pid = self.ids[index.row()]
        p = self.catalog.players[pid]
        vals, rating = _effective_values_and_rating(self.catalog, pid)
        club_info, shirt = self.catalog.player_club(pid)
        club_txt = f"{club_info.name} (#{shirt})" if club_info is not None else "Free Agent"
        metric = rating.overall if self.stat_index < 0 else vals[self.stat_index]
        markers = ""
        if pid in self.catalog.drafts:
            markers += " *"
        if _involved_in_transfers(self.catalog, pid):
            markers += " ⇄"
        return (
            p.name + markers,
            POSITION_NAMES[rating.registered_position],
            rating.overall,
            metric,
            club_txt,
        )[index.column()]


def _decode_player_mime(mime: QMimeData) -> tuple[int, str] | None:
    if not mime.hasFormat(PLAYER_MIME):
        return None
    try:
        raw = bytes(mime.data(PLAYER_MIME)).decode("utf-8")
        obj = json.loads(raw)
        return int(obj["pid"]), str(obj["source"])
    except Exception:
        return None


class TransferDragDropTable(QTableView):
    """QTableView supporting dragging player rows and dropping from accepted sources."""

    playerDropped = Signal(int, str, object)

    def __init__(self, source_tag: str, accept_sources: set[str] | None = None, parent=None):
        super().__init__(parent)
        self.source_tag = source_tag
        self.accept_sources = set(accept_sources or ())
        self.setDragEnabled(True)
        self.setAcceptDrops(bool(self.accept_sources))
        self.viewport().setAcceptDrops(bool(self.accept_sources))
        self.setDragDropMode(
            QAbstractItemView.DragDrop if self.accept_sources else QAbstractItemView.DragOnly
        )
        self.setDefaultDropAction(Qt.MoveAction)

    def _set_drop_highlight(self, active: bool) -> None:
        if active:
            self.setStyleSheet(
                "QTableView { border: 2px dashed #22c55e; background: rgba(34, 197, 94, 0.12); }"
            )
        else:
            self.setStyleSheet("")

    def startDrag(self, supportedActions) -> None:
        idx = self.currentIndex()
        model = self.model()
        if not idx.isValid() or model is None or not hasattr(model, "pid_at"):
            return
        pid = model.pid_at(idx.row())
        if pid is None:
            return

        mime = QMimeData()
        mime.setData(
            PLAYER_MIME,
            json.dumps({"pid": pid, "source": self.source_tag}).encode("utf-8"),
        )
        drag = QDrag(self)
        drag.setMimeData(mime)

        label_text = f"⇄  {model.data(model.index(idx.row(), 0), Qt.DisplayRole)}  ({model.data(model.index(idx.row(), 1), Qt.DisplayRole)} · OVR {model.data(model.index(idx.row(), 2), Qt.DisplayRole)})"
        badge = QPixmap(300, 32)
        badge.fill(Qt.transparent)
        painter = QPainter(badge)
        painter.setRenderHint(QPainter.Antialiasing, True)
        painter.setBrush(QColor("#0f2742"))
        painter.setPen(QColor("#f6c96b"))
        painter.drawRoundedRect(1, 1, 298, 30, 6, 6)
        font = QFont("Segoe UI", 9)
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(QColor("#f6c96b"))
        painter.drawText(badge.rect().adjusted(10, 0, -10, 0), Qt.AlignVCenter | Qt.AlignLeft, label_text)
        painter.end()
        drag.setPixmap(badge)

        drag.exec(Qt.CopyAction | Qt.MoveAction, Qt.MoveAction)

    def dragEnterEvent(self, event) -> None:
        parsed = _decode_player_mime(event.mimeData())
        if parsed and parsed[1] in self.accept_sources:
            self._set_drop_highlight(True)
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event) -> None:
        parsed = _decode_player_mime(event.mimeData())
        if parsed and parsed[1] in self.accept_sources:
            pos = event.position().toPoint()
            hover_idx = self.indexAt(pos)
            if hover_idx.isValid():
                self.selectRow(hover_idx.row())
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragLeaveEvent(self, event) -> None:
        self._set_drop_highlight(False)
        super().dragLeaveEvent(event)

    def dropEvent(self, event) -> None:
        self._set_drop_highlight(False)
        parsed = _decode_player_mime(event.mimeData())
        if not parsed or parsed[1] not in self.accept_sources:
            event.ignore()
            return
        dragged_pid, src = parsed
        target_pid = None
        model = self.model()
        pos = event.position().toPoint()
        drop_idx = self.indexAt(pos)
        if drop_idx.isValid() and model is not None and hasattr(model, "pid_at"):
            self.selectRow(drop_idx.row())
            target_pid = model.pid_at(drop_idx.row())
        elif self.currentIndex().isValid() and model is not None and hasattr(model, "pid_at"):
            target_pid = model.pid_at(self.currentIndex().row())

        event.acceptProposedAction()
        self.playerDropped.emit(dragged_pid, src, target_pid)


class DropTargetGroupBox(QGroupBox):
    """QGroupBox acting as a visual drop zone for Transfer drag-and-drop."""

    playerDropped = Signal(int, str)

    def __init__(self, title: str, accept_sources: set[str], parent=None):
        super().__init__(title, parent)
        self.accept_sources = set(accept_sources)
        self.setAcceptDrops(True)

    def _set_drop_highlight(self, active: bool) -> None:
        if active:
            self.setStyleSheet(
                "QGroupBox { border: 2px dashed #22c55e; background: rgba(34, 197, 94, 0.12); border-radius: 8px; }"
            )
        else:
            self.setStyleSheet("")

    def dragEnterEvent(self, event) -> None:
        parsed = _decode_player_mime(event.mimeData())
        if parsed and parsed[1] in self.accept_sources:
            self._set_drop_highlight(True)
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event) -> None:
        parsed = _decode_player_mime(event.mimeData())
        if parsed and parsed[1] in self.accept_sources:
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragLeaveEvent(self, event) -> None:
        self._set_drop_highlight(False)
        super().dragLeaveEvent(event)

    def dropEvent(self, event) -> None:
        self._set_drop_highlight(False)
        parsed = _decode_player_mime(event.mimeData())
        if not parsed or parsed[1] not in self.accept_sources:
            event.ignore()
            return
        event.acceptProposedAction()
        self.playerDropped.emit(parsed[0], parsed[1])


class ClubPickerWidget(QWidget):
    """Cascading Nation/Region -> League -> Club selector with Favourite toggle."""

    selectionChanged = Signal()
    favouriteToggled = Signal(int)

    def __init__(self, include_free_agent: bool = True, compact: bool = False, parent=None):
        super().__init__(parent)
        self.include_free_agent = include_free_agent
        self.catalog: Catalog | None = None
        self.favourites: set[int] = set()
        self._busy = False

        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        self.crest = QLabel()
        self.crest.setFixedSize(48, 48)
        row.addWidget(self.crest)
        form = QFormLayout()
        row.addLayout(form, 1)
        form.setContentsMargins(0, 0, 0, 0)
        if compact:
            form.setVerticalSpacing(4)

        self.region_combo = QComboBox()
        self.region_combo.currentIndexChanged.connect(self._on_region_changed)
        form.addRow("Khu vực / Nation:", self.region_combo)

        self.league_combo = QComboBox()
        self.league_combo.currentIndexChanged.connect(self._on_league_changed)
        form.addRow("Giải đấu / League:", self.league_combo)

        club_row = QHBoxLayout()
        self.club_combo = QComboBox()
        self.club_combo.currentIndexChanged.connect(self._on_club_changed)
        club_row.addWidget(self.club_combo, 1)

        self.fav_btn = QPushButton("☆ Favourite")
        self.fav_btn.setToolTip("Lưu hoặc bỏ lưu CLB này vào danh sách Yêu thích")
        self.fav_btn.clicked.connect(self._on_fav_clicked)
        club_row.addWidget(self.fav_btn)
        form.addRow("Câu lạc bộ (CLB):", club_row)

    def bind(
        self,
        catalog: Catalog,
        favourites: set[int],
        default_target: int | str | None = None,
    ) -> None:
        self.catalog = catalog
        self.team_icons, self.league_icons = game_badges(catalog.game)
        self.club_combo.setIconSize(QSize(26, 26))
        self.league_combo.setIconSize(QSize(26, 26))
        self.favourites = set(favourites)
        self._busy = True
        self._rebuild_regions(keep_region=None)
        self._busy = False

        if default_target is not None and self.select_target(default_target):
            return
        if self.favourites:
            first_fav = sorted(
                (t for t in self.favourites if t in catalog.team_infos),
                key=lambda t: catalog.team_infos[t].name.casefold(),
            )
            if first_fav:
                self.select_target(first_fav[0], prefer_favourites_tab=True)
                return
        idx_eu = self.region_combo.findData(REGION_EUROPE)
        if idx_eu >= 0:
            self.region_combo.setCurrentIndex(idx_eu)
        self._update_fav_btn()

    def set_favourites(self, favourites: set[int]) -> None:
        self.favourites = set(favourites)
        self.refresh_labels()

    def refresh_labels(self) -> None:
        if not self.catalog:
            return
        current_region = self.region_combo.currentData()
        current_league = self.league_combo.currentData()
        current_target = self.selected_target()

        self._busy = True
        self._rebuild_regions(keep_region=current_region)
        self._populate_leagues(keep_league=current_league)
        self._populate_clubs(keep_target=current_target)
        self._busy = False
        self._update_fav_btn()

    def selected_target(self) -> int | str | None:
        if self.club_combo.count() == 0:
            return None
        return self.club_combo.currentData()

    def select_target(
        self, target: int | str, prefer_favourites_tab: bool = False
    ) -> bool:
        if not self.catalog:
            return False
        if target == "FREE":
            if not self.include_free_agent:
                return False
            region, league = REGION_OTHER, LEAGUE_FREE_AGENT
        elif isinstance(target, int) and target in self.catalog.team_infos:
            info = self.catalog.team_infos[target]
            if not info.playable_club:
                return False
            if prefer_favourites_tab and target in self.favourites:
                region, league = REGION_FAVOURITES, "ALL_FAV"
            else:
                region, league = info.region, info.league
        else:
            return False

        self._busy = True
        r_idx = self.region_combo.findData(region)
        if r_idx >= 0:
            self.region_combo.setCurrentIndex(r_idx)
        self._populate_leagues(keep_league=league)
        self._populate_clubs(keep_target=target)
        self._busy = False
        self._update_fav_btn()
        self.selectionChanged.emit()
        return True

    def _valid_fav_infos(self):
        if not self.catalog:
            return []
        return sorted(
            (
                self.catalog.team_infos[tid]
                for tid in self.favourites
                if tid in self.catalog.team_infos and self.catalog.team_infos[tid].playable_club
            ),
            key=lambda info: info.name.casefold(),
        )

    def _rebuild_regions(self, keep_region: str | None) -> None:
        self.region_combo.clear()
        fav_count = len(self._valid_fav_infos())
        self.region_combo.addItem(f"{REGION_FAVOURITES} ({fav_count})", REGION_FAVOURITES)
        for reg in REGION_ORDER:
            self.region_combo.addItem(reg, reg)
        if keep_region is not None:
            idx = self.region_combo.findData(keep_region)
            if idx >= 0:
                self.region_combo.setCurrentIndex(idx)
                return
        if fav_count == 0 and self.region_combo.count() > 1:
            self.region_combo.setCurrentIndex(1)

    def _populate_leagues(self, keep_league: str | None = None) -> None:
        if not self.catalog:
            return
        region = self.region_combo.currentData()
        self.league_combo.clear()
        if region == REGION_FAVOURITES:
            self.league_combo.addItem("CLB yêu thích đã lưu", "ALL_FAV")
            self.league_combo.setEnabled(False)
            return

        self.league_combo.setEnabled(True)
        for lg in self.catalog.leagues_in_region(
            region, include_free_agent=self.include_free_agent
        ):
            self.league_combo.addItem(self.league_icons.get((region, lg), QIcon()), lg, lg)
        if keep_league is not None:
            idx = self.league_combo.findData(keep_league)
            if idx >= 0:
                self.league_combo.setCurrentIndex(idx)

    def _populate_clubs(self, keep_target: int | str | None = None) -> None:
        if not self.catalog:
            return
        region = self.region_combo.currentData()
        league = self.league_combo.currentData()
        self.club_combo.clear()

        if region == REGION_FAVOURITES:
            fav_infos = self._valid_fav_infos()
            if not fav_infos:
                self.club_combo.addItem("(Chưa có CLB yêu thích — bấm ☆ Favourite để lưu)", None)
            else:
                for info in fav_infos:
                    sq = len(self.catalog.club_squad(info.tid))
                    self.club_combo.addItem(
                        self.team_icons.get(info.tid, QIcon()), f"★ {info.name} [{info.league}] ({sq}/{MAX_SQUAD})", info.tid
                    )
        elif region == REGION_OTHER and league == LEAGUE_FREE_AGENT:
            self.club_combo.addItem("Cầu thủ tự do (Free Agent)", "FREE")
        elif region and league:
            for info in self.catalog.clubs_in_league(region, league):
                sq = len(self.catalog.club_squad(info.tid))
                star = "★ " if info.tid in self.favourites else ""
                self.club_combo.addItem(self.team_icons.get(info.tid, QIcon()), f"{star}{info.name} ({sq}/{MAX_SQUAD})", info.tid)

        if keep_target is not None:
            idx = self.club_combo.findData(keep_target)
            if idx >= 0:
                self.club_combo.setCurrentIndex(idx)

    def _on_region_changed(self) -> None:
        if self._busy or not self.catalog:
            return
        self._busy = True
        self._populate_leagues()
        self._populate_clubs()
        self._busy = False
        self._update_fav_btn()
        self.selectionChanged.emit()

    def _on_league_changed(self) -> None:
        if self._busy or not self.catalog:
            return
        self._busy = True
        self._populate_clubs()
        self._busy = False
        self._update_fav_btn()
        self.selectionChanged.emit()

    def _on_club_changed(self) -> None:
        if self._busy:
            return
        self._update_fav_btn()
        self.selectionChanged.emit()

    def _update_fav_btn(self) -> None:
        icon = self.club_combo.itemIcon(self.club_combo.currentIndex())
        self.crest.setPixmap(icon.pixmap(48, 48))
        self.crest.setVisible(not icon.isNull())
        target = self.selected_target()
        if isinstance(target, int):
            self.fav_btn.setEnabled(True)
            is_fav = target in self.favourites
            self.fav_btn.setText("★ Đã thích" if is_fav else "☆ Favourite")
        else:
            self.fav_btn.setEnabled(False)
            self.fav_btn.setText("☆ Favourite")

    def _on_fav_clicked(self) -> None:
        target = self.selected_target()
        if isinstance(target, int):
            self.favouriteToggled.emit(target)


class ScanFoldersDialog(QDialog):
    """Startup / on-demand dialog requesting Game folder and Save Game folder scan."""

    def __init__(self, parent: QWidget | None, initial_game: str, initial_save_dir: str):
        super().__init__(parent)
        self.setWindowTitle(f"Quét thư mục Game & Save Game — {APP_TITLE}")
        app_ico = load_app_icon()
        if not app_ico.isNull():
            self.setWindowIcon(app_ico)
        self.setMinimumWidth(660)
        self.game_path: Path | None = None
        self.save_file_path: Path | None = None

        layout = QVBoxLayout(self)
        brand_card = QFrame()
        brand_card.setObjectName("headerCard")
        brand_row = QHBoxLayout(brand_card)
        brand_row.setContentsMargins(14, 10, 14, 10)
        logo_lbl = QLabel()
        logo_pix = load_brand_pixmap(64)
        if not logo_pix.isNull():
            logo_lbl.setPixmap(logo_pix)
            brand_row.addWidget(logo_lbl)
        title_col = QVBoxLayout()
        title_col.setSpacing(2)
        dlg_title = QLabel(APP_TITLE)
        dlg_title.setObjectName("title")
        title_col.addWidget(dlg_title)
        dlg_sub = QLabel("SP Football Life 2027 · 273 Đấu Đá Management Suite")
        dlg_sub.setObjectName("subtitleBadge")
        title_col.addWidget(dlg_sub, 0, Qt.AlignLeft)
        brand_row.addLayout(title_col, 1)
        layout.addWidget(brand_card)

        intro = QLabel(
            "Chọn thư mục cài đặt SP Football Life 2027 và thư mục Save Game để công cụ quét dữ liệu cầu thủ, đội bóng và file EDIT."
        )
        intro.setWordWrap(True)
        layout.addWidget(intro)

        form = QFormLayout()
        game_row = QHBoxLayout()
        self.game_edit = QLineEdit(initial_game)
        self.game_edit.textChanged.connect(self._validate_preview)
        game_browse = QPushButton("Quét chọn…")
        game_browse.clicked.connect(self._browse_game)
        game_row.addWidget(self.game_edit, 1)
        game_row.addWidget(game_browse)
        form.addRow("Thư mục Game:", game_row)

        save_row = QHBoxLayout()
        self.save_edit = QLineEdit(initial_save_dir)
        self.save_edit.textChanged.connect(self._validate_preview)
        save_browse = QPushButton("Quét chọn…")
        save_browse.clicked.connect(self._browse_save_dir)
        save_row.addWidget(self.save_edit, 1)
        save_row.addWidget(save_browse)
        form.addRow("Thư mục Save Game:", save_row)
        layout.addLayout(form)

        self.preview_label = QLabel()
        self.preview_label.setWordWrap(True)
        self.preview_label.setObjectName("scanPreview")
        layout.addWidget(self.preview_label)

        buttons = QDialogButtonBox()
        self.scan_btn = buttons.addButton("Quét dữ liệu", QDialogButtonBox.AcceptRole)
        self.scan_btn.setObjectName("primary")
        buttons.addButton("Đóng", QDialogButtonBox.RejectRole)
        buttons.accepted.connect(self._confirm_scan)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self._validate_preview()

    def _browse_game(self) -> None:
        start = self.game_edit.text().strip() or "C:/Games"
        chosen = QFileDialog.getExistingDirectory(
            self, "Chọn thư mục cài đặt SP Football Life 2027", start
        )
        if chosen:
            self.game_edit.setText(chosen)

    def _browse_save_dir(self) -> None:
        start = self.save_edit.text().strip() or QStandardPaths.writableLocation(
            QStandardPaths.DocumentsLocation
        )
        chosen = QFileDialog.getExistingDirectory(self, "Chọn thư mục Save Game", start)
        if chosen:
            self.save_edit.setText(chosen)

    def _validate_preview(self) -> None:
        lines = []
        game_txt = self.game_edit.text().strip()
        save_txt = self.save_edit.text().strip()

        try:
            g = validate_game_dir(game_txt) if game_txt else None
            if g:
                lines.append(f"✔ Thư mục game hợp lệ: {g}")
            else:
                lines.append("• Chưa chọn thư mục cài đặt game.")
        except ValueError as exc:
            lines.append(f"✖ Game: {exc}")

        try:
            s = resolve_save_file(save_txt) if save_txt else None
            if s:
                baks = list_edit_backups(s.parent, s.name)
                lines.append(
                    f"✔ Đã nhận diện file save: {s} (hiện có {len(baks)} file backup .bak)"
                )
            else:
                lines.append("• Chưa chọn thư mục save game.")
        except ValueError as exc:
            lines.append(f"✖ Save: {exc}")

        self.preview_label.setText("\n".join(lines))

    def _confirm_scan(self) -> None:
        try:
            self.game_path = validate_game_dir(self.game_edit.text().strip())
            self.save_file_path = resolve_save_file(self.save_edit.text().strip())
        except ValueError as exc:
            QMessageBox.warning(self, "Chưa thể quét dữ liệu", str(exc))
            return
        self.accept()


class ExportSaveDialog(QDialog):
    """Confirmation and save-folder picker before writing EDIT + rotating max 3 BAK files."""

    def __init__(
        self,
        parent: QWidget | None,
        catalog: Catalog,
        api_configured: bool = False,
        active_web_batch: WebBatchSession | None = None,
    ):
        super().__init__(parent)
        self.setWindowTitle(f"Xuất dữ liệu file save — {APP_TITLE}")
        app_ico = load_app_icon()
        if not app_ico.isNull():
            self.setWindowIcon(app_ico)
        self.setMinimumSize(680, 490)
        self.catalog = catalog
        self.selected_save_dir: Path = catalog.save_dir

        layout = QVBoxLayout(self)
        summary_title = QLabel(
            f"Tổng hợp thay đổi trong phiên này: {len(catalog.drafts)} cầu thủ chỉnh chỉ số · "
            f"{len(catalog.transfer_records)} thao tác Transfer"
        )
        summary_title.setStyleSheet("font-weight: 600;")
        layout.addWidget(summary_title)

        summary_box = QTextBrowser()
        summary_lines = []
        if catalog.drafts:
            summary_lines.append("=== CẦU THỦ CẬP NHẬT CHỈ SỐ ===")
            for pid, vals in sorted(
                catalog.drafts.items(), key=lambda kv: fold(catalog.players[kv[0]].name)
            ):
                p = catalog.players[pid]
                after_ovr = rerate(p.rating, vals).overall
                summary_lines.append(
                    f"• {p.name} (ID {pid}): OVR {p.rating.overall} → {after_ovr}"
                )
            summary_lines.append("")

        if catalog.transfer_records:
            summary_lines.append("=== CHUYỂN NHƯỢNG / TRAO ĐỔI (TRANSFER) ===")
            for rec in catalog.transfer_records:
                p = catalog.players[rec.pid]
                if rec.is_swap and rec.swap_pid is not None:
                    p2 = catalog.players[rec.swap_pid]
                    c1 = catalog.team_infos[rec.from_tid].name
                    c2 = catalog.team_infos[rec.to_tid].name
                    summary_lines.append(
                        f"• [Trao đổi] {p.name} ({c1} #{rec.from_shirt} → {c2} #{rec.shirt})  ⇄  "
                        f"{p2.name} ({c2} #{rec.swap_from_shirt} → {c1} #{rec.swap_to_shirt})"
                    )
                else:
                    from_label = (
                        f"{catalog.team_infos[rec.from_tid].name} (#{rec.from_shirt})"
                        if rec.from_tid is not None
                        else "Free Agent"
                    )
                    to_label = (
                        f"{catalog.team_infos[rec.to_tid].name} (#{rec.shirt})"
                        if rec.to_tid is not None
                        else "Free Agent"
                    )
                    summary_lines.append(f"• {p.name} (ID {p.pid}): {from_label}  →  {to_label}")
        summary_box.setPlainText("\n".join(summary_lines))
        layout.addWidget(summary_box, 1)

        dir_form = QFormLayout()
        dir_row = QHBoxLayout()
        self.dir_edit = QLineEdit(str(catalog.save_dir))
        browse_btn = QPushButton("Chọn thư mục save…")
        browse_btn.clicked.connect(self._choose_dir)
        dir_row.addWidget(self.dir_edit, 1)
        dir_row.addWidget(browse_btn)
        dir_form.addRow("Thư mục Save Game đích:", dir_row)
        layout.addLayout(dir_form)

        self.desktop_dir = resolve_desktop_dir()
        self.export_json_checkbox = QCheckBox(
            f"Xuất kèm file JSON tổng hợp toàn bộ giao dịch ra Desktop ({self.desktop_dir})"
        )
        self.export_json_checkbox.setChecked(True)
        self.export_json_checkbox.setObjectName("accentCheck")
        layout.addWidget(self.export_json_checkbox)

        batch_note = (
            f" (Đợt lệnh Web: {active_web_batch.batch_id})" if active_web_batch is not None else ""
        )
        self.post_web_checkbox = QCheckBox(
            f"Gửi POST API cập nhật trạng thái hoàn thành cuối & chỉ số thực tế lên Website{batch_note}"
        )
        self.post_web_checkbox.setEnabled(api_configured)
        self.post_web_checkbox.setChecked(
            api_configured and (active_web_batch is not None or True)
        )
        if not api_configured:
            self.post_web_checkbox.setText(
                "Gửi POST API lên Website (chưa cấu hình Link API & Token ở tab Đồng bộ Website)"
            )
        layout.addWidget(self.post_web_checkbox)

        rules_note = QLabel(
            "• File EDIT hiện có trong thư mục save sẽ được đổi thêm hậu tố .bak làm bản sao lưu.\n"
            "• Công cụ tự động giữ lại tối đa 3 phiên .bak gần nhất và ghi file EDIT00000000 mới vào thư mục save.\n"
            f"• {RELOAD_GAME_NOTICE}"
        )
        rules_note.setWordWrap(True)
        rules_note.setObjectName("noticeBanner")
        layout.addWidget(rules_note)

        buttons = QDialogButtonBox()
        export_btn = buttons.addButton("Xuất dữ liệu file save", QDialogButtonBox.AcceptRole)
        export_btn.setObjectName("primary")
        buttons.addButton("Hủy", QDialogButtonBox.RejectRole)
        buttons.accepted.connect(self._confirm)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

    def _choose_dir(self) -> None:
        chosen = QFileDialog.getExistingDirectory(
            self, "Chọn thư mục Save Game để xuất EDIT", self.dir_edit.text().strip()
        )
        if chosen:
            self.dir_edit.setText(chosen)

    def _confirm(self) -> None:
        raw = self.dir_edit.text().strip()
        if not raw:
            QMessageBox.warning(self, "Thiếu thư mục save", "Hãy chọn thư mục save game đích.")
            return
        path = Path(raw).resolve()
        if path.is_file():
            path = path.parent
        if path.is_relative_to(self.catalog.game):
            QMessageBox.warning(
                self,
                "Thư mục không hợp lệ",
                "Không được ghi file save trực tiếp vào thư mục cài đặt game.",
            )
            return
        self.selected_save_dir = path
        self.accept()


class Window(QMainWindow):
    def __init__(self, autoload=True):
        super().__init__()
        self.setWindowTitle(APP_TITLE)
        app_ico = load_app_icon()
        if not app_ico.isNull():
            self.setWindowIcon(app_ico)
        self.resize(1400, 880)
        self.settings = QSettings("Football Life Tools", SETTINGS_APP_KEY)
        self.legacy_settings = QSettings("Football Life Tools", "FL27 Mod Studio")
        self.theme_mode: str = str(self.settings.value("ui_theme_mode", "dark"))
        if self.theme_mode not in ("dark", "light"):
            self.theme_mode = "dark"
        apply_modern_theme(QApplication.instance(), self.theme_mode)
        self.catalog: Catalog | None = None
        self.model: RosterModel | None = None
        self.left_squad_model: SquadTableModel | None = None
        self.op2_scout_model: ScoutTableModel | None = None
        self.swap_model_1: SquadTableModel | None = None
        self.swap_model_2: SquadTableModel | None = None
        self.player = None
        self.busy = False
        self.favourite_clubs: set[int] = self._load_favourites()
        self.league_mappings: list[LeagueTeamMapping] = self._load_league_mappings()
        self.api_config: ApiConfig = self._load_api_config()
        self.active_web_batch: WebBatchSession | None = None
        self.pending_post_payload: dict | None = self._load_pending_post_payload()

        root = QWidget()
        self.setCentralWidget(root)
        layout = QVBoxLayout(root)

        self.header_card = QFrame()
        self.header_card.setObjectName("headerCard")
        top = QHBoxLayout(self.header_card)
        top.setContentsMargins(14, 9, 14, 9)
        top.setSpacing(10)

        self.logo_label = QLabel()
        logo_pix = load_brand_pixmap(60)
        if not logo_pix.isNull():
            self.logo_label.setPixmap(logo_pix)
            top.addWidget(self.logo_label)

        brand_stack = QVBoxLayout()
        brand_stack.setSpacing(2)
        title = QLabel(APP_TITLE)
        title.setObjectName("title")
        brand_stack.addWidget(title)
        subtitle = QLabel("SP Football Life 2027 · 273 Đấu Đá Edition")
        subtitle.setObjectName("subtitleBadge")
        brand_stack.addWidget(subtitle, 0, Qt.AlignLeft)
        top.addLayout(brand_stack)

        top.addStretch()
        self.theme_btn = QPushButton()
        self.theme_btn.setToolTip("Chuyển đổi giao diện Tối (Dark Esports) / Sáng (Light)")
        self.theme_btn.clicked.connect(self.toggle_theme_mode)
        top.addWidget(self.theme_btn)

        self.open_btn = QPushButton("Quét thư mục Game & Save…")
        self.open_btn.clicked.connect(lambda: self.request_scan(initial=False))
        
        self.fetch_web_btn = QPushButton("Lấy thông tin từ Web (GET)")
        self.fetch_web_btn.setToolTip("Gọi GET API từ Website để nạp các lệnh nâng chỉ số & Transfer chờ xử lý")
        self.fetch_web_btn.clicked.connect(self.fetch_updates_from_web)
        self.fetch_web_btn.setEnabled(False)
        
        self.json_btn = QPushButton("Xuất JSON ra Desktop")
        self.json_btn.setToolTip("Lưu file JSON tổng hợp toàn bộ giao dịch ra màn hình Desktop")
        self.json_btn.clicked.connect(self.export_json_to_desktop)
        self.json_btn.setEnabled(False)
        top.addWidget(self.json_btn)
        self.export_btn = QPushButton("Xuất dữ liệu file save")
        self.export_btn.setObjectName("primary")
        self.export_btn.clicked.connect(self.export)
        top.addWidget(self.export_btn)
        layout.addWidget(self.header_card)

        self.notice_frame = QFrame()
        self.notice_frame.setObjectName("noticeFrame")
        notice_layout = QHBoxLayout(self.notice_frame)
        notice_layout.setContentsMargins(12, 8, 12, 8)
        self.notice_label = QLabel(RELOAD_GAME_NOTICE)
        self.notice_label.setWordWrap(True)
        self.notice_label.setObjectName("noticeText")
        notice_layout.addWidget(self.notice_label, 1)
        layout.addWidget(self.notice_frame)
        self.notice_frame.hide()

        self.main_tabs = QTabWidget()
        layout.addWidget(self.main_tabs, 1)

        player_page = QWidget()
        self.main_tabs.addTab(player_page, "Chỉnh sửa cầu thủ")
        player_page_layout = QVBoxLayout(player_page)
        split = QSplitter()
        player_page_layout.addWidget(split, 1)
        left, right = QGroupBox("Danh sách cầu thủ"), QGroupBox("Hồ sơ cầu thủ")
        split.addWidget(left)
        split.addWidget(right)
        split.setSizes([590, 750])
        a, b = QVBoxLayout(left), QVBoxLayout(right)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Tìm tên, ID hoặc đội bóng…")
        self.search.textChanged.connect(self.filter)
        a.addWidget(self.search)
        self.table = QTableView()
        self.table.setSelectionBehavior(QTableView.SelectRows)
        self.table.setSelectionMode(QTableView.SingleSelection)
        self.table.verticalHeader().hide()
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        a.addWidget(self.table)

        self.heading = QLabel("Chọn cầu thủ")
        self.heading.setObjectName("sectionTitle")
        b.addWidget(self.heading)
        self.sub = QLabel("")
        self.sub.setWordWrap(True)
        b.addWidget(self.sub)
        self.tabs = QTabWidget()
        b.addWidget(self.tabs)

        edit_tab = QWidget()
        self.tabs.addTab(edit_tab, "Chỉnh chỉ số")
        panel = QVBoxLayout(edit_tab)
        target_row = QHBoxLayout()
        self.score = QLabel()
        self.score.setObjectName("scoreBadge")
        target_row.addWidget(self.score)
        self.role_style_badge = QLabel()
        self.role_style_badge.setObjectName("previous")
        target_row.addWidget(self.role_style_badge)
        target_row.addStretch()
        target_row.addWidget(QLabel("OVR mục tiêu"))
        self.target = QSpinBox()
        self.target.setRange(40, 120)
        target_row.addWidget(self.target)
        self.update_btn = QPushButton("Update")
        self.update_btn.setObjectName("primary")
        self.update_btn.clicked.connect(self.propose)
        target_row.addWidget(self.update_btn)
        panel.addLayout(target_row)

        self.diff_legend_label = QLabel()
        self.diff_legend_label.setTextFormat(Qt.RichText)
        panel.addWidget(self.diff_legend_label)

        grid = QGridLayout()
        panel.addLayout(grid)
        self.attr_labels = []
        self.spins = []
        self.before = []
        for i, label in enumerate(LABELS):
            at, col = i % 13, (i // 13) * 3
            name_lbl = QLabel(label)
            grid.addWidget(name_lbl, at, col)
            self.attr_labels.append(name_lbl)
            previous = QLabel()
            previous.setObjectName("previous")
            previous.setMinimumWidth(58)
            grid.addWidget(previous, at, col + 1)
            self.before.append(previous)
            box = QSpinBox()
            box.setRange(40, 99)
            box.setKeyboardTracking(False)
            box.valueChanged.connect(self.changed)
            grid.addWidget(box, at, col + 2)
            self.spins.append(box)

        action_row = QHBoxLayout()
        self.undo_player_btn = QPushButton("Hoàn tác cầu thủ này")
        self.undo_player_btn.clicked.connect(self.revert)
        action_row.addWidget(self.undo_player_btn)
        action_row.addStretch()
        workflow_hint = QLabel(
            "Cập nhật từng cầu thủ vào danh sách chờ, sau đó bấm 'Xuất dữ liệu file save'."
        )
        workflow_hint.setObjectName("previous")
        action_row.addWidget(workflow_hint)
        panel.addLayout(action_row)
        panel.addStretch()

        self.detail = QTextBrowser()
        self.tabs.addTab(self.detail, "Hồ sơ và kỹ năng")
        self.ratings = QTextBrowser()
        self.tabs.addTab(self.ratings, "OVR theo vị trí")

        team_page = QWidget()
        self.main_tabs.addTab(team_page, "Chỉnh sửa đội bóng")
        team_outer = QVBoxLayout(team_page)
        self.team_tabs = QTabWidget()
        team_outer.addWidget(self.team_tabs, 1)

        transfer_tab = QWidget()
        self.team_tabs.addTab(transfer_tab, "Transfer")
        self._build_transfer_tab(transfer_tab)

        web_page = QWidget()
        self.main_tabs.addTab(web_page, "Config")
        self._build_web_sync_tab(web_page)

        self.tabs.setEnabled(False)
        self.team_tabs.setEnabled(False)
        self.web_sync_root.setEnabled(False)
        self.export_btn.setEnabled(False)
        self.footer_credit = QLabel(FOOTER_SIGNATURE)
        self.footer_credit.setObjectName("footerCredit")
        self.statusBar().addPermanentWidget(self.footer_credit)
        self.statusBar().showMessage("Vui lòng quét thư mục Game và thư mục Save Game…")
        self._refresh_theme_icons()
        if autoload:
            QTimer.singleShot(0, self.startup)

    def toggle_theme_mode(self) -> None:
        self.theme_mode = "light" if self.theme_mode == "dark" else "dark"
        self.settings.setValue("ui_theme_mode", self.theme_mode)
        apply_modern_theme(QApplication.instance(), self.theme_mode)
        self._refresh_theme_icons()
        if self.player and self.catalog:
            orig = self.player.rating.abilities + self.player.rating.goalkeeping
            self._refresh_attribute_comparison_styles(orig, self.values())

    def _refresh_theme_icons(self) -> None:
        is_dark = self.theme_mode != "light"
        ic_fg = "#e2e8f0" if is_dark else "#0f2742"
        ic_accent = "#fbbf24" if is_dark else "#0284c7"
        ic_cta = "#0b1120" if is_dark else "#fbbf24"

        if hasattr(self, "theme_btn"):
            if is_dark:
                self.theme_btn.setText("Giao diện: Tối")
                self.theme_btn.setIcon(qta_icon("fa6s.moon", "#fbbf24"))
            else:
                self.theme_btn.setText("Giao diện: Sáng")
                self.theme_btn.setIcon(qta_icon("fa6s.sun", "#d97706"))

        self.open_btn.setIcon(qta_icon("fa6s.folder-open", ic_fg))
        self.fetch_web_btn.setIcon(qta_icon("fa6s.cloud-arrow-down", ic_accent))
        self.json_btn.setIcon(qta_icon("fa6s.file-code", ic_fg))
        self.export_btn.setIcon(qta_icon("fa6s.floppy-disk", ic_cta))
        self.update_btn.setIcon(qta_icon("fa6s.bolt", ic_cta))
        if hasattr(self, "undo_player_btn"):
            self.undo_player_btn.setIcon(qta_icon("fa6s.rotate-left", ic_fg))

        self.main_tabs.setTabIcon(0, qta_icon("fa6s.user-pen", ic_accent))
        self.main_tabs.setTabIcon(1, qta_icon("fa6s.people-arrows", ic_accent))
        self.main_tabs.setTabIcon(2, qta_icon("fa6s.globe", ic_accent))

        self.tabs.setTabIcon(0, qta_icon("fa6s.sliders", ic_fg))
        self.tabs.setTabIcon(1, qta_icon("fa6s.id-card", ic_fg))
        self.tabs.setTabIcon(2, qta_icon("fa6s.chart-simple", ic_fg))

        self.team_tabs.setTabIcon(0, qta_icon("fa6s.right-left", ic_accent))
        self.op_tabs.setTabIcon(0, qta_icon("fa6s.arrow-right-from-bracket", ic_fg))
        self.op_tabs.setTabIcon(1, qta_icon("fa6s.user-plus", ic_fg))
        self.op_tabs.setTabIcon(2, qta_icon("fa6s.arrows-rotate", ic_fg))

        self.op1_apply_btn.setIcon(qta_icon("fa6s.paper-plane", ic_cta))
        self.op2_apply_btn.setIcon(qta_icon("fa6s.user-check", ic_cta))
        self.op3_apply_btn.setIcon(qta_icon("fa6s.arrows-rotate", ic_cta))
        self.undo_transfer_btn.setIcon(qta_icon("fa6s.rotate-left", ic_fg))
        self.clear_transfers_btn.setIcon(qta_icon("fa6s.trash-can", ic_fg))

        if hasattr(self, "export_master_btn"):
            self.export_master_btn.setIcon(qta_icon("fa6s.database", ic_cta))
        if hasattr(self, "p3_ping_btn"):
            self.p3_ping_btn.setIcon(qta_icon("fa6s.plug-circle-check", ic_cta))
        if hasattr(self, "p4_get_btn"):
            self.p4_get_btn.setIcon(qta_icon("fa6s.cloud-arrow-down", ic_cta))
        if hasattr(self, "retry_post_btn"):
            self.retry_post_btn.setIcon(qta_icon("fa6s.paper-plane", ic_fg))

    def _build_transfer_tab(self, transfer_tab: QWidget) -> None:
        transfer_layout = QVBoxLayout(transfer_tab)
        transfer_split = QSplitter()
        transfer_layout.addWidget(transfer_split, 1)

        t_left = DropTargetGroupBox(
            "1. Chọn đội bóng (Nation → League → CLB)", accept_sources={"op2"}
        )
        t_left.playerDropped.connect(self._on_drop_recruit_to_left)
        tl = QVBoxLayout(t_left)
        self.left_club_picker = ClubPickerWidget(include_free_agent=True)
        self.left_club_picker.selectionChanged.connect(self._on_left_club_changed)
        self.left_club_picker.favouriteToggled.connect(self._toggle_favourite_club)
        tl.addWidget(self.left_club_picker)

        self.left_squad_info_label = QLabel("")
        self.left_squad_info_label.setObjectName("previous")
        tl.addWidget(self.left_squad_info_label)

        self.left_squad_search = QLineEdit()
        self.left_squad_search.setPlaceholderText("Tìm nhanh cầu thủ trong danh sách đội đang chọn…")
        self.left_squad_search.textChanged.connect(self._on_left_squad_search)
        tl.addWidget(self.left_squad_search)

        self.left_squad_table = TransferDragDropTable("left", accept_sources={"op2"})
        self.left_squad_table.playerDropped.connect(
            lambda pid, src, _target: self._on_drop_recruit_to_left(pid, src)
        )
        self.left_squad_table.setSelectionBehavior(QTableView.SelectRows)
        self.left_squad_table.setSelectionMode(QTableView.SingleSelection)
        self.left_squad_table.verticalHeader().hide()
        self.left_squad_table.setAlternatingRowColors(True)
        self.left_squad_table.setShowGrid(False)
        tl.addWidget(self.left_squad_table, 1)

        dnd_left_hint = QLabel(
            "💡 Mẹo kéo thả: Kéo cầu thủ từ bảng này thả sang khung 'Đội bóng đích' bên phải (Tab 1), "
            "hoặc kéo cầu thủ tìm được ở Tab 2 thả trực tiếp vào bảng này để chiêu mộ."
        )
        dnd_left_hint.setWordWrap(True)
        dnd_left_hint.setObjectName("previous")
        tl.addWidget(dnd_left_hint)
        transfer_split.addWidget(t_left)

        t_right = QWidget()
        tr = QVBoxLayout(t_right)
        tr.setContentsMargins(0, 0, 0, 0)

        ops_group = QGroupBox("2. Chọn thao tác Transfer")
        ops_layout = QVBoxLayout(ops_group)
        self.op_tabs = QTabWidget()
        ops_layout.addWidget(self.op_tabs, 1)

        op1_page = QWidget()
        self.op_tabs.addTab(op1_page, "1. Chuyển đến đội khác")
        op1_layout = QVBoxLayout(op1_page)
        self.op1_player_heading = QLabel("Chọn một cầu thủ ở bảng đội bóng bên trái")
        self.op1_player_heading.setObjectName("sectionTitle")
        op1_layout.addWidget(self.op1_player_heading)
        self.op1_player_sub = QLabel("")
        self.op1_player_sub.setWordWrap(True)
        op1_layout.addWidget(self.op1_player_sub)

        self.op1_dest_box = DropTargetGroupBox(
            "Đội bóng đích (có thể kéo cầu thủ từ bảng bên trái thả trực tiếp vào đây)",
            accept_sources={"left"},
        )
        self.op1_dest_box.playerDropped.connect(self._on_drop_transfer_out_op1)
        op1_dest_layout = QVBoxLayout(self.op1_dest_box)
        self.op1_dest_picker = ClubPickerWidget(include_free_agent=True)
        self.op1_dest_picker.selectionChanged.connect(self._update_op1_shirt_suggestion)
        self.op1_dest_picker.favouriteToggled.connect(self._toggle_favourite_club)
        op1_dest_layout.addWidget(self.op1_dest_picker)

        op1_shirt_form = QFormLayout()
        op1_shirt_row = QHBoxLayout()
        self.op1_shirt_spin = QSpinBox()
        self.op1_shirt_spin.setRange(1, 99)
        op1_shirt_row.addWidget(self.op1_shirt_spin)
        self.op1_shirt_hint = QLabel("")
        self.op1_shirt_hint.setObjectName("previous")
        op1_shirt_row.addWidget(self.op1_shirt_hint, 1)
        op1_shirt_form.addRow("Số áo tại đội đích:", op1_shirt_row)
        op1_dest_layout.addLayout(op1_shirt_form)
        op1_layout.addWidget(self.op1_dest_box)

        op1_btn_row = QHBoxLayout()
        self.op1_apply_btn = QPushButton("Update: Chuyển cầu thủ đến đội đích")
        self.op1_apply_btn.setObjectName("primary")
        self.op1_apply_btn.clicked.connect(self._apply_op1_transfer_out)
        op1_btn_row.addWidget(self.op1_apply_btn)
        op1_btn_row.addStretch()
        op1_layout.addLayout(op1_btn_row)
        op1_layout.addStretch()

        op2_page = QWidget()
        self.op_tabs.addTab(op2_page, "2. Chiêu mộ về đội mình")
        op2_layout = QVBoxLayout(op2_page)
        self.op2_target_banner = QLabel("Đội bóng nhận cầu thủ: —")
        self.op2_target_banner.setObjectName("accentBanner")
        op2_layout.addWidget(self.op2_target_banner)

        filter_grid = QGridLayout()
        self.op2_name_edit = QLineEdit()
        self.op2_name_edit.setPlaceholderText("Tìm theo tên cầu thủ, ID hoặc CLB hiện tại…")
        self.op2_name_edit.textChanged.connect(self._run_op2_search)
        filter_grid.addWidget(QLabel("Tên / CLB:"), 0, 0)
        filter_grid.addWidget(self.op2_name_edit, 0, 1, 1, 3)

        self.op2_pos_combo = QComboBox()
        self.op2_pos_combo.addItem("Tất cả vị trí", -1)
        for p_idx, pos_name in enumerate(POSITION_NAMES):
            self.op2_pos_combo.addItem(pos_name, p_idx)
        self.op2_pos_combo.currentIndexChanged.connect(self._run_op2_search)
        filter_grid.addWidget(QLabel("Vị trí:"), 0, 4)
        filter_grid.addWidget(self.op2_pos_combo, 0, 5)

        self.op2_stat_combo = QComboBox()
        self.op2_stat_combo.addItem("OVR (Tổng quát)", -1)
        for s_idx, s_label in enumerate(LABELS):
            self.op2_stat_combo.addItem(s_label, s_idx)
        self.op2_stat_combo.currentIndexChanged.connect(self._run_op2_search)
        filter_grid.addWidget(QLabel("Chỉ số lọc:"), 1, 0)
        filter_grid.addWidget(self.op2_stat_combo, 1, 1)

        self.op2_min_spin = QSpinBox()
        self.op2_min_spin.setRange(40, 120)
        self.op2_min_spin.setValue(40)
        self.op2_min_spin.valueChanged.connect(self._run_op2_search)
        filter_grid.addWidget(QLabel("Từ:"), 1, 2)
        filter_grid.addWidget(self.op2_min_spin, 1, 3)

        min_max_row = QHBoxLayout()
        self.op2_max_spin = QSpinBox()
        self.op2_max_spin.setRange(40, 120)
        self.op2_max_spin.setValue(120)
        self.op2_max_spin.valueChanged.connect(self._run_op2_search)
        min_max_row.addWidget(self.op2_max_spin)
        reset_filter_btn = QPushButton("Đặt lại")
        reset_filter_btn.clicked.connect(self._reset_op2_filters)
        min_max_row.addWidget(reset_filter_btn)
        filter_grid.addWidget(QLabel("Đến:"), 1, 4)
        filter_grid.addLayout(min_max_row, 1, 5)
        op2_layout.addLayout(filter_grid)

        self.op2_table = TransferDragDropTable("op2")
        self.op2_table.setSelectionBehavior(QTableView.SelectRows)
        self.op2_table.setSelectionMode(QTableView.SingleSelection)
        self.op2_table.verticalHeader().hide()
        self.op2_table.setAlternatingRowColors(True)
        self.op2_table.setShowGrid(False)
        op2_layout.addWidget(self.op2_table, 1)

        op2_bottom = QHBoxLayout()
        op2_bottom.addWidget(QLabel("Số áo tại đội mình:"))
        self.op2_shirt_spin = QSpinBox()
        self.op2_shirt_spin.setRange(1, 99)
        op2_bottom.addWidget(self.op2_shirt_spin)
        self.op2_shirt_hint = QLabel("")
        self.op2_shirt_hint.setObjectName("previous")
        op2_bottom.addWidget(self.op2_shirt_hint, 1)
        self.op2_apply_btn = QPushButton("Update: Chiêu mộ về đội mình")
        self.op2_apply_btn.setObjectName("primary")
        self.op2_apply_btn.clicked.connect(self._apply_op2_transfer_in)
        op2_bottom.addWidget(self.op2_apply_btn)
        op2_layout.addLayout(op2_bottom)

        op3_page = QWidget()
        self.op_tabs.addTab(op3_page, "3. Trao đổi giữa 2 CLB")
        op3_layout = QVBoxLayout(op3_page)

        clubs_split = QSplitter()
        op3_layout.addWidget(clubs_split, 1)

        c1_box = DropTargetGroupBox(
            "Câu lạc bộ 1 (kéo cầu thủ thả sang CLB 2 để đổi)", accept_sources={"swap2"}
        )
        c1_box.playerDropped.connect(
            lambda pid2, _src: self._on_drop_swap(pid_from_1=None, pid_from_2=pid2)
        )
        c1_layout = QVBoxLayout(c1_box)
        self.swap_picker_1 = ClubPickerWidget(include_free_agent=False, compact=True)
        self.swap_picker_1.selectionChanged.connect(self._on_swap_club_1_changed)
        self.swap_picker_1.favouriteToggled.connect(self._toggle_favourite_club)
        c1_layout.addWidget(self.swap_picker_1)
        self.swap_search_1 = QLineEdit()
        self.swap_search_1.setPlaceholderText("Lọc cầu thủ CLB 1…")
        self.swap_search_1.textChanged.connect(
            lambda txt: self.swap_model_1.set_query(txt) if self.swap_model_1 else None
        )
        c1_layout.addWidget(self.swap_search_1)
        self.swap_table_1 = TransferDragDropTable("swap1", accept_sources={"swap2"})
        self.swap_table_1.playerDropped.connect(
            lambda pid2, _src, target_pid1: self._on_drop_swap(
                pid_from_1=target_pid1, pid_from_2=pid2
            )
        )
        self.swap_table_1.setSelectionBehavior(QTableView.SelectRows)
        self.swap_table_1.setSelectionMode(QTableView.SingleSelection)
        self.swap_table_1.verticalHeader().hide()
        self.swap_table_1.setAlternatingRowColors(True)
        self.swap_table_1.setShowGrid(False)
        c1_layout.addWidget(self.swap_table_1, 1)
        s1_shirt_row = QHBoxLayout()
        s1_shirt_row.addWidget(QLabel("Số áo cấp cho người mới đến CLB 1:"))
        self.swap_shirt_at_1 = QSpinBox()
        self.swap_shirt_at_1.setRange(1, 99)
        s1_shirt_row.addWidget(self.swap_shirt_at_1)
        c1_layout.addLayout(s1_shirt_row)
        clubs_split.addWidget(c1_box)

        c2_box = DropTargetGroupBox(
            "Câu lạc bộ 2 (kéo cầu thủ thả sang CLB 1 để đổi)", accept_sources={"swap1"}
        )
        c2_box.playerDropped.connect(
            lambda pid1, _src: self._on_drop_swap(pid_from_1=pid1, pid_from_2=None)
        )
        c2_layout = QVBoxLayout(c2_box)
        self.swap_picker_2 = ClubPickerWidget(include_free_agent=False, compact=True)
        self.swap_picker_2.selectionChanged.connect(self._on_swap_club_2_changed)
        self.swap_picker_2.favouriteToggled.connect(self._toggle_favourite_club)
        c2_layout.addWidget(self.swap_picker_2)
        self.swap_search_2 = QLineEdit()
        self.swap_search_2.setPlaceholderText("Lọc cầu thủ CLB 2…")
        self.swap_search_2.textChanged.connect(
            lambda txt: self.swap_model_2.set_query(txt) if self.swap_model_2 else None
        )
        c2_layout.addWidget(self.swap_search_2)
        self.swap_table_2 = TransferDragDropTable("swap2", accept_sources={"swap1"})
        self.swap_table_2.playerDropped.connect(
            lambda pid1, _src, target_pid2: self._on_drop_swap(
                pid_from_1=pid1, pid_from_2=target_pid2
            )
        )
        self.swap_table_2.setSelectionBehavior(QTableView.SelectRows)
        self.swap_table_2.setSelectionMode(QTableView.SingleSelection)
        self.swap_table_2.verticalHeader().hide()
        self.swap_table_2.setAlternatingRowColors(True)
        self.swap_table_2.setShowGrid(False)
        c2_layout.addWidget(self.swap_table_2, 1)
        s2_shirt_row = QHBoxLayout()
        s2_shirt_row.addWidget(QLabel("Số áo cấp cho người mới đến CLB 2:"))
        self.swap_shirt_at_2 = QSpinBox()
        self.swap_shirt_at_2.setRange(1, 99)
        s2_shirt_row.addWidget(self.swap_shirt_at_2)
        c2_layout.addLayout(s2_shirt_row)
        clubs_split.addWidget(c2_box)

        op3_footer = QHBoxLayout()
        self.swap_summary_label = QLabel("Chọn 1 cầu thủ ở CLB 1 và 1 cầu thủ ở CLB 2 để trao đổi.")
        self.swap_summary_label.setWordWrap(True)
        op3_footer.addWidget(self.swap_summary_label, 1)
        self.op3_apply_btn = QPushButton("Update: Trao đổi 2 cầu thủ")
        self.op3_apply_btn.setObjectName("primary")
        self.op3_apply_btn.clicked.connect(self._apply_op3_swap)
        op3_footer.addWidget(self.op3_apply_btn)
        op3_layout.addLayout(op3_footer)

        tr.addWidget(ops_group, 3)

        queue_box = QGroupBox("Danh sách Transfer chờ xuất trong phiên này")
        q_layout = QVBoxLayout(queue_box)
        self.transfer_queue_table = QTableWidget(0, 4)
        self.transfer_queue_table.setHorizontalHeaderLabels(
            ["Cầu thủ / Giao dịch", "Từ đội", "Đến đội", "Số áo mới"]
        )
        self.transfer_queue_table.verticalHeader().hide()
        self.transfer_queue_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.transfer_queue_table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.transfer_queue_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.transfer_queue_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.transfer_queue_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.Stretch)
        self.transfer_queue_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        self.transfer_queue_table.setColumnWidth(3, 95)
        q_layout.addWidget(self.transfer_queue_table, 1)

        q_btns = QHBoxLayout()
        self.undo_transfer_btn = QPushButton("Hoàn tác Transfer đã chọn")
        self.undo_transfer_btn.clicked.connect(self._undo_selected_transfer)
        q_btns.addWidget(self.undo_transfer_btn)
        self.clear_transfers_btn = QPushButton("Hoàn tác toàn bộ Transfer")
        self.clear_transfers_btn.clicked.connect(self._clear_all_transfers)
        q_btns.addWidget(self.clear_transfers_btn)
        q_btns.addStretch()
        rules_hint = QLabel(f"Giới hạn an toàn: {MIN_CLUB_SQUAD}–{MAX_SQUAD} cầu thủ/CLB, ≥1 GK.")
        rules_hint.setObjectName("previous")
        q_btns.addWidget(rules_hint)
        q_layout.addLayout(q_btns)
        tr.addWidget(queue_box, 2)

        transfer_split.addWidget(t_right)
        transfer_split.setSizes([510, 830])

    def _load_favourites(self) -> set[int]:
        raw = self.settings.value("favourite_clubs", [])
        if isinstance(raw, (str, int)):
            raw = [s for s in str(raw).split(",") if s.strip().isdigit()]
        result = set()
        if isinstance(raw, (list, tuple, set)):
            for item in raw:
                try:
                    result.add(int(item))
                except (TypeError, ValueError):
                    pass
        return result

    def _save_favourites(self) -> None:
        self.settings.setValue(
            "favourite_clubs", ",".join(str(t) for t in sorted(self.favourite_clubs))
        )

    def _all_club_pickers(self) -> tuple[ClubPickerWidget, ...]:
        return (
            self.left_club_picker,
            self.op1_dest_picker,
            self.swap_picker_1,
            self.swap_picker_2,
        )

    def _toggle_favourite_club(self, tid: int) -> None:
        if tid in self.favourite_clubs:
            self.favourite_clubs.remove(tid)
        else:
            self.favourite_clubs.add(tid)
        self._save_favourites()
        for picker in self._all_club_pickers():
            picker.set_favourites(self.favourite_clubs)
        if self.catalog and tid in self.catalog.team_infos:
            cname = self.catalog.team_infos[tid].name
            state = "Đã lưu vào" if tid in self.favourite_clubs else "Đã bỏ khỏi"
            self.statusBar().showMessage(f"{state} danh sách CLB Yêu thích: {cname}")

    def _default_paths(self) -> tuple[str, str]:
        documents = QStandardPaths.writableLocation(QStandardPaths.DocumentsLocation)
        default_game = r"C:\Games\SP Football Life 2027"
        default_save_dir = str(Path(documents) / "SPGAME/Football Life/2027/save")

        saved_game = self.settings.value(
            "game", self.legacy_settings.value("game", default_game)
        )
        saved_save_dir = self.settings.value("save_dir", "")
        if not saved_save_dir:
            legacy_save = self.legacy_settings.value("save", "")
            if legacy_save:
                lp = Path(str(legacy_save))
                saved_save_dir = str(lp.parent if lp.suffix or lp.name.startswith("EDIT") else lp)
            else:
                saved_save_dir = default_save_dir
        return str(saved_game), str(saved_save_dir)

    def startup(self) -> None:
        game = self.settings.value("game", "")
        save = self.settings.value("save", "")
        if game and save and Path(game).is_dir() and Path(save).is_file():
            if self.load(Path(game), Path(save)):
                return
        self.request_scan(initial=True)

    def request_scan(self, initial: bool = False) -> None:
        if not initial and not self.allow_discard():
            return
        init_game, init_save_dir = self._default_paths()
        dialog = ScanFoldersDialog(self, init_game, init_save_dir)
        if dialog.exec() == QDialog.Accepted and dialog.game_path and dialog.save_file_path:
            self.notice_frame.hide()
            self.load(dialog.game_path, dialog.save_file_path)

    @staticmethod
    def _configure_squad_view(view: QTableView, model: SquadTableModel) -> None:
        view.setModel(model)
        view.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        view.setColumnWidth(1, 56)
        view.setColumnWidth(2, 50)
        view.setColumnWidth(3, 56)

    def load(self, game: Path, save: Path, diagnostic: bool = False) -> bool:
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            catalog = Catalog(game, save)
            model = RosterModel(catalog)
            left_squad_model = SquadTableModel(catalog)
            op2_scout_model = ScoutTableModel(catalog)
            swap_model_1 = SquadTableModel(catalog)
            swap_model_2 = SquadTableModel(catalog)
        except Exception as exc:
            if diagnostic:
                raise
            QMessageBox.warning(self, "Không mở được dữ liệu", str(exc))
            return False
        finally:
            QApplication.restoreOverrideCursor()

        if not diagnostic:
            self.settings.setValue("game", str(catalog.game))
            self.settings.setValue("save_dir", str(catalog.save_dir))
            self.settings.setValue("save", str(catalog.save))

        self.game_location.setText(str(catalog.game))
        self.save_location.setText(str(catalog.save))
        self.catalog = catalog
        self.model = model
        self.left_squad_model = left_squad_model
        self.op2_scout_model = op2_scout_model
        self.swap_model_1 = swap_model_1
        self.swap_model_2 = swap_model_2

        self.table.setModel(model)
        self.table.horizontalHeader().setSectionResizeMode(3, QHeaderView.Stretch)
        self.table.setColumnWidth(0, 195)
        self.table.setColumnWidth(1, 55)
        self.table.setColumnWidth(2, 48)
        self.table.selectionModel().currentRowChanged.connect(self.select)

        self._configure_squad_view(self.left_squad_table, left_squad_model)
        self.left_squad_table.selectionModel().currentRowChanged.connect(
            self._on_left_player_selected
        )

        self.op2_table.setModel(op2_scout_model)
        self.op2_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.op2_table.horizontalHeader().setSectionResizeMode(4, QHeaderView.Stretch)
        self.op2_table.setColumnWidth(1, 52)
        self.op2_table.setColumnWidth(2, 48)
        self.op2_table.setColumnWidth(3, 92)
        self.op2_table.selectionModel().currentRowChanged.connect(self._on_op2_player_selected)

        self._configure_squad_view(self.swap_table_1, swap_model_1)
        self.swap_table_1.selectionModel().currentRowChanged.connect(self._update_swap_preview)
        self._configure_squad_view(self.swap_table_2, swap_model_2)
        self.swap_table_2.selectionModel().currentRowChanged.connect(self._update_swap_preview)

        clubs = catalog.playable_clubs()
        default_c1 = 102 if 102 in catalog.team_infos else (clubs[0].tid if clubs else None)
        default_c2 = (
            109
            if 109 in catalog.team_infos
            else (clubs[1].tid if len(clubs) > 1 else default_c1)
        )

        self.left_club_picker.bind(catalog, self.favourite_clubs, default_target=default_c1)
        self.op1_dest_picker.bind(catalog, self.favourite_clubs, default_target="FREE")
        self.swap_picker_1.bind(catalog, self.favourite_clubs, default_target=default_c1)
        self.swap_picker_2.bind(catalog, self.favourite_clubs, default_target=default_c2)

        self.team_tabs.setEnabled(True)
        self.web_sync_root.setEnabled(True)
        self.fetch_web_btn.setEnabled(True)
        self._refresh_league_teams_table()
        self._update_retry_post_btn()
        self._on_left_club_changed()
        self._on_swap_club_1_changed()
        self._on_swap_club_2_changed()
        self._refresh_transfer_queue_table()
        self.filter(self.search.text())

        if catalog.unsupported and not diagnostic:
            QMessageBox.warning(
                self,
                "Bản ghi chưa hỗ trợ",
                "\n".join(f"{k}: {v}" for k, v in catalog.unsupported.items()),
            )
        return True

    def filter(self, query: str) -> None:
        if not self.catalog or not self.model:
            return
        self.model.filter(query)
        if self.model.ids:
            self.table.selectRow(0)
        else:
            self.player = None
            self.heading.setText("Không có kết quả")
            self.sub.clear()
            self.tabs.setEnabled(False)
        self.status()

    def select(self, index: QModelIndex, previous=None) -> None:
        if not index.isValid() or not self.catalog or not self.model:
            return
        p = self.catalog.players[self.model.ids[index.row()]]
        self.player = p
        self.tabs.setEnabled(True)
        style_code = bits(p.record, 274, 5)
        style_name = STYLES[style_code] if style_code < len(STYLES) else str(style_code)
        pos_name = POSITION_NAMES[p.rating.registered_position]
        self.heading.setText(p.name)
        self.sub.setText(
            f"ID {p.pid}  ·  {pos_name}  ·  Phong cách: {style_name}  ·  "
            + (" / ".join(p.teams) or "Free Agent")
        )
        self.role_style_badge.setText(f"   ({pos_name} · {style_name})")
        original = p.rating.abilities + p.rating.goalkeeping
        self.fill(self.catalog.drafts.get(p.pid, original))
        self._render_player_details(p)

    def _render_player_details(self, p) -> None:
        if not self.catalog:
            return
        r = p.record
        country = bits(r, 64, 16)
        style = bits(r, 274, 5)
        flags = [n for i, n in enumerate(FLAG_NAMES[7:], 390) if bits(r, i, 1)]
        com = [n for i, n in enumerate(FLAG_NAMES[:7], 383) if bits(r, i, 1)]
        fields = [
            ("Quốc tịch", self.catalog.countries.get(country, country)),
            ("Tuổi", bits(r, 263, 6)),
            ("Chiều cao / cân nặng", f"{r[10]} cm / {r[11]} kg"),
            ("Chân thuận", "Trái" if bits(r, 381, 1) else "Phải"),
            ("Chân yếu · tần suất / độ chính xác", f"{bits(r, 126, 2)+1} / {bits(r, 318, 2)+1}"),
            ("Conditioning / Injury Resistance", f"{bits(r, 252, 3)+1} / {bits(r, 327, 2)+1}"),
            ("Phong cách", STYLES[style] if style < len(STYLES) else style),
            ("Kỹ năng", ", ".join(flags) or "—"),
            ("COM", ", ".join(com) or "—"),
            ("Tên áo", name_at(r, 115, 61)),
            ("Đội và số áo", " / ".join(p.teams) or "Free Agent"),
            ("Nguồn", p.source),
            ("Save", self.catalog.save),
        ]
        if p.raw_base:
            src = p.raw_base
            fields.extend(
                [
                    ("Quốc tịch thứ hai (CPK)", self.catalog.countries.get(bits(src, 224, 9), "—")),
                    ("Hợp đồng đến (CPK)", bits(src, 96, 27) or "—"),
                    ("Cho mượn đến (CPK)", bits(src, 128, 27) or "—"),
                    ("Tên thay thế (CPK)", name_at(src, 68, 61)),
                    ("Bản ghi CPK · hex", src.hex(" ")),
                ]
            )
        at = self.catalog.offsets.get(p.pid)
        if at is not None:
            fields.append(("Bản ghi EDIT · hex", self.catalog.edit.data[at : at + 312].hex(" ")))
        self.detail.setPlainText("\n\n".join(f"{key}    {value}" for key, value in fields))

    def values(self) -> tuple[int, ...]:
        return tuple(s.value() for s in self.spins)

    def fill(self, values) -> None:
        self.busy = True
        for box, value in zip(self.spins, values, strict=True):
            box.setValue(value)
        self.busy = False
        self.changed()

    def _refresh_attribute_comparison_styles(
        self, original: tuple[int, ...], current: tuple[int, ...]
    ) -> None:
        is_dark = getattr(self, "theme_mode", "dark") != "light"
        if is_dark:
            up_lbl, up_name, up_bg, up_fg, up_bd = "#4ade80", "#86efac", "#064e3b", "#bbf7d0", "#22c55e"
            dn_lbl, dn_name, dn_bg, dn_fg, dn_bd = "#f87171", "#fca5a5", "#7f1d1d", "#fecaca", "#ef4444"
            sm_lbl, sm_name, sm_bg, sm_fg, sm_bd = "#facc15", "#fde68a", "#3b2806", "#fef08a", "#eab308"
        else:
            up_lbl, up_name, up_bg, up_fg, up_bd = "#15803d", "#14532d", "#dcfce7", "#14532d", "#16a34a"
            dn_lbl, dn_name, dn_bg, dn_fg, dn_bd = "#dc2626", "#991b1b", "#fee2e2", "#7f1d1d", "#dc2626"
            sm_lbl, sm_name, sm_bg, sm_fg, sm_bd = "#a16207", "#854d0e", "#fef9c3", "#713f12", "#eab308"

        up_count = down_count = same_count = 0
        for name_lbl, prev_lbl, box, old_val, new_val in zip(
            self.attr_labels, self.before, self.spins, original, current, strict=True
        ):
            delta = new_val - old_val
            if delta > 0:
                up_count += 1
                prev_lbl.setText(f"{old_val} (+{delta})")
                prev_lbl.setStyleSheet(f"color: {up_lbl}; font-weight: 700;")
                name_lbl.setStyleSheet(f"color: {up_name}; font-weight: 700;")
                box.setStyleSheet(
                    f"QSpinBox {{ background: {up_bg}; color: {up_fg}; "
                    f"border: 1.5px solid {up_bd}; border-radius: 5px; font-weight: 700; }}"
                )
                box.setProperty("diffState", "up")
            elif delta < 0:
                down_count += 1
                prev_lbl.setText(f"{old_val} ({delta})")
                prev_lbl.setStyleSheet(f"color: {dn_lbl}; font-weight: 700;")
                name_lbl.setStyleSheet(f"color: {dn_name}; font-weight: 700;")
                box.setStyleSheet(
                    f"QSpinBox {{ background: {dn_bg}; color: {dn_fg}; "
                    f"border: 1.5px solid {dn_bd}; border-radius: 5px; font-weight: 700; }}"
                )
                box.setProperty("diffState", "down")
            else:
                same_count += 1
                prev_lbl.setText(f"{old_val}")
                prev_lbl.setStyleSheet(f"color: {sm_lbl}; font-weight: 600;")
                name_lbl.setStyleSheet(f"color: {sm_name}; font-weight: 600;")
                box.setStyleSheet(
                    f"QSpinBox {{ background: {sm_bg}; color: {sm_fg}; "
                    f"border: 1px solid {sm_bd}; border-radius: 5px; font-weight: 600; }}"
                )
                box.setProperty("diffState", "same")

        self.diff_legend_label.setText(
            f"<span style='color:{up_lbl};font-weight:700;'>■ Tăng (Xanh lá): {up_count}</span>"
            f"&nbsp;&nbsp;·&nbsp;&nbsp;"
            f"<span style='color:{dn_lbl};font-weight:700;'>■ Giảm (Đỏ): {down_count}</span>"
            f"&nbsp;&nbsp;·&nbsp;&nbsp;"
            f"<span style='color:{sm_lbl};font-weight:700;'>■ Giữ nguyên (Vàng): {same_count}</span>"
        )

    def changed(self) -> None:
        if self.busy or not self.player or not self.catalog:
            return
        p = self.player
        original = p.rating.abilities + p.rating.goalkeeping
        values = self.values()
        if values == original:
            self.catalog.drafts.pop(p.pid, None)
        else:
            self.catalog.drafts[p.pid] = values
        self._refresh_attribute_comparison_styles(original, values)
        rating = rerate(p.rating, values)
        self.target.blockSignals(True)
        self.target.setValue(rating.overall)
        self.target.blockSignals(False)
        self.score.setText(f"OVR   {p.rating.overall} → {rating.overall}")
        self.ratings.setPlainText(
            "\n".join(
                f"{pos:5}   {position_rating(p.rating, i):3} → {position_rating(rating, i):3}     "
                + f"Độ quen: {p.rating.position_grades[i]}"
                for i, pos in enumerate(POSITION_NAMES)
            )
        )
        idx = self.table.currentIndex()
        if idx.isValid() and self.model:
            self.model.dataChanged.emit(
                self.model.index(idx.row(), 0), self.model.index(idx.row(), 2)
            )
        for m in (self.left_squad_model, self.swap_model_1, self.swap_model_2):
            if m:
                m.layoutChanged.emit()
        if self.op2_scout_model:
            self._run_op2_search()
        self.status()

    def status(self) -> None:
        if not self.catalog or not self.model:
            return
        n_players = len(self.catalog.drafts)
        n_transfers = len(self.catalog.transfer_records)
        total = n_players + n_transfers
        self.export_btn.setEnabled(total > 0)
        self.json_btn.setEnabled(total > 0 or self.catalog.last_exported_payload is not None)
        if total > 0:
            self.export_btn.setText(f"Xuất dữ liệu file save ({total} thay đổi)…")
        else:
            self.export_btn.setText("Xuất dữ liệu file save")
        self.statusBar().showMessage(
            f"{len(self.model.ids):,} / {len(self.catalog.players):,} cầu thủ    ·    "
            f"{n_players} cầu thủ chờ xuất    ·    {n_transfers} Transfer chờ xuất    ·    "
            f"{self.catalog.save}"
        )

    def propose(self) -> None:
        if not self.player or not self.catalog:
            return
        target = self.target.value()
        original = self.player.rating.abilities + self.player.rating.goalkeeping
        origin_ovr = self.player.rating.overall
        current_vals = self.values()
        current_ovr = rerate(self.player.rating, current_vals).overall

        if target == origin_ovr:
            self.fill(original)
            self.statusBar().showMessage(
                f"Đã trả {self.player.name} về đúng bộ chỉ số ban đầu (OVR {origin_ovr})."
            )
            return

        if target == current_ovr:
            self.changed()
            self.statusBar().showMessage(
                f"Đã cập nhật chỉ số cho {self.player.name} (OVR {current_ovr}). "
                f"Có thể chỉnh tiếp cầu thủ khác rồi bấm 'Xuất dữ liệu file save'."
            )
            return

        values, score = interpolate(
            self.player, original, target, self.catalog.players.values()
        )
        if score != target:
            QMessageBox.information(
                self,
                "Update chỉ số",
                f"Chưa tìm được OVR {target} trong giới hạn 40–99 của các chỉ số thuộc vị trí này. Mức đạt được: {score}.",
            )
            return
        self.fill(values)
        changed_cnt = sum(1 for a, b in zip(original, values) if a != b)
        self.statusBar().showMessage(
            f"Đã Update {self.player.name}: OVR {origin_ovr} → {score} (chỉnh {changed_cnt} chỉ số đúng vị trí/phong cách)."
        )

    def revert(self) -> None:
        if self.player:
            self.fill(self.player.rating.abilities + self.player.rating.goalkeeping)

    def _selected_left_pid(self) -> int | None:
        if not self.left_squad_model:
            return None
        idx = self.left_squad_table.currentIndex()
        return self.left_squad_model.pid_at(idx.row()) if idx.isValid() else None

    def _on_left_club_changed(self) -> None:
        if not self.catalog or not self.left_squad_model:
            return
        target = self.left_club_picker.selected_target()
        self.left_squad_model.set_target(target, self.left_squad_search.text())
        if self.left_squad_model.rowCount() > 0:
            self.left_squad_table.selectRow(0)
        else:
            self._on_left_player_selected(QModelIndex())

        if isinstance(target, int) and target in self.catalog.team_infos:
            info = self.catalog.team_infos[target]
            squad = self.catalog.club_squad(target)
            gks = sum(
                1
                for pid, _ in squad
                if pid in self.catalog.players
                and self.catalog.players[pid].rating.registered_position == 0
            )
            self.left_squad_info_label.setText(
                f"{info.region}  ›  {info.league}  ·  Quân số: {len(squad)}/{MAX_SQUAD}  ·  Thủ môn (GK): {gks}"
            )
            self.op2_target_banner.setText(
                f"Đội bóng của mình (nhận cầu thủ): {info.name} ({len(squad)}/{MAX_SQUAD})"
            )
            self.op2_apply_btn.setEnabled(True)
            self.op2_shirt_spin.setEnabled(True)
        elif target == "FREE":
            self.left_squad_info_label.setText(
                f"Other  ›  Free Agent  ·  Tổng cầu thủ tự do: {self.left_squad_model.rowCount():,}"
            )
            self.op2_target_banner.setText(
                "Đang chọn Free Agent ở khung trái — hãy chọn một CLB ở khung trái để chiêu mộ cầu thủ về đội."
            )
            self.op2_apply_btn.setEnabled(False)
            self.op2_shirt_spin.setEnabled(False)
        else:
            self.left_squad_info_label.setText("Hãy chọn hoặc lưu một CLB vào danh sách.")
            self.op2_target_banner.setText("Chưa chọn CLB ở khung bên trái.")
            self.op2_apply_btn.setEnabled(False)
            self.op2_shirt_spin.setEnabled(False)

        self._run_op2_search()
        self._update_op2_shirt_suggestion()

    def _on_left_squad_search(self, text: str) -> None:
        if not self.left_squad_model:
            return
        self.left_squad_model.set_query(text)
        if self.left_squad_model.rowCount() > 0:
            self.left_squad_table.selectRow(0)
        else:
            self._on_left_player_selected(QModelIndex())

    def _on_left_player_selected(self, index: QModelIndex, previous=None) -> None:
        if not self.catalog or not self.left_squad_model or not index.isValid():
            self.op1_player_heading.setText("Chọn một cầu thủ ở bảng đội bóng bên trái")
            self.op1_player_sub.clear()
            self.op1_apply_btn.setEnabled(False)
            return
        pid = self.left_squad_model.pid_at(index.row())
        if pid is None:
            return
        p = self.catalog.players[pid]
        _, rating = _effective_values_and_rating(self.catalog, pid)
        club_info, shirt = self.catalog.player_club(pid)
        nats = self.catalog.player_national_teams(pid)
        club_txt = f"{club_info.name} (#{shirt})" if club_info is not None else "Free Agent"
        nat_txt = (
            "  ·  ĐTQG (giữ nguyên): " + ", ".join(f"{ni.name} (#{ns})" for ni, ns in nats)
            if nats
            else ""
        )
        self.op1_player_heading.setText(p.name)
        self.op1_player_sub.setText(
            f"ID {pid}  ·  {POSITION_NAMES[rating.registered_position]}  ·  OVR {rating.overall}  ·  "
            f"Đội hiện tại: {club_txt}{nat_txt}"
        )
        self.op1_apply_btn.setEnabled(True)
        self._update_op1_shirt_suggestion()

    def _update_op1_shirt_suggestion(self) -> None:
        if not self.catalog:
            return
        dest = self.op1_dest_picker.selected_target()
        if dest == "FREE" or dest is None:
            self.op1_shirt_spin.setEnabled(False)
            self.op1_shirt_hint.setText(
                "Giải phóng thành Cầu thủ tự do (Free Agent)"
                if dest == "FREE"
                else "Chưa chọn CLB đích"
            )
            return
        self.op1_shirt_spin.setEnabled(True)
        used = {s for _, s in self.catalog.club_squad(dest)}
        preferred = None
        pid = self._selected_left_pid()
        if pid is not None:
            _, preferred = self.catalog.player_club(pid)
        suggested = suggest_shirt(used, preferred)
        self.op1_shirt_spin.setValue(suggested)
        self.op1_shirt_hint.setText(
            f"Số áo cũ #{preferred} đang trống" if preferred == suggested else f"Đề xuất số áo trống: #{suggested}"
        )

    def _apply_op1_transfer_out(self) -> None:
        if not self.catalog:
            return
        pid = self._selected_left_pid()
        if pid is None:
            QMessageBox.information(self, "Chọn cầu thủ", "Hãy chọn một cầu thủ ở bảng bên trái.")
            return
        dest = self.op1_dest_picker.selected_target()
        if dest is None:
            QMessageBox.warning(self, "Chọn CLB đích", "Hãy chọn một CLB đích hợp lệ.")
            return
        dest_tid = None if dest == "FREE" else int(dest)
        shirt = None if dest_tid is None else self.op1_shirt_spin.value()
        try:
            self.catalog.stage_transfer(pid, dest_tid, shirt)
        except ValueError as exc:
            QMessageBox.warning(self, "Không thể thực hiện Transfer", str(exc))
            return
        self._after_transfers_updated()
        dest_label = (
            f"{self.catalog.team_infos[dest_tid].name} (#{shirt})"
            if dest_tid is not None
            else "Free Agent"
        )
        self.statusBar().showMessage(
            f"Đã thêm Transfer: {self.catalog.players[pid].name} → {dest_label}"
        )

    def _reset_op2_filters(self) -> None:
        self.op2_name_edit.clear()
        self.op2_pos_combo.setCurrentIndex(0)
        self.op2_stat_combo.setCurrentIndex(0)
        self.op2_min_spin.setValue(40)
        self.op2_max_spin.setValue(120)

    def _run_op2_search(self) -> None:
        if not self.catalog or not self.op2_scout_model:
            return
        left_target = self.left_club_picker.selected_target()
        exclude_tid = left_target if isinstance(left_target, int) else None
        self.op2_scout_model.search(
            exclude_tid=exclude_tid,
            query=self.op2_name_edit.text(),
            pos_index=int(self.op2_pos_combo.currentData()),
            stat_index=int(self.op2_stat_combo.currentData()),
            min_val=self.op2_min_spin.value(),
            max_val=self.op2_max_spin.value(),
        )
        if self.op2_scout_model.rowCount() > 0:
            self.op2_table.selectRow(0)
        else:
            self._update_op2_shirt_suggestion()

    def _selected_op2_pid(self) -> int | None:
        if not self.op2_scout_model:
            return None
        idx = self.op2_table.currentIndex()
        return self.op2_scout_model.pid_at(idx.row()) if idx.isValid() else None

    def _on_op2_player_selected(self, index: QModelIndex, previous=None) -> None:
        self._update_op2_shirt_suggestion()

    def _update_op2_shirt_suggestion(self) -> None:
        if not self.catalog:
            return
        my_tid = self.left_club_picker.selected_target()
        if not isinstance(my_tid, int):
            self.op2_shirt_hint.setText("Hãy chọn CLB của mình ở khung bên trái")
            return
        used = {s for _, s in self.catalog.club_squad(my_tid)}
        pid = self._selected_op2_pid()
        preferred = None
        if pid is not None:
            _, preferred = self.catalog.player_club(pid)
        suggested = suggest_shirt(used, preferred)
        self.op2_shirt_spin.setValue(suggested)
        if pid is not None:
            pname = self.catalog.players[pid].name
            self.op2_shirt_hint.setText(f"{pname} · đề xuất áo #{suggested}")
        else:
            self.op2_shirt_hint.setText(f"Đề xuất áo #{suggested}")

    def _apply_op2_transfer_in(self) -> None:
        if not self.catalog:
            return
        my_tid = self.left_club_picker.selected_target()
        if not isinstance(my_tid, int):
            QMessageBox.warning(
                self,
                "Chưa chọn CLB của mình",
                "Hãy chọn một CLB ở khung bên trái trước khi chiêu mộ cầu thủ về đội.",
            )
            return
        pid = self._selected_op2_pid()
        if pid is None:
            QMessageBox.information(
                self, "Chọn cầu thủ cần chiêu mộ", "Hãy chọn một cầu thủ trong bảng kết quả tìm kiếm."
            )
            return
        shirt = self.op2_shirt_spin.value()
        try:
            self.catalog.stage_transfer(pid, my_tid, shirt)
        except ValueError as exc:
            QMessageBox.warning(self, "Không thể chiêu mộ cầu thủ", str(exc))
            return
        self._after_transfers_updated(focus_left_pid=pid)
        my_club_name = self.catalog.team_infos[my_tid].name
        self.statusBar().showMessage(
            f"Đã chiêu mộ {self.catalog.players[pid].name} về {my_club_name} (#{shirt})."
        )

    def _on_swap_club_1_changed(self) -> None:
        if not self.catalog or not self.swap_model_1:
            return
        t1 = self.swap_picker_1.selected_target()
        self.swap_model_1.set_target(t1, self.swap_search_1.text())
        if self.swap_model_1.rowCount() > 0:
            self.swap_table_1.selectRow(0)
        self._update_swap_preview()

    def _on_swap_club_2_changed(self) -> None:
        if not self.catalog or not self.swap_model_2:
            return
        t2 = self.swap_picker_2.selected_target()
        self.swap_model_2.set_target(t2, self.swap_search_2.text())
        if self.swap_model_2.rowCount() > 0:
            self.swap_table_2.selectRow(0)
        self._update_swap_preview()

    def _selected_swap_pids(self) -> tuple[int | None, int | None]:
        p1 = p2 = None
        if self.swap_model_1 and self.swap_table_1.currentIndex().isValid():
            p1 = self.swap_model_1.pid_at(self.swap_table_1.currentIndex().row())
        if self.swap_model_2 and self.swap_table_2.currentIndex().isValid():
            p2 = self.swap_model_2.pid_at(self.swap_table_2.currentIndex().row())
        return p1, p2

    def _update_swap_preview(self, *args) -> None:
        if not self.catalog:
            return
        t1 = self.swap_picker_1.selected_target()
        t2 = self.swap_picker_2.selected_target()
        p1, p2 = self._selected_swap_pids()
        if not isinstance(t1, int) or not isinstance(t2, int):
            self.swap_summary_label.setText("Hãy chọn đủ 2 câu lạc bộ hợp lệ.")
            self.op3_apply_btn.setEnabled(False)
            return
        if t1 == t2:
            self.swap_summary_label.setText("Hai bên đang cùng chọn một CLB — hãy chọn 2 CLB riêng biệt.")
            self.op3_apply_btn.setEnabled(False)
            return
        if p1 is None or p2 is None:
            self.swap_summary_label.setText("Hãy chọn 1 cầu thủ ở CLB 1 và 1 cầu thủ ở CLB 2.")
            self.op3_apply_btn.setEnabled(False)
            return

        _, sh1 = self.catalog.player_club(p1)
        _, sh2 = self.catalog.player_club(p2)
        used_1 = {s for pid, s in self.catalog.club_squad(t1) if pid != p1}
        used_2 = {s for pid, s in self.catalog.club_squad(t2) if pid != p2}
        sug_2_at_1 = suggest_shirt(used_1, sh2)
        sug_1_at_2 = suggest_shirt(used_2, sh1)
        self.swap_shirt_at_1.setValue(sug_2_at_1)
        self.swap_shirt_at_2.setValue(sug_1_at_2)

        c1_name = self.catalog.team_infos[t1].name
        c2_name = self.catalog.team_infos[t2].name
        n1 = self.catalog.players[p1].name
        n2 = self.catalog.players[p2].name
        self.swap_summary_label.setText(
            f"Trao đổi: {n1} ({c1_name} → {c2_name})  ⇄  {n2} ({c2_name} → {c1_name})"
        )
        self.op3_apply_btn.setEnabled(True)

    def _apply_op3_swap(self) -> None:
        if not self.catalog:
            return
        p1, p2 = self._selected_swap_pids()
        if p1 is None or p2 is None:
            QMessageBox.information(
                self, "Chọn cầu thủ", "Hãy chọn 1 cầu thủ ở CLB 1 và 1 cầu thủ ở CLB 2."
            )
            return
        try:
            rec = self.catalog.stage_swap(
                pid_a=p1,
                shirt_a_at_b=self.swap_shirt_at_2.value(),
                pid_b=p2,
                shirt_b_at_a=self.swap_shirt_at_1.value(),
            )
        except ValueError as exc:
            QMessageBox.warning(self, "Không thể trao đổi cầu thủ", str(exc))
            return

        self._after_transfers_updated()
        n1 = self.catalog.players[rec.pid].name
        n2 = self.catalog.players[rec.swap_pid].name if rec.swap_pid else ""
        self.statusBar().showMessage(f"Đã thêm trao đổi 2 chiều: {n1} ⇄ {n2}.")

    def _on_drop_transfer_out_op1(self, pid: int, _source: str) -> None:
        if not self.catalog:
            return
        dest = self.op1_dest_picker.selected_target()
        if dest is None:
            QMessageBox.warning(self, "Chọn CLB đích", "Hãy chọn một CLB đích hợp lệ trước khi thả cầu thủ.")
            return
        dest_tid = None if dest == "FREE" else int(dest)
        shirt = None
        if dest_tid is not None:
            used = {s for _, s in self.catalog.club_squad(dest_tid)}
            _, pref = self.catalog.player_club(pid)
            shirt = suggest_shirt(used, pref)
        try:
            self.catalog.stage_transfer(pid, dest_tid, shirt)
        except ValueError as exc:
            QMessageBox.warning(self, "Không thể kéo thả Transfer", str(exc))
            return
        self._after_transfers_updated()
        dest_label = (
            f"{self.catalog.team_infos[dest_tid].name} (#{shirt})"
            if dest_tid is not None
            else "Free Agent"
        )
        self.statusBar().showMessage(
            f"[Kéo thả] Đã chuyển {self.catalog.players[pid].name} → {dest_label}"
        )

    def _on_drop_recruit_to_left(self, pid: int, _source: str) -> None:
        if not self.catalog:
            return
        my_tid = self.left_club_picker.selected_target()
        if not isinstance(my_tid, int):
            QMessageBox.warning(
                self,
                "Chưa chọn CLB nhận cầu thủ",
                "Hãy chọn một CLB ở khung bên trái trước khi kéo thả cầu thủ về đội.",
            )
            return
        used = {s for _, s in self.catalog.club_squad(my_tid)}
        _, pref = self.catalog.player_club(pid)
        shirt = suggest_shirt(used, pref)
        try:
            self.catalog.stage_transfer(pid, my_tid, shirt)
        except ValueError as exc:
            QMessageBox.warning(self, "Không thể kéo thả chiêu mộ", str(exc))
            return
        self._after_transfers_updated(focus_left_pid=pid)
        self.statusBar().showMessage(
            f"[Kéo thả] Đã chiêu mộ {self.catalog.players[pid].name} về {self.catalog.team_infos[my_tid].name} (#{shirt})."
        )

    def _on_drop_swap(self, pid_from_1: int | None, pid_from_2: int | None) -> None:
        if not self.catalog:
            return
        cur_p1, cur_p2 = self._selected_swap_pids()
        p1 = pid_from_1 if pid_from_1 is not None else cur_p1
        p2 = pid_from_2 if pid_from_2 is not None else cur_p2
        if p1 is None or p2 is None:
            QMessageBox.information(
                self,
                "Kéo thả trao đổi",
                "Hãy thả cầu thủ trực tiếp lên dòng cầu thủ muốn đổi ở CLB đối diện.",
            )
            return
        t1 = self.swap_picker_1.selected_target()
        t2 = self.swap_picker_2.selected_target()
        if not isinstance(t1, int) or not isinstance(t2, int):
            return
        _, sh1 = self.catalog.player_club(p1)
        _, sh2 = self.catalog.player_club(p2)
        used_1 = {s for pid, s in self.catalog.club_squad(t1) if pid != p1}
        used_2 = {s for pid, s in self.catalog.club_squad(t2) if pid != p2}
        shirt_b_at_a = suggest_shirt(used_1, sh2)
        shirt_a_at_b = suggest_shirt(used_2, sh1)
        try:
            rec = self.catalog.stage_swap(
                pid_a=p1,
                shirt_a_at_b=shirt_a_at_b,
                pid_b=p2,
                shirt_b_at_a=shirt_b_at_a,
            )
        except ValueError as exc:
            QMessageBox.warning(self, "Không thể kéo thả trao đổi", str(exc))
            return
        self._after_transfers_updated()
        n1 = self.catalog.players[rec.pid].name
        n2 = self.catalog.players[rec.swap_pid].name if rec.swap_pid else ""
        self.statusBar().showMessage(f"[Kéo thả] Đã trao đổi 2 chiều: {n1} ⇄ {n2}.")

    def _undo_selected_transfer(self) -> None:
        if not self.catalog:
            return
        row = self.transfer_queue_table.currentRow()
        if row < 0:
            QMessageBox.information(
                self, "Chọn mục cần hoàn tác", "Hãy chọn một dòng trong danh sách Transfer chờ xuất."
            )
            return
        try:
            self.catalog.undo_transfer_at(row)
        except ValueError as exc:
            QMessageBox.warning(self, "Không thể hoàn tác Transfer này", str(exc))
            return
        self._after_transfers_updated()

    def _clear_all_transfers(self) -> None:
        if not self.catalog or not self.catalog.transfer_records:
            return
        self.catalog.clear_transfers()
        self._after_transfers_updated()

    def _after_transfers_updated(self, focus_left_pid: int | None = None) -> None:
        if not self.catalog:
            return
        prev_player_pid = self.player.pid if self.player else None
        for picker in self._all_club_pickers():
            picker.refresh_labels()

        if self.model:
            self.model.rebuild_index()
            if prev_player_pid in self.model.ids:
                self.table.selectRow(self.model.ids.index(prev_player_pid))
            elif self.model.ids:
                self.table.selectRow(0)

        self._on_left_club_changed()
        if focus_left_pid is not None and self.left_squad_model:
            for row_idx in range(self.left_squad_model.rowCount()):
                if self.left_squad_model.pid_at(row_idx) == focus_left_pid:
                    self.left_squad_table.selectRow(row_idx)
                    break

        self._on_swap_club_1_changed()
        self._on_swap_club_2_changed()
        self._refresh_transfer_queue_table()
        self.status()

    def _refresh_transfer_queue_table(self) -> None:
        if not self.catalog:
            return
        records = self.catalog.transfer_records
        self.transfer_queue_table.setRowCount(len(records))
        for row, rec in enumerate(records):
            p = self.catalog.players[rec.pid]
            if rec.is_swap and rec.swap_pid is not None:
                p2 = self.catalog.players[rec.swap_pid]
                c1 = self.catalog.team_infos[rec.from_tid].name
                c2 = self.catalog.team_infos[rec.to_tid].name
                col0 = f"[Trao đổi] {p.name} ⇄ {p2.name}"
                col1 = f"{c1} (#{rec.from_shirt}) / {c2} (#{rec.swap_from_shirt})"
                col2 = f"{c2} / {c1}"
                col3 = f"#{rec.shirt} ⇄ #{rec.swap_to_shirt}"
            else:
                col0 = p.name
                col1 = (
                    f"{self.catalog.team_infos[rec.from_tid].name} (#{rec.from_shirt})"
                    if rec.from_tid is not None
                    else "Free Agent"
                )
                col2 = (
                    self.catalog.team_infos[rec.to_tid].name
                    if rec.to_tid is not None
                    else "Free Agent"
                )
                col3 = f"#{rec.shirt}" if rec.shirt is not None else "—"
            for col, text in enumerate((col0, col1, col2, col3)):
                self.transfer_queue_table.setItem(row, col, QTableWidgetItem(text))
        has_any = len(records) > 0
        self.undo_transfer_btn.setEnabled(has_any)
        self.clear_transfers_btn.setEnabled(has_any)

    def _build_web_sync_tab(self, web_page: QWidget) -> None:
        outer = QVBoxLayout(web_page)
        folders = QGroupBox("Thư mục dữ liệu")
        grid = QGridLayout(folders)
        self.game_location = QLabel("Chưa chọn")
        self.save_location = QLabel("Chưa chọn")
        for row, (title, field) in enumerate((("Game", self.game_location), ("Save", self.save_location))):
            grid.addWidget(QLabel(title), row, 0)
            grid.addWidget(field, row, 1)
            field.setTextInteractionFlags(Qt.TextSelectableByMouse)
        grid.setColumnStretch(1, 1)
        grid.addWidget(self.open_btn, 0, 2)
        grid.addWidget(self.fetch_web_btn, 1, 2)
        outer.addWidget(folders)
        self.web_sync_root = QSplitter()
        outer.addWidget(self.web_sync_root, 1)

        p1_box = QGroupBox("Phase 1 · Cấu hình 11 Đội Giải & Xuất Master JSON (27.003 cầu thủ)")
        p1_layout = QVBoxLayout(p1_box)
        p1_desc = QLabel(
            "Chỉ các cầu thủ thuộc danh sách đội bên dưới được gắn vào CLB của giải; "
            "toàn bộ cầu thủ thuộc các CLB khác ngoài giải sẽ tự động xuất thành Cầu thủ tự do (team = -1)."
        )
        p1_desc.setWordWrap(True)
        p1_desc.setObjectName("previous")
        p1_layout.addWidget(p1_desc)

        self.league_count_badge = QLabel("Đang cấu hình: 11 đội bóng trong giải")
        self.league_count_badge.setObjectName("accentBanner")
        p1_layout.addWidget(self.league_count_badge)

        self.league_teams_table = QTableWidget(0, 3)
        self.league_teams_table.setHorizontalHeaderLabels(
            ["Web Team ID", "PES Team ID", "Tên CLB trong Game"]
        )
        self.league_teams_table.verticalHeader().hide()
        self.league_teams_table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.league_teams_table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.league_teams_table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.league_teams_table.setColumnWidth(0, 105)
        self.league_teams_table.setColumnWidth(1, 105)
        self.league_teams_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.Stretch)
        p1_layout.addWidget(self.league_teams_table, 1)

        add_team_box = QGroupBox("Thêm / Cập nhật đội vào danh sách giải")
        add_layout = QVBoxLayout(add_team_box)
        self.p1_club_picker = ClubPickerWidget(include_free_agent=False, compact=True)
        self.p1_club_picker.favouriteToggled.connect(self._toggle_favourite_club)
        add_layout.addWidget(self.p1_club_picker)

        add_row = QHBoxLayout()
        add_row.addWidget(QLabel("Web Team ID:"))
        self.p1_web_id_spin = QSpinBox()
        self.p1_web_id_spin.setRange(0, 999)
        add_row.addWidget(self.p1_web_id_spin)
        add_btn = QPushButton("Thêm / Cập nhật đội này")
        add_btn.clicked.connect(self._add_or_update_league_team)
        add_row.addWidget(add_btn)
        rm_btn = QPushButton("Xóa đội đã chọn")
        rm_btn.clicked.connect(self._remove_selected_league_team)
        add_row.addWidget(rm_btn)
        reset_11_btn = QPushButton("Mặc định 11 đội")
        reset_11_btn.clicked.connect(self._reset_default_league_teams)
        add_row.addWidget(reset_11_btn)
        add_layout.addLayout(add_row)
        p1_layout.addWidget(add_team_box)

        self.export_master_btn = QPushButton(
            "Phase 1: Xuất 1 file Master JSON (27.003 cầu thủ) ra Desktop"
        )
        self.export_master_btn.setObjectName("primary")
        self.export_master_btn.clicked.connect(self.export_master_json_phase1)
        p1_layout.addWidget(self.export_master_btn)
        self.web_sync_root.addWidget(p1_box)

        right_col = QWidget()
        rc_layout = QVBoxLayout(right_col)
        rc_layout.setContentsMargins(0, 0, 0, 0)

        p3_box = QGroupBox("Phase 3 · Cấu hình Kết nối API Website (GET & POST)")
        p3_form = QFormLayout(p3_box)
        self.api_url_edit = QLineEdit(self.api_config.api_url)
        self.api_url_edit.setPlaceholderText("Ví dụ: https://273.sainted.vn/tool-api.php")
        p3_form.addRow("Link API Website:", self.api_url_edit)

        token_row = QHBoxLayout()
        self.api_token_edit = QLineEdit(self.api_config.token)
        self.api_token_edit.setEchoMode(QLineEdit.Password)
        self.api_token_edit.setPlaceholderText("Nhập Bearer Secret Token do Dev Web cấp…")
        token_row.addWidget(self.api_token_edit, 1)
        self.toggle_token_btn = QPushButton("Hiện")
        self.toggle_token_btn.clicked.connect(self._toggle_token_visibility)
        token_row.addWidget(self.toggle_token_btn)
        p3_form.addRow("Auth Bearer Token:", token_row)

        p3_btns = QHBoxLayout()
        save_cfg_btn = QPushButton("Lưu cấu hình API")
        save_cfg_btn.clicked.connect(self.save_api_config_from_ui)
        p3_btns.addWidget(save_cfg_btn)
        self.p3_ping_btn = QPushButton("Test kết nối (GET ping)")
        self.p3_ping_btn.setObjectName("primary")
        self.p3_ping_btn.clicked.connect(self.test_api_ping)
        p3_btns.addWidget(self.p3_ping_btn)
        p3_btns.addStretch()
        p3_form.addRow("", p3_btns)

        self.api_status_label = QLabel(
            "✔ Đã lưu cấu hình API." if self.api_config.is_configured else "• Chưa cấu hình API."
        )
        self.api_status_label.setWordWrap(True)
        self.api_status_label.setObjectName("scanPreview")
        p3_form.addRow("Trạng thái:", self.api_status_label)
        rc_layout.addWidget(p3_box)

        p4_box = QGroupBox("Phase 4 · Nhận lệnh từ Web (GET) → Xuất Save → Báo hoàn thành (POST)")
        p4_layout = QVBoxLayout(p4_box)
        p4_btns = QHBoxLayout()
        self.p4_get_btn = QPushButton("1. Lấy thông tin từ Web (GET pending_updates)")
        self.p4_get_btn.setObjectName("primary")
        self.p4_get_btn.clicked.connect(self.fetch_updates_from_web)
        p4_btns.addWidget(self.p4_get_btn)

        self.retry_post_btn = QPushButton("Gửi lại POST xác nhận hoàn thành lên Web")
        self.retry_post_btn.clicked.connect(self.retry_pending_post_to_web)
        p4_btns.addWidget(self.retry_post_btn)
        p4_btns.addStretch()
        p4_layout.addLayout(p4_btns)

        p4_hint = QLabel(
            "Quy trình Phase 4: Bấm 'Lấy thông tin từ Web' → Kiểm tra chỉ số mới & Transfer đã tự động nạp → "
            "Bấm 'Xuất dữ liệu file save' ở góc trên phải → Tool tự lưu EDIT + .bak và bắn POST hoàn thành về Web."
        )
        p4_hint.setWordWrap(True)
        p4_hint.setObjectName("previous")
        p4_layout.addWidget(p4_hint)

        self.web_log_box = QTextBrowser()
        self.web_log_box.setPlaceholderText(
            "Nhật ký kiểm tra kết nối GET / POST API và kết quả xử lý lệnh từ Website sẽ hiển thị tại đây…"
        )
        p4_layout.addWidget(self.web_log_box, 1)
        rc_layout.addWidget(p4_box, 1)

        self.web_sync_root.addWidget(right_col)
        self.web_sync_root.setSizes([580, 760])

    def _load_league_mappings(self) -> list[LeagueTeamMapping]:
        raw = self.settings.value("league_team_mappings", "")
        if raw:
            try:
                parsed = json.loads(str(raw))
                if isinstance(parsed, list) and parsed:
                    return [LeagueTeamMapping.from_dict(item) for item in parsed]
            except Exception:
                pass
        return default_league_mappings(None)

    def _save_league_mappings(self) -> None:
        self.settings.setValue(
            "league_team_mappings",
            json.dumps([m.to_dict() for m in self.league_mappings], ensure_ascii=False),
        )

    def _refresh_league_teams_table(self) -> None:
        if self.catalog:
            self.p1_club_picker.bind(self.catalog, self.favourite_clubs)
            self.league_mappings = [
                LeagueTeamMapping(
                    m.web_team_id,
                    m.pes_team_id,
                    self.catalog.team_infos[m.pes_team_id].name
                    if m.pes_team_id in self.catalog.team_infos
                    else m.name,
                )
                for m in sorted(self.league_mappings, key=lambda x: x.web_team_id)
            ]
        self.league_teams_table.setRowCount(len(self.league_mappings))
        for r_idx, m in enumerate(self.league_mappings):
            for c_idx, txt in enumerate((str(m.web_team_id), str(m.pes_team_id), m.name)):
                self.league_teams_table.setItem(r_idx, c_idx, QTableWidgetItem(txt))
        self.league_count_badge.setText(
            f"Đang cấu hình: {len(self.league_mappings)} đội bóng trong giải "
            f"(cầu thủ ngoài {len(self.league_mappings)} đội này sẽ xuất là Cầu thủ tự do team = -1)"
        )

    def _add_or_update_league_team(self) -> None:
        if not self.catalog:
            return
        pes_tid = self.p1_club_picker.selected_target()
        if not isinstance(pes_tid, int) or pes_tid not in self.catalog.team_infos:
            QMessageBox.warning(self, "Chọn CLB", "Hãy chọn một CLB hợp lệ trong khung chọn CLB.")
            return
        web_id = self.p1_web_id_spin.value()
        name = self.catalog.team_infos[pes_tid].name
        filtered = [
            m
            for m in self.league_mappings
            if m.web_team_id != web_id and m.pes_team_id != pes_tid
        ]
        filtered.append(LeagueTeamMapping(web_team_id=web_id, pes_team_id=pes_tid, name=name))
        self.league_mappings = sorted(filtered, key=lambda x: x.web_team_id)
        self._save_league_mappings()
        self._refresh_league_teams_table()

    def _remove_selected_league_team(self) -> None:
        row = self.league_teams_table.currentRow()
        if row < 0 or row >= len(self.league_mappings):
            QMessageBox.information(self, "Chọn dòng", "Hãy chọn một đội trong bảng để xóa.")
            return
        del self.league_mappings[row]
        self._save_league_mappings()
        self._refresh_league_teams_table()

    def _reset_default_league_teams(self) -> None:
        self.league_mappings = default_league_mappings(self.catalog)
        self._save_league_mappings()
        self._refresh_league_teams_table()

    def export_master_json_phase1(self) -> None:
        if not self.catalog:
            return
        if not self.league_mappings:
            QMessageBox.warning(
                self, "Chưa có đội giải", "Danh sách đội bóng trong giải đang trống."
            )
            return
        desktop_dir = resolve_desktop_dir()
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            out_path, payload = export_master_players_json(
                self.catalog, self.league_mappings, desktop_dir
            )
        except Exception as exc:
            QApplication.restoreOverrideCursor()
            QMessageBox.warning(self, "Xuất Master JSON thất bại", str(exc))
            return
        finally:
            QApplication.restoreOverrideCursor()

        msg = (
            f"Đã xuất thành công 1 file Master JSON duy nhất ra Desktop:\n"
            f"• Đường dẫn: {out_path}\n"
            f"• Tổng số cầu thủ: {payload['totalPlayers']:,}\n"
            f"• Cầu thủ thuộc {payload['leagueTeamsCount']} đội trong giải: {payload['leaguePlayersCount']:,}\n"
            f"• Cầu thủ tự do (ngoài {payload['leagueTeamsCount']} đội giải): {payload['freeAgentsCount']:,}\n\n"
            f"Bạn có thể gửi file này kèm docs/WEB_API_RULES.md cho Dev Website để chuẩn hóa DB ở Phase 2."
        )
        self._append_web_log(f"[Phase 1] Đã xuất Master JSON: {out_path}")
        self.statusBar().showMessage(f"Đã xuất Master JSON (27.003 cầu thủ) ra Desktop: {out_path}")
        QMessageBox.information(self, "Hoàn tất Phase 1 — Xuất Master JSON", msg)

    def _load_api_config(self) -> ApiConfig:
        url = str(self.settings.value("web_api_url", "")).strip()
        enc_token = str(self.settings.value("web_api_token_enc", "")).strip()
        token = unprotect_secret(enc_token) if enc_token else ""
        return ApiConfig(api_url=url, token=token)

    def _toggle_token_visibility(self) -> None:
        if self.api_token_edit.echoMode() == QLineEdit.Password:
            self.api_token_edit.setEchoMode(QLineEdit.Normal)
            self.toggle_token_btn.setText("Ẩn")
        else:
            self.api_token_edit.setEchoMode(QLineEdit.Password)
            self.toggle_token_btn.setText("Hiện")

    def save_api_config_from_ui(self) -> bool:
        url = self.api_url_edit.text().strip()
        token = self.api_token_edit.text().strip()
        self.api_config = ApiConfig(api_url=url, token=token)
        self.settings.setValue("web_api_url", url)
        self.settings.setValue("web_api_token_enc", protect_secret(token) if token else "")
        if self.api_config.is_configured:
            self.api_status_label.setText(f"✔ Đã lưu cấu hình API ({url}) — Token đã mã hóa DPAPI.")
            return True
        self.api_status_label.setText("• Đã xóa hoặc chưa nhập đủ Link API & Token.")
        return False

    def _sync_league_teams_from_api(self, resp: dict) -> None:
        root = resp.get("data") if isinstance(resp.get("data"), dict) else resp
        raw_teams = root.get("leagueTeams")
        if isinstance(raw_teams, list) and raw_teams:
            try:
                parsed = [LeagueTeamMapping.from_dict(item) for item in raw_teams]
                self.league_mappings = sorted(parsed, key=lambda x: x.web_team_id)
                self._save_league_mappings()
                self._refresh_league_teams_table()
            except Exception:
                pass

    def test_api_ping(self) -> None:
        self.save_api_config_from_ui()
        client = WebApiClient(self.api_config)
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            resp = client.ping()
        except WebSyncError as exc:
            QApplication.restoreOverrideCursor()
            self.api_status_label.setText(f"✖ Kết nối thất bại: {exc}")
            self._append_web_log(f"[GET ping] LỖI: {exc}")
            QMessageBox.warning(self, "Test kết nối API thất bại", str(exc))
            return
        finally:
            QApplication.restoreOverrideCursor()

        self._sync_league_teams_from_api(resp)
        root = resp.get("data") if isinstance(resp.get("data"), dict) else resp
        league_name = root.get("leagueName", "Website")
        pending = root.get("pendingCount", "—")
        summary = f"✔ Kết nối OK tới {league_name} · Lệnh chờ (pending): {pending}"
        self.api_status_label.setText(summary)
        self._append_web_log(f"[GET ping] {summary}")
        QMessageBox.information(self, "Kết nối API thành công", summary)

    def fetch_updates_from_web(self) -> None:
        if not self.catalog:
            return
        self.save_api_config_from_ui()
        if not self.api_config.is_configured:
            self.main_tabs.setCurrentIndex(2)
            QMessageBox.information(
                self,
                "Cấu hình API trước",
                "Hãy nhập Link API Website và Auth Bearer Token ở tab 'Đồng bộ Website (API)' trước khi lấy dữ liệu.",
            )
            return

        client = WebApiClient(self.api_config)
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            resp = client.fetch_pending_updates()
        except WebSyncError as exc:
            QApplication.restoreOverrideCursor()
            self._append_web_log(f"[GET pending_updates] LỖI: {exc}")
            QMessageBox.warning(self, "Không lấy được dữ liệu từ Website", str(exc))
            return
        finally:
            QApplication.restoreOverrideCursor()

        self._sync_league_teams_from_api(resp)
        session = apply_web_commands_to_catalog(self.catalog, resp, self.league_mappings)
        self.active_web_batch = session
        self._after_transfers_updated()
        if self.player and self.player.pid in self.catalog.players:
            idx = self.table.currentIndex()
            if idx.isValid():
                self.select(idx)

        if not session.outcomes:
            self._append_web_log(f"[GET {session.batch_id}] Không có lệnh pending nào trên Website.")
            QMessageBox.information(
                self, "Không có lệnh chờ", "Hiện không có giao dịch mới nào đang chờ đồng bộ trên Website."
            )
            return

        lines = [
            f"[GET {session.batch_id}] Đã nạp {session.completed_count} lệnh thành công, "
            f"{session.rejected_count} lệnh bị từ chối:"
        ]
        for out in session.outcomes:
            mark = "✔" if out.status == "completed" else "✖"
            err_suffix = f" — {out.error}" if out.error else ""
            lines.append(f"  {mark} {out.command_id} ({out.cmd_type}): {out.status}{err_suffix}")
        report = "\n".join(lines)
        self._append_web_log(report)
        QMessageBox.information(
            self,
            "Đã nạp lệnh từ Website vào Tool",
            report
            + "\n\nHãy kiểm tra lại chỉ số / danh sách Transfer và bấm 'Xuất dữ liệu file save' để lưu vào game và bắn POST hoàn thành về Website.",
        )

    def _load_pending_post_payload(self) -> dict | None:
        raw = self.settings.value("pending_web_post_json", "")
        if raw:
            try:
                obj = json.loads(str(raw))
                return obj if isinstance(obj, dict) else None
            except Exception:
                return None
        return None

    def _save_pending_post_payload(self, payload: dict | None) -> None:
        self.pending_post_payload = payload
        if payload is None:
            self.settings.remove("pending_web_post_json")
        else:
            self.settings.setValue(
                "pending_web_post_json", json.dumps(payload, ensure_ascii=False)
            )
        self._update_retry_post_btn()

    def _update_retry_post_btn(self) -> None:
        if hasattr(self, "retry_post_btn"):
            has_pending = self.pending_post_payload is not None
            self.retry_post_btn.setEnabled(has_pending)
            if has_pending:
                bid = self.pending_post_payload.get("batchId", "?")
                self.retry_post_btn.setText(f"Gửi lại POST xác nhận ({bid})")
            else:
                self.retry_post_btn.setText("Gửi lại POST xác nhận hoàn thành lên Web")

    def _send_confirm_post_with_conflict_prompt(self, payload: dict) -> tuple[bool, str]:
        self.save_api_config_from_ui()
        client = WebApiClient(self.api_config)
        try:
            resp = client.confirm_updates(payload)
            self._save_pending_post_payload(None)
            return True, f"Thành công (batch {payload['batchId']})"
        except WebSyncError as exc:
            if exc.status_code == 409 and not payload.get("forceSync"):
                ans = QMessageBox.question(
                    self,
                    "Cảnh báo lệch chuỗi Save trên Website (409 Conflict)",
                    f"Website phản hồi mã băm Save trước đó không khớp:\n{exc}\n\n"
                    f"Bạn có muốn Ép đồng bộ (Force Sync) để cập nhật trạng thái mới nhất lên Website không?",
                )
                if ans == QMessageBox.Yes:
                    forced = dict(payload, forceSync=True)
                    try:
                        client.confirm_updates(forced)
                        self._save_pending_post_payload(None)
                        return True, f"Thành công (Force Sync batch {payload['batchId']})"
                    except WebSyncError as exc2:
                        self._save_pending_post_payload(forced)
                        return False, f"Lỗi khi gửi Force Sync ({exc2}) — đã lưu chờ gửi lại"
            self._save_pending_post_payload(payload)
            return False, f"Chưa gửi được ({exc}) — đã lưu hàng đợi để gửi lại"

    def retry_pending_post_to_web(self) -> None:
        if not self.pending_post_payload:
            return
        ok, msg = self._send_confirm_post_with_conflict_prompt(self.pending_post_payload)
        self._append_web_log(f"[Retry POST] {msg}")
        if ok:
            QMessageBox.information(self, "Đồng bộ bù POST thành công", msg)
        else:
            QMessageBox.warning(self, "Gửi lại POST chưa thành công", msg)

    def _append_web_log(self, text: str) -> None:
        if hasattr(self, "web_log_box"):
            stamp = __import__("datetime").datetime.now().strftime("%H:%M:%S")
            self.web_log_box.append(f"[{stamp}] {text}")

    def export_json_to_desktop(self) -> None:
        if not self.catalog:
            return
        desktop_dir = resolve_desktop_dir()
        try:
            json_file = self.catalog.export_transactions_json(desktop_dir)
        except Exception as exc:
            QMessageBox.warning(self, "Xuất file JSON thất bại", str(exc))
            return
        self.statusBar().showMessage(f"Đã xuất file JSON giao dịch ra Desktop: {json_file}")
        QMessageBox.information(
            self,
            "Đã xuất file JSON ra Desktop",
            f"Đã lưu báo cáo JSON toàn bộ giao dịch tại:\n{json_file}",
        )

    def export(self) -> None:
        if not self.catalog or not self.catalog.has_pending_changes:
            return
        dialog = ExportSaveDialog(
            self,
            self.catalog,
            api_configured=self.api_config.is_configured,
            active_web_batch=self.active_web_batch,
        )
        if dialog.exec() != QDialog.Accepted:
            return

        target_dir = dialog.selected_save_dir
        json_dir = dialog.desktop_dir if dialog.export_json_checkbox.isChecked() else None
        want_post_web = dialog.post_web_checkbox.isChecked() and self.api_config.is_configured
        prev_sha_hex = self.catalog.hash.hex()

        try:
            result = self.catalog.save_to_game(
                target_dir, max_backups=3, export_json_dir=json_dir
            )
        except Exception as exc:
            QMessageBox.warning(self, "Xuất dữ liệu file save thất bại", str(exc))
            return

        new_sha_hex = __import__("hashlib").sha256(result.edit_path.read_bytes()).hexdigest()
        post_payload = build_confirm_post_payload(
            self.catalog,
            self.league_mappings,
            previous_sha256=prev_sha_hex,
            new_sha256=new_sha_hex,
            session=self.active_web_batch,
            force_sync=False,
        )

        self.notice_label.setText(
            f"Đã lưu EDIT mới vào {result.edit_path} "
            + (f"(backup: {result.backup_path.name}, " if result.backup_path else "(")
            + f"đang giữ {len(result.kept_backups)}/3 bản .bak gần nhất)"
            + (f" · JSON Desktop: {result.json_path.name}" if result.json_path else "")
            + f".  —  {RELOAD_GAME_NOTICE}"
        )
        self.notice_frame.show()

        self.catalog.reload_save(result.edit_path)
        self.settings.setValue("save_dir", str(self.catalog.save_dir))
        self.settings.setValue("save", str(self.catalog.save))
        self.active_web_batch = None
        self._after_transfers_updated()
        if self.player and self.player.pid in self.catalog.players:
            idx = self.table.currentIndex()
            if idx.isValid():
                self.select(idx)

        web_sync_note = ""
        if want_post_web:
            ok_post, msg_post = self._send_confirm_post_with_conflict_prompt(post_payload)
            web_sync_note = f"• Đồng bộ POST Website: {msg_post}\n"
            self._append_web_log(f"[POST confirm_updates] {msg_post}")

        bak_lines = (
            "\n".join(f"  • {b.name}" for b in result.kept_backups)
            if result.kept_backups
            else "  • (Chưa có file EDIT cũ trước đó)"
        )
        json_line = (
            f"• File JSON giao dịch (Desktop): {result.json_path}\n"
            if result.json_path is not None
            else ""
        )
        QMessageBox.information(
            self,
            "Đã xuất dữ liệu vào thư mục Save Game",
            f"Đã cập nhật thành công:\n"
            f"• Số cầu thủ cập nhật chỉ số: {result.updated_players}\n"
            f"• Số thao tác Transfer: {result.applied_transfers}\n"
            f"• File EDIT mới: {result.edit_path}\n"
            f"{json_line}"
            f"{web_sync_note}\n"
            f"Các phiên backup (.bak) đang lưu giữ (tối đa 3 phiên gần nhất):\n{bak_lines}\n\n"
            f"⚠️ {RELOAD_GAME_NOTICE}",
        )

    def allow_discard(self) -> bool:
        return (
            not self.catalog
            or not self.catalog.has_pending_changes
            or QMessageBox.question(
                self,
                "Đóng phiên chỉnh sửa",
                "Đóng phiên hiện tại? Các thay đổi cầu thủ và Transfer chưa bấm 'Xuất dữ liệu file save' sẽ bị hủy.",
            )
            == QMessageBox.Yes
        )

    def closeEvent(self, event) -> None:
        if self.allow_discard():
            event.accept()
        else:
            event.ignore()


def main() -> int:
    is_check_load = len(sys.argv) >= 2 and sys.argv[1] == "--check-load"
    if is_check_load and len(sys.argv) != 4:
        return 2
    if sys.platform == "win32":
        try:
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
                "273.FMTool.Desktop.v1.0.0"
            )
        except Exception:
            pass
    app = QApplication(sys.argv)
    app.setApplicationName(APP_TITLE)
    icon = load_app_icon()
    if not icon.isNull():
        app.setWindowIcon(icon)
    saved_mode = str(QSettings("Football Life Tools", SETTINGS_APP_KEY).value("ui_theme_mode", "dark"))
    apply_modern_theme(app, saved_mode if saved_mode in ("dark", "light") else "dark")
    window = Window(autoload=not is_check_load)
    if not icon.isNull():
        window.setWindowIcon(icon)
    if is_check_load:
        try:
            ok = window.load(Path(sys.argv[2]), Path(sys.argv[3]), diagnostic=True)
            return 0 if ok and window.player and window.tabs.isEnabled() else 1
        except Exception:
            return 2
    window.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
