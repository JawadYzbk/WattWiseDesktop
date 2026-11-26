"""Run blocking server calls off the UI thread and hand results back by signal."""
from PyQt6.QtCore import QObject, QRunnable, QThreadPool, pyqtSignal


class _Signals(QObject):
    done = pyqtSignal(object)
    failed = pyqtSignal(str)


class _Job(QRunnable):
    def __init__(self, fn, args, kwargs):
        super().__init__()
        self.fn, self.args, self.kwargs = fn, args, kwargs
        self.signals = _Signals()

    def run(self):
        try:
            result = self.fn(*self.args, **self.kwargs)
        except Exception as e:  # reported to the UI, never raised on a worker thread
            self.signals.failed.emit(str(e) or e.__class__.__name__)
            return
        self.signals.done.emit(result)


_jobs = set()  # keep signal objects alive until delivered


def run_async(fn, *args, on_done=None, on_error=None, **kwargs):
    """fn(*args, **kwargs) on the thread pool; on_done(result) / on_error(msg) on the UI thread."""
    job = _Job(fn, args, kwargs)
    _jobs.add(job.signals)

    def finish(cb):
        def handler(value):
            _jobs.discard(job.signals)
            if cb:
                cb(value)
        return handler

    job.signals.done.connect(finish(on_done))
    job.signals.failed.connect(finish(on_error))
    QThreadPool.globalInstance().start(job)
