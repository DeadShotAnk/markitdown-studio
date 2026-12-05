"""Background QThread worker for non-blocking batch conversion."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from PySide6.QtCore import QThread, Signal

from .converter import ConversionOptions, ConversionResult, MarkItDownService


@dataclass(slots=True)
class QueueJob:
    """Single queued item passed to the background conversion worker."""

    row_id: str
    source: str
    root_dir: Optional[Path] = None


class BatchConversionWorker(QThread):
    """Converts a list of queued jobs sequentially on a worker thread."""

    item_started = Signal(str)
    item_finished = Signal(str, object)
    progress_changed = Signal(int, int)
    batch_finished = Signal(bool)

    def __init__(
        self,
        service: MarkItDownService,
        jobs: list[QueueJob],
        options: ConversionOptions,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self._service = service
        self._jobs = jobs
        self._options = options
        self._cancelled = False

    def request_cancel(self) -> None:
        """Signal the worker to stop before the next item."""
        self._cancelled = True

    def is_cancelled(self) -> bool:
        return self._cancelled

    def run(self) -> None:
        total = len(self._jobs)
        completed = 0
        self.progress_changed.emit(0, total)

        for job in self._jobs:
            if self._cancelled:
                break

            self.item_started.emit(job.row_id)
            result: ConversionResult = self._service.convert_item(
                job.source,
                root_dir=job.root_dir,
                options=self._options,
                cancel_check=self.is_cancelled,
            )
            self.item_finished.emit(job.row_id, result)
            completed += 1
            self.progress_changed.emit(completed, total)

        self.batch_finished.emit(self._cancelled)
