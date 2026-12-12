# PyInstaller recipe:   pyinstaller garment_flow.spec
# Result: dist/GarmentFlow/GarmentFlow.exe  (copy your .env next to the .exe)
# Set GF_CONSOLE=1 before building to get a console window that shows errors.
import os
from PyInstaller.utils.hooks import collect_submodules

hidden = (collect_submodules("uvicorn") + collect_submodules("fastapi") + collect_submodules("starlette")
          + collect_submodules("backend") + collect_submodules("database") + collect_submodules("desktop")
          + ["psycopg2", "multipart", "openpyxl", "dotenv", "anyio", "h11"])
datas = [("frontend", "frontend"), ("static", "static"), ("templates", "templates"),
         ("database/seed_data", "database/seed_data"), (".env.example", ".")]

a = Analysis(["app.py"], pathex=["."], datas=datas, hiddenimports=hidden, excludes=["tkinter", "pytest", "matplotlib"])
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="GarmentFlow",
          console=bool(os.environ.get("GF_CONSOLE")), icon="static/app_icon.ico")
coll = COLLECT(exe, a.binaries, a.datas, name="GarmentFlow")
