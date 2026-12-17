import argparse
from dataclasses import asdict
import json
from pathlib import Path

from PySide6.QtCore import QTimer

from prism_rgb.ui import Window, create_application


def main():
    parser = argparse.ArgumentParser(description="Prism RGB")
    parser.add_argument("--smoke-test", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    app = create_application()
    window = Window()
    if args.smoke_test:
        def record(detection):
            try:
                preview = window.preview.grab()
                args.smoke_test.write_text(
                    json.dumps({"device": asdict(detection), "preview_rendered": not preview.isNull()}),
                    encoding="utf-8",
                )
            except OSError:
                app.exit(2)
                return
            app.exit(int(preview.isNull() or detection.state == "error"))

        window.detection_changed.connect(record)
        QTimer.singleShot(10000, lambda: app.exit(3))
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
