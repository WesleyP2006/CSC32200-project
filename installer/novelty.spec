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
exe = EXE(PYZ(a.pure), a.scripts, exclude_binaries=True, name="Novelty", console=False, icon="icon.png")
files = COLLECT(exe, a.binaries, a.datas, name="Novelty")
if sys.platform == "darwin":
    BUNDLE(files, name="Novelty.app", icon="icon.png", bundle_identifier="com.whjjn.novelty", version="1.0.0",
           info_plist={"NSCameraUsageDescription": "Novelty uses the camera so you can log in with your face.",
                       "LSMinimumSystemVersion": "15.0"})  # opencv-python needs macOS 15
