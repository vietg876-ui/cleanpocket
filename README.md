# CleanPocket - C盘清理助手

C 盘红了不知道删什么？CleanPocket 先帮你**看清楚**什么占了空间，再只清理**安全的**缓存和临时文件。

## 特点
- **先扫描, 不乱删**: 默认预览模式, 看清占用排行后才动手
- **安全白名单**: 只清理临时文件、浏览器缓存、崩溃转储等可自动重建的内容
- **系统目录黑名单**: System32、WinSxS、Program Files 等永远拒绝触碰
- **双重路径校验**: 删除前确认每个文件确实位于安全目录内
- **零依赖**: 只用 Python 标准库, 不联网, 不上传任何数据

## v2.0 新增
- 磁盘总览: 总容量 / 已用百分比 / 剩余空间
- HTML 可视化报告: 条形图排行, 浏览器打开就能看 (命令 `report`, 界面有导出按钮)
- 大文件搬家建议: 大视频、安装包、镜像文件会单独提示搬到其他盘 (只建议, 不自动动)
- 系统大文件提示: 休眠文件、Windows.old 等只给官方处理方法, 不自动删除
- 小白启动方式: 双击 .bat 就能运行; 附《使用说明.txt》和打包 exe 的脚本 `build_exe.bat`

## 使用

需要 Python 3.10+ (Pro 的 exe 版不需要)。

图形界面 (Windows 双击 .bat / 命令行均可):
```
python app.py
```

命令行:
```
python clean_c.py scan --path C:\        # 看占用排行
python clean_c.py safe-list              # 看可安全清理的位置和大小
python clean_c.py clean                  # 预览能释放多少 (不真删)
python clean_c.py clean --confirm        # 确认后真正清理
python clean_c.py clean --confirm --older-than-days 7   # 只清 7 天前的临时文件
```

## 免费版 vs Pro 版
- 免费版 (本仓库, MIT): 扫描、可视化排行、安全清理命令行
- Pro 版: 图形界面一键清理、定时自动清理提醒、大文件搬家建议 (移到其他盘)、专属更新

## 安全说明
本工具不会删除文档、照片、已安装程序。清理浏览器缓存后, 浏览器会自动重建缓存, 首次打开网页可能稍慢。重要文件请先备份。

## License
MIT - 见 LICENSE
