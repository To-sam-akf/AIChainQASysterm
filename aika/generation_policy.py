"""One failure policy for answer generation; never retries or invents evidence."""
import re
from aika.research_protocol import safe_json


def safe_error(value):
    value = safe_json(value)
    if isinstance(value, str):
        value = re.sub(r"(?i)(authorization\s*[:=]\s*)(?:basic|bearer)\s+[^\s;]+", r"\1[已脱敏]", value)
        value = re.sub(r"(?i)([?&](?:token|api_key|key|access_token|password|secret)=)[^&\s;]+", r"\1[已脱敏]", value)
        return value
    if isinstance(value, list):
        return [safe_error(v) for v in value]
    if isinstance(value, dict):
        return {k: safe_error(v) for k,v in value.items()}
    return value



class GenerationFailure(RuntimeError):
    reason_code = 'generation_failed'

    def __init__(self, kind, *, error=None, answer='', diagnostics=None):
        self.kind = kind
        self.partial_result = {'answer': answer, 'diagnostics': {
            'generation_failure': safe_error({'kind': kind, 'error_type': type(error).__name__ if error else None,
                'error': str(error) if error else None}),
            'answer_generation': safe_error(diagnostics or [])}}
        super().__init__('回答生成中断，已保留半稿和证据' if kind == 'stream_interrupted' else '回答生成失败，已保留检索证据')


def fail_generation(kind, *, error=None, answer='', diagnostics=None):
    # Control failures must retain their original lifecycle and budget semantics.
    if error is not None:
        from aika.research_errors import propagate_persistence_control
        propagate_persistence_control(error)
        from aika.research_operations import OperationBlocked
        from aika.research_runtime import ResearchPersistenceError
        from aika.research_errors import PersistenceReadError, PersistenceWriteError
        from aika.research_workspace import CommitUncertainError, WorkspaceError
        from aika.research_context import ContextBudgetExhausted
        from aika.task_lifecycle import require_execution_active
        require_execution_active()
        if isinstance(error, (OperationBlocked, ResearchPersistenceError, ContextBudgetExhausted,
                              PersistenceReadError, PersistenceWriteError, CommitUncertainError, WorkspaceError)):
            raise error
    raise GenerationFailure(kind, error=error, answer=answer, diagnostics=diagnostics) from error
