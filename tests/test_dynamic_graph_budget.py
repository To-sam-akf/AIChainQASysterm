from unittest.mock import Mock

import pytest

from aika.dynamic_graph_budget import GraphBudgetedCall, GraphCallLimits


def caller(provider):
    return GraphBudgetedCall(Mock(), 'task', 1, GraphCallLimits(model_identity='frozen',
        max_calls=2, max_input_characters=10000, max_output_tokens=100), provider)


def test_cached_physical_operation_does_not_call_provider():
    provider = Mock()
    call = caller(provider)
    call.reserve = Mock(return_value='cached')
    assert call([{'role':'user','content':'text'}], 'task:op') == 'cached'
    provider.assert_not_called()


def test_reservation_precedes_call_and_safe_usage_settlement():
    events = []
    call = caller(lambda *_: events.append('physical') or ('result', {'total_tokens': 9, 'secret': 'bad', 'prompt_tokens': True}))
    call.reserve = Mock(side_effect=lambda *_: events.append('reserve'))
    call.settle = Mock(side_effect=lambda *_: events.append('settle'))
    assert call([], 'task:op') == 'result'
    assert events == ['reserve','physical','settle']
    assert call.settle.call_args.args[-1] == {'total_tokens':9}


def test_unknown_consumption_is_not_refunded_or_retried():
    provider = Mock(side_effect=TimeoutError())
    call = caller(provider)
    call.reserve = Mock(return_value=None)
    call.mark_unknown = Mock()
    call.settle = Mock()
    with pytest.raises(TimeoutError): call([], 'task:op')
    provider.assert_called_once()
    call.mark_unknown.assert_called_once_with('task:op')
    call.settle.assert_not_called()


def test_window_preflight_rejects_before_reservation_or_provider_request():
    from aika.dynamic_graph_budget import GraphBudgetBlocked
    provider=Mock()
    call=GraphBudgetedCall(Mock(),'task',1,GraphCallLimits(model_identity='test',max_calls=1,
        max_input_characters=10000,max_output_tokens=100,context_window=200,context_margin=50),provider)
    call.reserve=Mock()
    with pytest.raises(GraphBudgetBlocked,match='context limit'):
        call([{'role':'user','content':'中文'*100}],'task:op')
    call.reserve.assert_not_called()
    provider.assert_not_called()
