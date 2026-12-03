"""
CleanPocket - C盘清理助手 (核心逻辑 + 命令行)

设计原则:
1. 默认只扫描, 不删除 (dry-run)。
2. 只有明确标记为 SAFE 的目录才允许清理, 且删除前会校验路径必须在安全目录内。
3. 系统关键目录 (System32, WinSxS, Program Files 等) 在黑名单中, 永远拒绝删除。
4. 无第三方依赖, 只用 Python 标准库, Windows / Linux / macOS 均可运行扫描。
"""
from __future__ import annotations

import argparse
import os
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

# 永远不允许碰的目录 (按名称片段匹配, 大小写不敏感)
BLOCKED_FRAGMENTS = [
    "system32", "winsxs", "system volume information",
    "program files", "program files (x86)", "boot", "recovery",
    "$winreagent",
]

def human_size(n: int) -> str:
    f = float(n)
    for unit in ["B", "KB", "MB", "GB", "TB"]:
        if f < 1024 or unit == "TB":
            return f"{f:.1f} {unit}" if unit != "B" else f"{int(f)} B"
        f /= 1024
    return f"{f:.1f} TB"

def is_blocked(path: Path) -> bool:
    low = str(path).lower()
    return any(frag in low for frag in BLOCKED_FRAGMENTS)

@dataclass
class SafeTarget:
    name: str
    path: Path
    description: str
    risk: str = "safe"  # safe = 可放心清理; caution = 建议确认

    def exists(self) -> bool:
        try:
            return self.path.exists()
        except OSError:
            return False

    def size_bytes(self) -> int:
        return scan_path(self.path).total_bytes if self.exists() else 0

def default_safe_targets() -> list[SafeTarget]:
    """Windows 常见安全清理位置; 在非 Windows 上自动跳过不存在的路径。"""
    env = os.environ
    candidates: list[tuple[str, str | None, str, str]] = [
        ("用户临时文件", env.get("TEMP"), "应用和系统留下的临时文件, 可放心清理", "safe"),
        ("Windows 临时文件", r"C:\Windows\Temp", "Windows 临时文件", "safe"),
        ("Windows 更新下载缓存", r"C:\Windows\SoftwareDistribution\Download",
         "更新已安装后残留的下载包", "caution"),
        ("缩略图/图标缓存所在目录", os.path.join(env.get("LOCALAPPDATA", ""), "Microsoft", "Windows", "Explorer")
         if env.get("LOCALAPPDATA") else None, "仅建议清理其中的缓存文件", "caution"),
        ("Chrome 缓存", os.path.join(env.get("LOCALAPPDATA", ""), "Google", "Chrome", "User Data", "Default", "Cache")
         if env.get("LOCALAPPDATA") else None, "浏览器缓存, 会自动重建", "safe"),
        ("Edge 缓存", os.path.join(env.get("LOCALAPPDATA", ""), "Microsoft", "Edge", "User Data", "Default", "Cache")
         if env.get("LOCALAPPDATA") else None, "浏览器缓存, 会自动重建", "safe"),
        ("崩溃转储", os.path.join(env.get("LOCALAPPDATA", ""), "CrashDumps")
         if env.get("LOCALAPPDATA") else None, "程序崩溃时留下的转储文件", "safe"),
    ]
    out = []
    for name, p, desc, risk in candidates:
        if p:
            out.append(SafeTarget(name=name, path=Path(p), description=desc, risk=risk))
    return out

@dataclass
class ScanResult:
    root: Path
    total_bytes: int = 0
    file_count: int = 0
    folder_sizes: dict[str, int] = field(default_factory=dict)
    largest_files: list[tuple[Path, int]] = field(default_factory=list)
    errors: int = 0

def scan_path(root: Path, top_files: int = 20) -> ScanResult:
    result = ScanResult(root=root)
    largest: list[tuple[Path, int]] = []
    for dirpath, dirnames, filenames in os.walk(root, topdown=True, onerror=lambda e: None):
        # 不深入黑名单目录
        dirnames[:] = [d for d in dirnames if not is_blocked(Path(dirpath) / d)]
        for fn in filenames:
            fp = Path(dirpath) / fn
            try:
                sz = fp.stat().st_size
            except OSError:
                result.errors += 1
                continue
            result.total_bytes += sz
            result.file_count += 1
            # 按顶层子目录汇总
            try:
                rel = fp.relative_to(root)
                top = rel.parts[0] if len(rel.parts) > 1 else "(根目录文件)"
            except ValueError:
                top = "(其他)"
            result.folder_sizes[top] = result.folder_sizes.get(top, 0) + sz
            largest.append((fp, sz))
    largest.sort(key=lambda x: x[1], reverse=True)
    result.largest_files = largest[:top_files]
    return result

def clean_target(target: SafeTarget, dry_run: bool = True,
                 older_than_days: int = 0) -> dict:
    """清理一个安全目标。dry_run=True 时只报告, 不真删。"""
    if is_blocked(target.path):
        return {"target": target.name, "status": "refused_blocked", "freed": 0, "files": 0}
    if not target.exists():
        return {"target": target.name, "status": "not_found", "freed": 0, "files": 0}
    cutoff = time.time() - older_than_days * 86400 if older_than_days > 0 else None
    freed = 0
    count = 0
    root_resolved = target.path.resolve()
    for dirpath, dirnames, filenames in os.walk(target.path, topdown=False):
        for fn in filenames:
            fp = Path(dirpath) / fn
            # 双重校验: 文件必须真的位于安全目标目录内
            try:
                if root_resolved not in fp.resolve().parents:
                    continue
                if cutoff and fp.stat().st_mtime > cutoff:
                    continue
                sz = fp.stat().st_size
            except OSError:
                continue
            if dry_run:
                freed += sz; count += 1
            else:
                try:
                    fp.unlink()
                    freed += sz; count += 1
                except OSError:
                    pass
    return {"target": target.name, "status": "dry_run" if dry_run else "cleaned",
            "freed": freed, "files": count}

MOVE_EXTS = {
    "视频": {".mp4", ".mkv", ".avi", ".mov", ".wmv"},
    "安装包": {".exe", ".msi", ".dmg"},
    "压缩包": {".zip", ".rar", ".7z", ".tar", ".gz"},
    "镜像/虚拟磁盘": {".iso", ".vhd", ".vhdx", ".vmdk"},
}

def disk_overview(path: Path) -> dict:
    import shutil
    try:
        total, used, free = shutil.disk_usage(str(path))
    except OSError:
        return {}
    return {"total": total, "used": used, "free": free,
            "used_pct": round(used / total * 100, 1) if total else 0}

def move_suggestions(result: ScanResult, min_bytes: int = 200 * 1024 * 1024) -> list[dict]:
    """对大文件给出'搬到其他盘'的建议 (只建议, 不自动移动/删除)。"""
    out = []
    for fp, sz in result.largest_files:
        if sz < min_bytes or is_blocked(fp):
            continue
        kind = "大文件"
        for name, exts in MOVE_EXTS.items():
            if fp.suffix.lower() in exts:
                kind = name
                break
        out.append({"path": str(fp), "size": sz, "kind": kind,
                    "advice": f"这类{kind}通常不需要放在 C 盘, 建议剪切到 D 盘/移动硬盘后, 在原位置留一个快捷方式。"})
    return out

def special_system_items(drive_root: Path) -> list[dict]:
    """只做信息提示的系统大文件: 不自动处理, 告诉用户正确的官方处理方式。"""
    items = []
    checks = [
        ("hiberfil.sys", "休眠文件", "不用休眠功能的话, 以管理员身份运行: powercfg /h off 可关闭并释放它。不要直接删除。"),
        ("pagefile.sys", "虚拟内存文件", "不建议手动处理; 如需调整在'高级系统设置-虚拟内存'里改。"),
        ("Windows.old", "旧系统备份", "确认不需要回退旧版本后, 用系统自带'磁盘清理-清理系统文件'删除, 不要直接右键删。"),
    ]
    for fname, label, advice in checks:
        p = drive_root / fname
        try:
            if p.exists():
                sz = p.stat().st_size if p.is_file() else scan_path(p).total_bytes
                items.append({"name": label, "path": str(p), "size": sz, "advice": advice})
        except OSError:
            pass
    return items

def export_report_html(result: ScanResult, out_path: Path) -> Path:
    ov = disk_overview(result.root)
    folders = sorted(result.folder_sizes.items(), key=lambda x: x[1], reverse=True)[:15]
    max_sz = folders[0][1] if folders else 1
    bars = "\n".join(
        f'<div style="margin:6px 0"><span style="display:inline-block;width:220px">{name}</span>'
        f'<span style="display:inline-block;height:14px;background:#4a90d9;width:{max(2, int(sz / max_sz * 320))}px"></span> {human_size(sz)}</div>'
        for name, sz in folders)
    files = "\n".join(f"<li>{human_size(sz)} - {fp}</li>" for fp, sz in result.largest_files[:15])
    moves = "\n".join(f"<li>[{m['kind']}] {human_size(m['size'])} - {m['path']}<br><small>{m['advice']}</small></li>"
                      for m in move_suggestions(result, min_bytes=50 * 1024 * 1024)) or "<li>没有发现特别大的可搬家文件</li>"
    overview = (f"<p>磁盘总容量 {human_size(ov['total'])}, 已用 {human_size(ov['used'])} ({ov['used_pct']}%), "
                f"剩余 {human_size(ov['free'])}</p>") if ov else ""
    html = f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<title>CleanPocket 扫描报告</title><body style="font-family:sans-serif;max-width:860px;margin:24px auto;padding:0 16px">
<h1>CleanPocket 扫描报告</h1><p>扫描位置: {result.root}</p>{overview}
<p>扫描到总大小: {human_size(result.total_bytes)}, 文件数: {result.file_count}</p>
<h2>占用最大的子文件夹</h2>{bars}
<h2>最大的文件</h2><ol>{files}</ol>
<h2>大文件搬家建议 (只建议, 不自动处理)</h2><ul>{moves}</ul>
<p style="color:#888">由 CleanPocket 生成。本报告不含任何上传, 只保存在本地。</p></body></html>"""
    out_path.write_text(html, encoding="utf-8")
    return out_path

def print_scan(result: ScanResult) -> None:
    print(f"\n扫描: {result.root}")
    print(f"总大小: {human_size(result.total_bytes)}  文件数: {result.file_count}  读取失败: {result.errors}")
    print("\n占用最大的子文件夹:")
    for name, sz in sorted(result.folder_sizes.items(), key=lambda x: x[1], reverse=True)[:15]:
        print(f"  {human_size(sz):>10}  {name}")
    print("\n最大的文件:")
    for fp, sz in result.largest_files[:10]:
        print(f"  {human_size(sz):>10}  {fp}")

def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="CleanPocket - C盘清理助手")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_scan = sub.add_parser("scan", help="扫描一个目录 (默认 C:\\\)")
    p_scan.add_argument("--path", default="C:\\" if sys.platform.startswith("win") else ".")

    p_safe = sub.add_parser("safe-list", help="列出可安全清理的位置及大小")

    p_report = sub.add_parser("report", help="扫描并生成 HTML 可视化报告")
    p_report.add_argument("--path", default="C:\\" if sys.platform.startswith("win") else ".")
    p_report.add_argument("--out", default="cleanpocket-report.html")

    p_clean = sub.add_parser("clean", help="清理安全位置 (默认只预览, 加 --confirm 才真删)")
    p_clean.add_argument("--confirm", action="store_true", help="真正执行删除")
    p_clean.add_argument("--older-than-days", type=int, default=0, help="只清理多少天以前的文件")

    args = ap.parse_args(argv)

    if args.cmd == "report":
        r = scan_path(Path(args.path))
        print_scan(r)
        out = export_report_html(r, Path(args.out))
        print(f"\n报告已生成: {out.resolve()}")
        for it in special_system_items(Path(args.path)):
            print(f"[提示] {it['name']} {human_size(it['size'])}: {it['advice']}")
    elif args.cmd == "scan":
        r = scan_path(Path(args.path))
        print_scan(r)
        ov = disk_overview(Path(args.path))
        if ov:
            print(f"\n磁盘: 总 {human_size(ov['total'])}, 已用 {ov['used_pct']}%, 剩余 {human_size(ov['free'])}")
        for m in move_suggestions(r, min_bytes=50 * 1024 * 1024):
            print(f"[搬家建议] [{m['kind']}] {human_size(m['size'])} {m['path']}")
    elif args.cmd == "safe-list":
        for t in default_safe_targets():
            mark = human_size(t.size_bytes()) if t.exists() else "不存在/不适用"
            print(f"[{t.risk}] {t.name}: {t.path} -> {mark}\n        {t.description}")
    elif args.cmd == "clean":
        total = 0
        for t in default_safe_targets():
            if not t.exists():
                continue
            r = clean_target(t, dry_run=not args.confirm, older_than_days=args.older_than_days)
            total += r["freed"]
            print(f"{r['target']}: {r['status']}, {r['files']} 个文件, {human_size(r['freed'])}")
        print(f"\n{'将可释放' if not args.confirm else '已释放'}: {human_size(total)}")
        if not args.confirm:
            print("这是预览模式, 没有删除任何文件。确认无误后加 --confirm 再运行。")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
