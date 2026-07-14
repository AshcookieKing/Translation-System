"""Download and launch VB-Audio Virtual Cable installer."""

from __future__ import annotations

import subprocess
import tempfile
import zipfile
from pathlib import Path
from urllib.request import urlretrieve

# Official VB-Audio package
VBCABLE_URL = "https://download.vb-audio.com/Download_CABLE/VBCABLE_Driver_Pack45.zip"


def install_vbcable() -> str:
    """
    Download VB-Cable pack and open the installer folder / run setup.
    Requires admin rights for the actual driver install.
    """
    if _cable_present():
        return (
            "VB-Cable уже установлен.\n"
            "В Discord: Настройки → Голос → Устройство ввода → CABLE Output.\n"
            "В оверлее: озвучка → CABLE Input."
        )

    dest = Path(tempfile.gettempdir()) / "VBCABLE_Driver_Pack"
    dest.mkdir(parents=True, exist_ok=True)
    zip_path = dest / "VBCABLE.zip"

    urlretrieve(VBCABLE_URL, zip_path)
    with zipfile.ZipFile(zip_path, "r") as zf:
        zf.extractall(dest)

    # Find setup exe
    setups = list(dest.rglob("VBCABLE_Setup_x64.exe")) + list(dest.rglob("VBCABLE_Setup.exe"))
    if not setups:
        subprocess.Popen(["explorer", str(dest)])
        return (
            f"Архив скачан в {dest}.\n"
            "Запустите VBCABLE_Setup_x64.exe от имени администратора, затем перезагрузите ПК."
        )

    setup = setups[0]
    # Open folder and try to start elevated installer
    subprocess.Popen(["explorer", "/select,", str(setup)])
    try:
        subprocess.Popen(
            [
                "powershell",
                "-Command",
                f'Start-Process -FilePath "{setup}" -Verb RunAs',
            ]
        )
    except Exception:
        pass

    return (
      "Запущен установщик VB-Cable (нужны права администратора).\n"
      "После установки перезагрузите ПК.\n"
      "Затем:\n"
      "1) В оверлее выберите CABLE Input для озвучки\n"
      "2) В Discord микрофон = CABLE Output"
    )


def _cable_present() -> bool:
    try:
        from src.services.audio_capture import find_vbcable
        return find_vbcable() is not None
    except Exception:
        return False
