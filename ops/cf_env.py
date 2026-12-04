"""Cloudflare 发布 token 的本机加密存档。

用 Windows DPAPI 按当前用户加密，存在仓库之外（%USERPROFILE%\\.ecobox\）。
文件拷到别的机器或别的账户都解不开，也不会被 git 带进仓库。

    py -3.12 ops/cf_env.py save              # 交互录入一次，不回显
    py -3.12 ops/cf_env.py status            # 看有没有、能不能解开
    py -3.12 ops/cf_env.py print             # 打印明文给 shell 用（谨慎）
    py -3.12 ops/cf_env.py clear             # 删除存档

发布前装进环境变量：
    py -3.12 ops/cf_env.py load && py -3.12 ops/push_sampling.py

Windows 上给当前 PowerShell 会话注入：
    $env:CLOUDFLARE_API_TOKEN = (py -3.12 ops/cf_env.py print)
"""
from __future__ import annotations

import ctypes
import ctypes.wintypes as wt
import getpass
import os
import subprocess
import sys

NAME = "CLOUDFLARE_API_TOKEN"
STORE_DIR = os.path.join(os.path.expanduser("~"), ".ecobox")
STORE_FILE = os.path.join(STORE_DIR, NAME.lower() + ".bin")

CRYPTPROTECT_UI_FORBIDDEN = 0x1


class DATA_BLOB(ctypes.Structure):
    _fields_ = [("cbData", wt.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _blob(data: bytes) -> DATA_BLOB:
    buf = ctypes.create_string_buffer(data, len(data))
    return DATA_BLOB(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))


def _take(blob: DATA_BLOB) -> bytes:
    try:
        return ctypes.string_at(blob.pbData, blob.cbData)
    finally:
        ctypes.windll.kernel32.LocalFree(blob.pbData)


def protect(plain: str) -> bytes:
    out = DATA_BLOB()
    ok = ctypes.windll.crypt32.CryptProtectData(
        ctypes.byref(_blob(plain.encode("utf-8"))), NAME, None, None, None,
        CRYPTPROTECT_UI_FORBIDDEN, ctypes.byref(out))
    if not ok:
        raise OSError(ctypes.get_last_error(), "CryptProtectData 失败")
    return _take(out)


def unprotect(blob: bytes) -> str:
    out = DATA_BLOB()
    ok = ctypes.windll.crypt32.CryptUnprotectData(
        ctypes.byref(_blob(blob)), None, None, None, None,
        CRYPTPROTECT_UI_FORBIDDEN, ctypes.byref(out))
    if not ok:
        raise OSError(ctypes.get_last_error(),
                      "CryptUnprotectData 失败（换了用户或换了机器？）")
    return _take(out).decode("utf-8")


def tighten(path: str) -> None:
    user = os.environ.get("USERNAME", "")
    subprocess.run(["icacls", path, "/inheritance:r", "/grant:r", f"{user}:(R,W)"],
                   capture_output=True, check=False)


def read_store() -> str:
    with open(STORE_FILE, "rb") as f:
        return unprotect(f.read())


def cmd_save() -> int:
    os.makedirs(STORE_DIR, exist_ok=True)
    first = getpass.getpass(f"粘贴 {NAME}（不回显）: ").strip()
    if not first:
        print("空值，未保存", file=sys.stderr)
        return 1
    if getpass.getpass("再粘一次确认: ").strip() != first:
        print("两次不一致，未保存", file=sys.stderr)
        return 1
    with open(STORE_FILE, "wb") as f:
        f.write(protect(first))
    tighten(STORE_FILE)
    print(f"已加密保存到 {STORE_FILE}（{os.path.getsize(STORE_FILE)} 字节）")
    return 0


def cmd_status() -> int:
    if not os.path.exists(STORE_FILE):
        print(f"未保存：{STORE_FILE} 不存在")
        return 1
    try:
        val = read_store()
    except OSError as e:
        print(f"存档存在但解不开：{e}")
        return 1
    print(f"可解密，{os.path.getsize(STORE_FILE)} 字节，明文长度 {len(val)}")
    print(f"前缀 {val[:4]}…  后缀 …{val[-4:]}")
    return 0


def cmd_print() -> int:
    try:
        sys.stdout.write(read_store())
        return 0
    except OSError as e:
        print(str(e), file=sys.stderr)
        return 1


def cmd_clear() -> int:
    if os.path.exists(STORE_FILE):
        os.remove(STORE_FILE)
        print(f"已删除 {STORE_FILE}")
    else:
        print("本来就没有存档")
    return 0


COMMANDS = {"save": cmd_save, "status": cmd_status,
            "print": cmd_print, "clear": cmd_clear}

if __name__ == "__main__":
    if len(sys.argv) < 2 or sys.argv[1] not in COMMANDS:
        print(__doc__)
        sys.exit(2)
    sys.exit(COMMANDS[sys.argv[1]]())
