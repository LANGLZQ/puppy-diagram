#!/usr/bin/env python3
"""小狗软件入口：无参数开 GUI，带子命令走 CLI。"""
import sys
from diagramcore.cli import main as cli_main

if __name__ == "__main__":
    if len(sys.argv) > 1:
        sys.exit(cli_main(sys.argv[1:]))
    from diagramcore.gui import main as gui_main
    gui_main()
