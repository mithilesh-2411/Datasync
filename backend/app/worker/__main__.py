"""Worker process entrypoint: ``python -m app.worker``."""

from __future__ import annotations

from app.core.config import get_settings
from app.core.logging import configure_logging
from app.db.session import get_session_factory
from app.worker.runner import WorkerRunner


def main() -> int:
    settings = get_settings()
    configure_logging(settings.python_log_level)
    runner = WorkerRunner(get_session_factory(), settings)
    runner.install_signal_handlers()
    runner.run_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
