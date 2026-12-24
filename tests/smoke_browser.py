"""用独立的 Edge 目录检查学习通首页和课程接口。"""
import sys

from diagnose_network import main


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
