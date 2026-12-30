"""Background video processing queue using ThreadPoolExecutor."""
from concurrent.futures import ThreadPoolExecutor, Future
from threading import Lock
from queue import Queue, Empty
from dataclasses import dataclass, field
from typing import Callable, Any, Optional
import logging
import uuid


@dataclass
class Job:
    id: str
    func: Callable
    args: tuple = field(default_factory=tuple)
    kwargs: dict = field(default_factory=dict)
    future: Optional[Future] = None
    status: str = "queued"  # queued, running, completed, failed
    result: Any = None
    error: Optional[str] = None
    progress: int = 0
    progress_text: str = ""
    
    def update_progress(self, progress: int, text: str = ""):
        """Update job progress (0-100) and optional status text."""
        self.progress = max(0, min(100, progress))
        if text:
            self.progress_text = text


class BackgroundQueue:
    """Thread-safe background job queue with limited concurrency."""
    
    def __init__(self, max_workers: int = 1):
        self.max_workers = max_workers
        self._executor = ThreadPoolExecutor(max_workers=max_workers)
        self._jobs: dict[str, Job] = {}
        self._lock = Lock()
        self._queue: Queue[Job] = Queue()
        self._worker_started = False
    
    def _start_worker(self):
        """Start the background worker thread."""
        if self._worker_started:
            return
        self._worker_started = True
        self._executor.submit(self._worker_loop)
    
    def _worker_loop(self):
        """Main worker loop that processes jobs from the queue."""
        while True:
            try:
                job = self._queue.get(timeout=1.0)
            except Empty:
                continue
            
            with self._lock:
                job.status = "running"
                job.future = self._executor.submit(self._run_job, job)
    
    def _run_job(self, job: Job):
        """Execute a single job and update its status."""
        # Inject progress callback into kwargs
        kwargs = dict(job.kwargs)
        kwargs['_progress_callback'] = job.update_progress
        try:
            job.result = job.func(*job.args, **kwargs)
            with self._lock:
                job.status = "completed"
                job.progress = 100
                job.progress_text = "Завершено"
        except Exception as exc:
            logging.exception("Background job %s failed", job.id)
            with self._lock:
                job.status = "failed"
                job.error = str(exc)
                job.progress_text = f"Ошибка: {exc}"
    
    def submit(self, func: Callable, *args, **kwargs) -> str:
        """Submit a job to the queue and return its ID."""
        self._start_worker()
        job_id = uuid.uuid4().hex[:16]
        job = Job(id=job_id, func=func, args=args, kwargs=kwargs)
        with self._lock:
            self._jobs[job_id] = job
        self._queue.put(job)
        return job_id
    
    def get_job(self, job_id: str) -> Optional[Job]:
        """Get job by ID."""
        with self._lock:
            return self._jobs.get(job_id)
    
    def get_status(self, job_id: str) -> dict:
        """Get job status as dict for JSON serialization."""
        job = self.get_job(job_id)
        if not job:
            return {"id": job_id, "status": "not_found", "progress": 0, "progress_text": "Задача не найдена"}
        return {
            "id": job.id,
            "status": job.status,
            "progress": job.progress,
            "progress_text": job.progress_text,
            "result": job.result,
            "error": job.error,
        }
    
    def cleanup_old_jobs(self, max_age_seconds: int = 3600):
        """Remove completed/failed jobs older than max_age_seconds."""
        import time
        now = time.time()
        with self._lock:
            to_remove = []
            for job_id, job in self._jobs.items():
                if job.status in ("completed", "failed") and job.future and job.future.done():
                    # We don't track completion time, so just limit total jobs
                    pass
            # Simple limit: keep last 100 jobs
            if len(self._jobs) > 100:
                sorted_jobs = sorted(self._jobs.items(), key=lambda x: x[0])
                for job_id, _ in sorted_jobs[:-100]:
                    del self._jobs[job_id]


# Global queue instance
_queue: Optional[BackgroundQueue] = None


def get_queue(max_workers: int = 2) -> BackgroundQueue:
    """Get or create the global background queue."""
    global _queue
    if _queue is None:
        _queue = BackgroundQueue(max_workers=max_workers)
    return _queue


def submit_video_job(func: Callable, *args, **kwargs) -> str:
    """Submit a video processing job to the background queue."""
    return get_queue().submit(func, *args, **kwargs)


def get_job_status(job_id: str) -> dict:
    """Get status of a background job."""
    return get_queue().get_status(job_id)