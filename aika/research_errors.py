"""Internal persistence categories. No new durable task states or wire enums."""


class PersistenceReadError(OSError):
    """A local authoritative record could not be read."""


class PersistenceWriteError(OSError):
    """A local write failed before a confirmed commit."""


class ResearchPersistenceError(RuntimeError):
    """A sticky execution failure, never an optional generation fallback."""

    def __init__(self, message='研究成果保存失败或校验失败，已停止后续执行', *, kind='validation'):
        super().__init__(message)
        self.kind = kind
        self.reason_code = 'checkpoint_invalid' if kind in {'read', 'validation'} else 'recovery_write_failed'


def persistence_error(error):
    """Preserve an uncertain commit even when an adapter wrapped its cause."""
    from aika.research_workspace import CommitUncertainError
    chain, seen = [], set()
    current = error
    while current is not None and id(current) not in seen:
        seen.add(id(current)); chain.append(current)
        current = current.__cause__ or (None if current.__suppress_context__ else current.__context__)
    if any(isinstance(exc, CommitUncertainError) for exc in chain):
        return ResearchPersistenceError('提交结果尚未确认，已停止后续执行', kind='commit_unknown')
    if isinstance(error, ResearchPersistenceError):
        return error
    if any(isinstance(exc, PersistenceReadError) for exc in chain):
        return ResearchPersistenceError(kind='read')
    if any(isinstance(exc, OSError) for exc in chain):
        return ResearchPersistenceError(kind='write')
    return ResearchPersistenceError(kind='validation')


def propagate_persistence_control(error, runtime=None):
    """Do not turn cancellation/local persistence failure into model fallback."""
    from aika.research_operations import ExecutionStopped
    from aika.research_workspace import CommitUncertainError, WorkspaceError
    if isinstance(error, ExecutionStopped):
        raise error
    if isinstance(error, (ResearchPersistenceError, PersistenceReadError, PersistenceWriteError,
                          CommitUncertainError, WorkspaceError)):
        if runtime is not None:
            failure = runtime.persistence_failed(error)
            if failure is error:
                raise error
            raise failure from error
        raise error


def persistence_boundary(method):
    """A local-only publication boundary cannot swallow a failed disk write."""
    from functools import wraps
    @wraps(method)
    def run(self, *args, **kwargs):
        from aika.research_operations import ExecutionStopped
        from aika.research_workspace import WorkspaceError
        try:
            return method(self, *args, **kwargs)
        except ExecutionStopped:
            raise
        except (OSError, WorkspaceError, ResearchPersistenceError) as error:
            failure = self.persistence_failed(error)
            if failure is error:
                raise
            raise failure from error
    return run
