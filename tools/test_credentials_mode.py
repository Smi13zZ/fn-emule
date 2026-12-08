# -*- coding: utf-8 -*-
"""验证 emule 三处「含凭据的文件」落盘后权限是 600。

背景：@appdata/fn-emule 与 amule/ 目录都是 777（aMule 引擎要以 root 之外的
身份写盘，放开目录是有理由的）。但目录放开不等于文件可以放开 —— 三处文件里
都有口令：

  1. backups/*.tar.gz      归档，含 settings.json（ec_password）与 amule.conf（ECPassword）
  2. backups/*.json        「导出到应用文件夹」的整份配置，含 ec_password
  3. amule/amule.conf      ECPassword（面板口令的 MD5）

tarfile / open() 默认按 0666&~umask 建文件，不显式 chmod 就是 0644，任何本地
用户都能读走 EC 口令并连上引擎的 EC 端口。这个脚本锁住「必须 600」。

POSIX 权限位只在 Linux/macOS 上有意义；Windows 的 chmod 只有只读位语义，
os.stat 恒报 0o666/0o777。所以在 Windows 上跳过权限断言、只验证流程跑通，
真正的结论必须从真机取。

用法：python tools/test_credentials_mode.py
"""

import os
import shutil
import stat
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(HERE)
SERVER = os.path.join(REPO_ROOT, "src", "emule", "app", "server")
CORE = os.path.join(SERVER, "core")
WORK = os.path.join(REPO_ROOT, "tmp", "_cred_mode_test")

POSIX = os.name == "posix"
FAILS = []


def check(ok, label, detail=""):
    print(("  PASS  " if ok else "  FAIL  ") + label
          + (("  " + detail) if detail and not ok else ""))
    if not ok:
        FAILS.append(label)


def mode_of(path):
    return stat.S_IMODE(os.stat(path).st_mode)


def reset():
    if os.path.isdir(WORK):
        shutil.rmtree(WORK, ignore_errors=True)
    os.makedirs(WORK, exist_ok=True)


def run():
    reset()
    var_dir = os.path.join(WORK, "var")
    os.makedirs(var_dir, exist_ok=True)

    if SERVER not in sys.path:
        sys.path.insert(0, SERVER)
    if CORE not in sys.path:
        sys.path.insert(0, CORE)

    import store as storemod

    st = storemod.Store(var_dir, version="test")
    # 让 settings.json 真正落盘：BACKUP_MEMBERS 只打已存在的文件，
    # 没有它归档里就少一份，测试也就验证不到「归档含口令」这个前提。
    st.save()

    # amule.conf 不是 Store 建的，由 AmuleCtl.write_conf() 生成。
    # 必须先把它写出来，否则备份归档里没有它（BACKUP_MEMBERS 只打已存在的文件）。
    import amule_ctl as ctlmod
    ctl = ctlmod.AmuleCtl(lambda: st.data, var_dir)
    conf = ctl.write_conf()

    print("[A] 归档备份：backups/*.tar.gz")
    res = st.backup_create(tag="manual")
    arch = res["path"]
    check(os.path.isfile(arch), "归档已生成", arch)
    check(os.path.basename(os.path.dirname(arch)) == "backups",
          "落在 backups 下", arch)
    if POSIX:
        check(mode_of(arch) == 0o600, "归档权限 600", oct(mode_of(arch)))
    else:
        check(True, "权限断言在 Windows 上跳过")

    print("[B] 导出到文件夹：backups/*.json")
    dest = st.export_config_file()
    check(os.path.isfile(dest), "导出文件已生成", dest)
    if POSIX:
        check(mode_of(dest) == 0o600, "导出配置权限 600", oct(mode_of(dest)))
    else:
        check(True, "权限断言在 Windows 上跳过")

    print("[C] amule.conf")
    check(os.path.isfile(conf), "amule.conf 已生成", conf)
    body = open(conf, encoding="utf-8", errors="replace").read()
    check("ECPassword" in body, "里面确实有 ECPassword 字段")
    if POSIX:
        check(mode_of(conf) == 0o600, "amule.conf 权限 600", oct(mode_of(conf)))
    else:
        check(True, "权限断言在 Windows 上跳过")

    print("[D] 目录本身仍保持 777（引擎要以 root 之外的路径写盘）")
    if POSIX:
        # 目录放开是有意的：收紧它会让下载落盘失败。改的是文件，不是目录。
        check(mode_of(st.amule_dir) & 0o007 == 0o007,
              "amule/ 目录仍对其它位开放", oct(mode_of(st.amule_dir)))
    else:
        check(True, "权限断言在 Windows 上跳过")

    print("[E] 归档里确实能读到口令（说明 600 是必要的）")
    import tarfile
    with tarfile.open(arch, "r:gz") as tf:
        names = tf.getnames()
    check("settings.json" in names, "归档含 settings.json", repr(names))
    check("amule/amule.conf" in names, "归档含 amule.conf", repr(names))

    if os.path.isdir(WORK):
        shutil.rmtree(WORK, ignore_errors=True)

    print()
    if FAILS:
        print("%d FAIL" % len(FAILS))
        for f in FAILS:
            print("  - " + f)
        return 1
    print("ALL PASS")
    return 0


if __name__ == "__main__":
    sys.exit(run())
