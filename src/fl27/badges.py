"""Load team and competition PNGs from the installed game's symbol archive."""

import mmap
import re
from functools import lru_cache
from pathlib import Path

from PySide6.QtGui import QIcon, QPixmap

from fl27.transfers import _read_cpk_competition_meta
from fl27.vendor import cpk


@lru_cache(maxsize=2)
def game_badges(game: Path):
    teams, competitions = {}, {}
    archive = game / "Data" / "dt15_x64.cpk"
    try:
        with archive.open("rb") as stream, mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as data:
            toc, rows = cpk._parse_toc_rows(data)
            for row in rows:
                directory = row.get("DirName")
                if directory == "common/render/symbol/flag":
                    match = re.fullmatch(r"e_(\d+)_r\.png", row["FileName"])
                    icons = teams
                elif directory == "common/render/symbol/emblemLc":
                    match = re.fullmatch(r"emb_(\d+)_(?:w_)?l\.png", row["FileName"])
                    icons = competitions
                else:
                    continue
                if match:
                    size = row["FileSize"]
                    start = cpk._payload_start(data, toc, row["FileOffset"], size, row["_ContentOffset"])
                    pixmap = QPixmap()
                    if pixmap.loadFromData(data[start:start + size], "PNG"):
                        icons[int(match[1])] = QIcon(pixmap)
    except (OSError, ValueError):
        pass
    meta = _read_cpk_competition_meta(game / "download" / "data_s2627.cpk")
    leagues = {label: competitions[cid] for cid, label in meta.items() if cid in competitions}
    return teams, leagues
