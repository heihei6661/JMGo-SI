# -*- coding: utf-8 -*-
"""core_guard.py —— 核心自保护（只销毁我们自己的核心产物，不碰用户东西）。

边界（用户确认）：
  · 允许：清内存密钥、删核心自己的缓存、删 core/ 下编译产物、写 TAMPERED 标记、停用核心；
  · 禁止：删用户数据/项目/备份/日志，联网上报，远程触发，执行任意命令。

触发（2-of-3，避免误杀）：
  ① 核心文件哈希与签名清单不符；
  ② 调试器/跟踪器附加（sys.gettrace / PYTHONINSPECT / sys.flags.debug）；
  ③ 动态库注入（DYLD_INSERT_LIBRARIES / LD_PRELOAD）。

默认不启用：只有 release 构建（JMG_CORE_RELEASE=1）才检查；
开发/CI 用 JMG_CORE_DEV=1 或默认环境直接跳过。检查只在启动时做一次，不轮询、不联网。
"""
import hashlib
import hmac
import json
import os
import shutil
import sys
import time

_HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(_HERE, ".."))

CORE_DIR = os.path.join(ROOT, "core")
CACHE_DIR = os.path.join(_HERE, ".core_cache")
STATE = os.path.join(_HERE, ".core_state.json")
MANIFEST = os.path.join(ROOT, "core_manifest.json")
SECRET = os.path.join(ROOT, "core_secret.key")
PUBKEY = os.path.join(ROOT, "core_pubkey.pem")

PROTECT_EXT = (".so", ".pyd", ".dylib")


class CoreDisabled(RuntimeError):
    """核心已被判定篡改并停用。"""


def _now():
    return int(time.time())


def _sha(path):
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _safe_under(path, base):
    try:
        p = os.path.realpath(path)
        b = os.path.realpath(base)
        return p == b or p.startswith(b + os.sep)
    except Exception:
        return False


def _wipe_dir(path, base):
    """只删 path 内部的内容，且 path 必须在 base 之内。"""
    if not _safe_under(path, base) or not os.path.isdir(path):
        return 0
    n = 0
    for name in os.listdir(path):
        p = os.path.join(path, name)
        try:
            if os.path.isdir(p) and not os.path.islink(p):
                shutil.rmtree(p)
            else:
                os.remove(p)
            n += 1
        except Exception:
            pass
    return n


class Guard:
    def __init__(self, root=ROOT, core_dir=None, cache_dir=None):
        self.root = os.path.abspath(root)
        self.core_dir = core_dir or os.path.join(self.root, "core")
        self.cache_dir = cache_dir or os.path.join(self.root, "logic", ".core_cache")
        self.state = os.path.join(self.root, "logic", ".core_state.json")
        self.manifest = os.path.join(self.root, "core_manifest.json")
        self.secret = os.path.join(self.root, "core_secret.key")
        self.pubkey = os.path.join(self.root, "core_pubkey.pem")

    # ---------------- 模式 ----------------
    @staticmethod
    def release_mode():
        return os.environ.get("JMG_CORE_RELEASE") == "1"

    @staticmethod
    def dev_mode():
        return os.environ.get("JMG_CORE_DEV") == "1"

    # ---------------- 清单 ----------------
    def _files(self):
        out = []
        if not os.path.isdir(self.core_dir):
            return out
        for base, _dirs, names in os.walk(self.core_dir):
            for n in sorted(names):
                if n.endswith(PROTECT_EXT):
                    p = os.path.join(base, n)
                    out.append(os.path.relpath(p, self.root))
        return sorted(out)

    def _canon(self, files, version):
        return json.dumps({"version": version, "files": files},
                          ensure_ascii=False, sort_keys=True).encode("utf-8")

    def _sign(self, payload, keyfile=None):
        keyfile = keyfile or self.secret
        if not os.path.exists(keyfile):
            os.makedirs(os.path.dirname(keyfile), exist_ok=True)
            with open(keyfile, "wb") as fh:
                fh.write(os.urandom(32))
            os.chmod(keyfile, 0o600)
        with open(keyfile, "rb") as fh:
            key = fh.read()
        return hmac.new(key, payload, hashlib.sha256).hexdigest()

    def seal(self, version="1"):
        files = {}
        for rel in self._files():
            files[rel] = _sha(os.path.join(self.root, rel))
        payload = self._canon(files, version)
        man = {"version": version, "files": files, "alg": "hmac-sha256",
               "sig": self._sign(payload), "ts": _now()}
        with open(self.manifest, "w", encoding="utf-8") as fh:
            json.dump(man, fh, ensure_ascii=False, indent=1, sort_keys=True)
        return man

    def _load_manifest(self):
        try:
            with open(self.manifest, encoding="utf-8") as fh:
                return json.load(fh)
        except Exception:
            return None

    def hash_ok(self):
        man = self._load_manifest()
        if man is None:
            return True                     # 没有清单=未启用保护，不误判
        payload = self._canon(man.get("files") or {}, man.get("version") or "1")
        try:
            if man.get("alg") == "hmac-sha256":
                if not os.path.exists(self.secret):
                    return False
                expect = self._sign(payload)
                if not hmac.compare_digest(expect, man.get("sig") or ""):
                    return False
            # 签名通过还要逐文件校验哈希（此前 HMAC 分支直接 return，漏了文件校验）
        except Exception:
            return False
        for rel, want in (man.get("files") or {}).items():
            p = os.path.join(self.root, rel)
            if not _safe_under(p, self.root) or not os.path.exists(p):
                return False
            if _sha(p) != want:
                return False
        return True

    # ---------------- 信号 ----------------
    def signals(self):
        man = self._load_manifest()
        files_ok = True
        if man is not None:
            for rel, want in (man.get("files") or {}).items():
                p = os.path.join(self.root, rel)
                if not os.path.exists(p) or _sha(p) != want:
                    files_ok = False
                    break
        debug = (sys.gettrace() is not None
                 or bool(os.environ.get("PYTHONINSPECT"))
                 or bool(sys.flags.debug))
        inject = bool(os.environ.get("DYLD_INSERT_LIBRARIES")
                      or os.environ.get("LD_PRELOAD")
                      or os.environ.get("DYLD_FRAMEWORK_PATH"))
        return {"hash": not files_ok, "debug": debug, "inject": inject}

    # ---------------- 销毁 ----------------
    def self_destruct(self, reason=""):
        """销毁核心：删 core/ 下的产物 + 自己的缓存/清单/密钥；用户文件永不碰。"""
        wiped = _wipe_dir(self.cache_dir, os.path.dirname(self.cache_dir)
                          if self.cache_dir.startswith(self.root) else self.root)
        removed_core = 0
        # 默认销毁；JMG_CORE_KEEP=1 只给构建/调试用，release 文档明确禁用
        if os.path.isdir(self.core_dir) and os.environ.get("JMG_CORE_KEEP") != "1":
            for name in os.listdir(self.core_dir):
                p = os.path.join(self.core_dir, name)
                if not _safe_under(p, self.core_dir):
                    continue
                try:
                    if os.path.isdir(p) and not os.path.islink(p):
                        shutil.rmtree(p)
                    else:
                        os.remove(p)
                    removed_core += 1
                except Exception:
                    pass
            # 清单和本地密钥也是核心侧产物，一并清掉（重装时重新生成）
            for p in (self.manifest, self.secret):
                try:
                    if os.path.exists(p):
                        os.remove(p)
                except Exception:
                    pass
        os.makedirs(os.path.dirname(self.state), exist_ok=True)
        with open(self.state, "w", encoding="utf-8") as fh:
            json.dump({"tampered": True, "reason": reason,
                       "signals": self.signals(), "ts": _now(),
                       "wiped_cache": wiped, "removed_core": removed_core},
                      fh, ensure_ascii=False, indent=1)
        raise CoreDisabled(
            "检测到核心被篡改，核心已销毁（core/ 下的产物已删除；用户数据未动）。"
            "重新安装核心包后恢复。")

    def enforce(self, force=False):
        """启动时调用一次。非 release 且未 force → 直接放行。"""
        if self.dev_mode():
            return {"state": "dev"}
        if not (self.release_mode() or force):
            return {"state": "off"}
        if os.path.exists(self.state):
            raise CoreDisabled(
                "核心处于 TAMPERED 状态（已停用）。用户数据未动；"
                "重新安装核心或 core_guard.py reset --force 后恢复。")
        sig = self.signals()
        if sum(1 for v in sig.values() if v) >= 2:
            self.self_destruct(reason="2-of-3: " + ", ".join(
                k for k, v in sig.items() if v))
        return {"state": "ok", "signals": sig}

    def reset(self, force=False):
        if not force and os.environ.get("JMG_CORE_RESET") != "1":
            raise RuntimeError("需要 --force 或 JMG_CORE_RESET=1 才能清除 TAMPERED")
        if os.path.exists(self.state):
            os.remove(self.state)
            return True
        return False

    def status(self):
        man = self._load_manifest()
        return {
            "release": self.release_mode(),
            "dev": self.dev_mode(),
            "manifest": bool(man),
            "manifest_version": (man or {}).get("version"),
            "protected_files": len((man or {}).get("files") or {}),
            "hash_ok": self.hash_ok(),
            "signals": self.signals(),
            "tampered": os.path.exists(self.state),
            "cache_dir": self.cache_dir,
        }


# ---------------- 模块级默认实例（给 server.py 用） ----------------
_DEFAULT = Guard()


def enforce(force=False):
    return _DEFAULT.enforce(force=force)


def status():
    return _DEFAULT.status()


def _selftest():
    import tempfile
    ok = []
    tmp = tempfile.mkdtemp(prefix="coreguard-")
    try:
        g = Guard(root=tmp)
        os.makedirs(os.path.join(tmp, "core"), exist_ok=True)
        os.makedirs(os.path.join(tmp, "logic", ".core_cache"), exist_ok=True)
        coref = os.path.join(tmp, "core", "core.so")
        with open(coref, "wb") as fh:
            fh.write(b"CORE-V1")
        # 用户文件（必须始终保留）
        userf = os.path.join(tmp, "user_data.txt")
        with open(userf, "w") as fh:
            fh.write("user data")

        g.seal(version="1")
        ok.append(g.hash_ok() and not os.path.exists(g.state))
        print("① 正常清单 → hash_ok，无 TAMPERED")

        # ② 篡改哈希：单信号不销毁
        with open(coref, "wb") as fh:
            fh.write(b"CORE-V2")
        sig = g.signals()
        ok.append(sig["hash"] and sum(sig.values()) < 2)
        print("② 篡改核心 → hash 信号，但单信号不触发")

        # ③ 两信号 → 销毁自己的缓存，不碰用户文件
        with open(os.path.join(tmp, "logic", ".core_cache", "k.bin"), "wb") as fh:
            fh.write(b"SECRET")
        os.environ["LD_PRELOAD"] = "x"
        try:
            try:
                g.enforce(force=True)
                ok.append(False)
            except CoreDisabled:
                ok.append(True)
        finally:
            os.environ.pop("LD_PRELOAD", None)
        ok.append(not os.path.exists(os.path.join(tmp, "logic", ".core_cache", "k.bin")))
        ok.append(not os.path.exists(coref))
        ok.append(os.path.exists(userf) and open(userf).read() == "user data")
        ok.append(os.path.exists(g.state))
        print("③ 2-of-3 → 销毁 core/ 产物；用户文件保留")

        # ④ dev 模式放行
        os.environ["JMG_CORE_DEV"] = "1"
        try:
            ok.append(g.enforce(force=True)["state"] == "dev")
        finally:
            os.environ.pop("JMG_CORE_DEV", None)
        print("④ dev 模式 → 直接放行")

        # ⑤ reset 需要 force
        try:
            g.reset()
            ok.append(False)
        except RuntimeError:
            ok.append(True)
        ok.append(g.reset(force=True) and not os.path.exists(g.state))
        print("⑤ reset 需 --force；清除 TAMPERED")

        # ⑥ 默认（非 release）不检查
        g2 = Guard(root=tmp)
        ok.append(g2.enforce()["state"] == "off")
        print("⑥ 非 release → 不检查、零联网")

        # ⑦ 没有清单 → 不误判
        for p in (g.manifest, g.secret):
            if os.path.exists(p):
                os.remove(p)
        ok.append(g.hash_ok())
        print("⑦ 未启用保护 → 不误判")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    n = sum(bool(x) for x in ok)
    print(f"\n== 判定汇总：{n}/{len(ok)} ==")
    print(f"PASS {n}/{len(ok)}" if n == len(ok) else "FAIL")
    return n == len(ok)


if __name__ == "__main__":
    cmd = (sys.argv[1] if len(sys.argv) > 1 else "status").strip()
    if cmd == "status":
        print(json.dumps(_DEFAULT.status(), ensure_ascii=False, indent=2))
    elif cmd == "verify":
        print("hash_ok:", _DEFAULT.hash_ok())
        print("signals:", _DEFAULT.signals())
    elif cmd == "seal":
        print(json.dumps(_DEFAULT.seal(version=os.environ.get("CORE_VERSION", "1")),
                         ensure_ascii=False, indent=2))
    elif cmd == "reset":
        print("reset:", _DEFAULT.reset(force="--force" in sys.argv))
    elif cmd == "enforce":
        print(_DEFAULT.enforce(force="--force" in sys.argv))
    elif cmd == "selftest":
        raise SystemExit(0 if _selftest() else 1)
    else:
        print("用法: core_guard.py [status|verify|seal|reset --force|enforce|selftest]")
