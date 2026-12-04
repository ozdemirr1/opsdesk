from opsdesk.jobs.app import create_celery
from opsdesk.jobs.config import JobSettings

app = create_celery(JobSettings())
