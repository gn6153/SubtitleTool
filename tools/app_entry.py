"""PyInstaller 진입점."""
import multiprocessing

from subtitle_tool.__main__ import run

multiprocessing.freeze_support()  # 분석 프로세스가 창을 다시 띄우지 않게 한다
run()
