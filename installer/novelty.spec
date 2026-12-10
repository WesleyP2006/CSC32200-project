# PyInstaller recipe, used by build.py.
import os
import sys

root = os.path.dirname(SPECPATH)

a = Analysis(
    ["launch.py"],
    pathex=[root],
    datas=[(os.path.join(root, "build", "data"), "data"),
           (os.path.join(root, "novelty", "assets"), os.path.join("novelty", "assets")),
           (os.path.join(root, "novelty", "models"), os.path.join("novelty", "models"))],
)
version = None
if sys.platform == "win32":
    from PyInstaller.utils.win32.versioninfo import (
        FixedFileInfo, StringFileInfo, StringStruct, StringTable, VarFileInfo, VarStruct, VSVersionInfo)
    words = {"ProductName": "Novelty", "FileDescription": "Novelty", "CompanyName": "Team WHJJN",
             "FileVersion": "1.0.0", "ProductVersion": "1.0.0", "OriginalFilename": "Novelty.exe"}
    version = VSVersionInfo(ffi=FixedFileInfo(filevers=(1, 0, 0, 0), prodvers=(1, 0, 0, 0)), kids=[
        StringFileInfo([StringTable("040904B0", [StringStruct(k, v) for k, v in words.items()])]),
        VarFileInfo([VarStruct("Translation", [0x0409, 1200])])])
exe = EXE(PYZ(a.pure), a.scripts, exclude_binaries=True, name="Novelty", console=False, icon="icon.png",
          version=version)
files = COLLECT(exe, a.binaries, a.datas, name="Novelty")
if sys.platform == "darwin":
    BUNDLE(files, name="Novelty.app", icon="icon.png", bundle_identifier="com.whjjn.novelty", version="1.0.0",
           info_plist={"NSCameraUsageDescription": "Novelty uses the camera so you can log in with your face.",
                       "LSMinimumSystemVersion": "15.0"})  # opencv-python needs macOS 15
