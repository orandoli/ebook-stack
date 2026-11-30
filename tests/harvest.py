"""兼容入口：真正的采集器在 zweb/harvest.py。

保留这个文件是因为 Windows 计划任务和 README 里可能有旧路径引用。
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "zweb"))

import harvest as _h  # noqa: E402

if __name__ == "__main__":
    sys.exit(_h.main())
