import sys

from subtitle_tool.ui.app import create, main


def run() -> None:
    if "--check" in sys.argv:  # 배포본이 화면까지 뜨는지 확인한다
        app = create()
        app.root.update()
        app.root.destroy()
        return
    main()


if __name__ == "__main__":
    run()
