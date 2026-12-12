"""Small durable generation fixtures, no models or external services."""
from aika.research_state import Operation


def replace_generation(store, cid, state, generation):
    operation = Operation(operation_id=generation, operation_key=generation,
        attempt_id=state.attempt_id, kind='artifact', status='prepared',
        input_hash='a' * 64, owner_id='a', node='generate_answer')
    return store.merge_research_transition(cid, state.task_id, attempt_id=state.attempt_id,
        updates={'operation_additions': [operation]}, events=[{'type': 'draft_replaced',
            'attempt_id': state.attempt_id, 'generation_id': generation}])
