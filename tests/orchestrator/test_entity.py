from azure.durable_functions.models.ReplaySchema import ReplaySchema
from .orchestrator_test_utils import (
    assert_entity_state_equals,
    assert_orchestration_state_equals,
    assert_results_are_equal,
    assert_valid_entity_schema,
    assert_valid_schema,
    get_entity_state_result,
    get_orchestration_state_result
)
from tests.test_utils.ContextBuilder import ContextBuilder
from tests.test_utils.EntityContextBuilder import EntityContextBuilder
from azure.durable_functions.models.OrchestratorState import OrchestratorState
from azure.durable_functions.models.entities.EntityState import EntityState, OperationResult
from azure.durable_functions.models.actions.CallEntityAction \
    import CallEntityAction
from azure.durable_functions.models.actions.SignalEntityAction \
    import SignalEntityAction
from tests.test_utils.testClasses import SerializableClass
import azure.durable_functions as df
from typing import Any, Dict, List
import json
import azure.functions as func

app = df.DFApp(http_auth_level=func.AuthLevel.ANONYMOUS)


def generator_function_call_entity(context):
    outputs = []
    entityId = df.EntityId("Counter", "myCounter")
    x = yield context.call_entity(entityId, "add", 3)
    
    outputs.append(x)
    return outputs

def generator_function_catch_entity_exception(context):
    entityId = df.EntityId("Counter", "myCounter")
    try:
        yield context.call_entity(entityId, "add", 3)
        return "No exception thrown"
    except:
        return "Exception thrown"

def generator_function_signal_entity(context):
    outputs = []
    entityId = df.EntityId("Counter", "myCounter")
    context.signal_entity(entityId, "add", 3)
    x = yield context.call_entity(entityId, "get")
    
    outputs.append(x)
    return outputs

def counter_entity_function(context):
    """A Counter Durable Entity.

    A simple example of a Durable Entity that implements
    a simple counter.
    """

    current_value = context.get_state(lambda: 0)
    operation = context.operation_name
    if operation == "add":
        amount = context.get_input()
        current_value += amount
    elif operation == "reset":
        current_value = 0
    elif operation == "get":
        pass

    result = f"The state is now: {current_value}"
    context.set_state(current_value)
    context.set_result(result)

@app.entity_trigger(context_name="context")
def counter_entity_function_with_pystein(context):
    """A Counter Durable Entity.

    A simple example of a Durable Entity that implements
    a simple counter.
    """

    current_value = context.get_state(lambda: 0)
    operation = context.operation_name
    if operation == "add":
        amount = context.get_input()
        current_value += amount
    elif operation == "reset":
        current_value = 0
    elif operation == "get":
        pass

    result = f"The state is now: {current_value}"
    context.set_state(current_value)
    context.set_result(result)

def counter_entity_function_raises_exception(context):
    raise Exception("boom!")

@app.entity_trigger(context_name="context")
def counter_entity_function_raises_exception_with_pystein(context):
    raise Exception("boom!")

def set_then_get_entity(context):
    """Entity that sets state (without first reading it) in one operation and
    reads it in a later operation. Used to exercise set-then-get across a
    batch when the entity already has persisted state.
    """
    operation = context.operation_name
    if operation == "set":
        context.set_state(10)
        context.set_result("set")
    elif operation == "get":
        context.set_result(context.get_state(lambda: 0))

def get_or_delete_entity(context):
    """Entity where only the "get" operation sets a result."""
    if context.operation_name == "get":
        context.set_result(context.get_state())
    elif context.operation_name == "delete":
        context.destruct_on_exit()

def noop_entity(context):
    """Entity operation that never reads or writes state. Used to verify that
    pre-existing persisted state is passed through verbatim (and not
    re-encoded) when a batch never touches state.
    """
    context.set_result("noop")

def test_entity_raises_exception():
    # Create input batch
    batch = []
    add_to_batch(batch, name="get")
    context_builder = EntityContextBuilder(batch=batch)

    # Run the entity, get observed result
    result = get_entity_state_result(
        context_builder,
        counter_entity_function_raises_exception,
        )

    # Construct expected result
    expected_state = entity_base_expected_state()
    apply_operation(expected_state, result="boom!", state=None, is_error=True)
    expected = expected_state.to_json()

    # Ensure expectation matches observed behavior
    assert_valid_entity_schema(result)
    assert_entity_state_equals(expected, result)

def test_entity_raises_exception_with_pystein():
    # Create input batch
    batch = []
    add_to_batch(batch, name="get")
    context_builder = EntityContextBuilder(batch=batch)

    # Run the entity, get observed result
    result = get_entity_state_result(
        context_builder,
        counter_entity_function_raises_exception_with_pystein,
        uses_pystein=True
        )

    # Construct expected result
    expected_state = entity_base_expected_state()
    apply_operation(expected_state, result="boom!", state=None, is_error=True)
    expected = expected_state.to_json()

    # Ensure expectation matches observed behavior
    assert_valid_entity_schema(result)
    assert_entity_state_equals(expected, result)

def test_entity_signal_then_call():
    """Tests that a simple counter entity outputs the correct value
    after a sequence of operations. Mostly just a sanity check.
    """

    # Create input batch
    batch = []
    add_to_batch(batch, name="add", input_=3)
    add_to_batch(batch, name="get")
    context_builder = EntityContextBuilder(batch=batch)

    # Run the entity, get observed result
    result = get_entity_state_result(
        context_builder,
        counter_entity_function,
        )

    # Construct expected result
    expected_state = entity_base_expected_state()
    apply_operation(expected_state, result="The state is now: 3", state=3)
    expected = expected_state.to_json()

    # Ensure expectation matches observed behavior
    assert_valid_entity_schema(result)
    assert_entity_state_equals(expected, result)

def test_entity_set_then_get_with_preexisting_raw_state():
    """Regression test: an entity that already has persisted state must be
    able to set_state in one operation and get_state in a later operation
    within the same batch.

    ``from_json`` keeps the persisted state in its raw (undecoded) form and
    marks it as raw so the first ``get_state`` can decode it lazily with a
    user-supplied ``expected_type``. ``set_state`` replaces that raw value
    with a live Python value, so it must clear the raw flag -- otherwise a
    later ``get_state`` would try to re-decode an already-live value and the
    operation would fail.
    """
    # Pre-existing persisted state (single-encoded JSON string) is what makes
    # from_json mark the loaded state as raw.
    batch = []
    add_to_batch(batch, name="set")
    add_to_batch(batch, name="get")
    context_builder = EntityContextBuilder(batch=batch, state=json.dumps(5))

    # Run the entity, get observed result
    result = get_entity_state_result(
        context_builder,
        set_then_get_entity,
        )

    # Both operations should succeed; the "get" must observe the value set by
    # the earlier "set" (10), not crash trying to re-decode it.
    expected_state = entity_base_expected_state()
    apply_operation(expected_state, result="set", state=10)
    apply_operation(expected_state, result=10, state=10)
    expected = expected_state.to_json()

    assert_entity_state_equals(expected, result)

def test_entity_untouched_raw_state_is_not_double_encoded():
    """Regression test: when a batch never calls get_state/set_state, the
    persisted state must be written back exactly as it was received.

    ``from_json`` keeps the persisted state in its raw (single-encoded JSON)
    form and only decodes it lazily inside ``get_state``. If an operation
    never touches the state, end-of-batch serialization must pass that raw
    string through verbatim -- re-encoding it via ``df_dumps`` would
    double-encode it and corrupt the stored value.
    """
    batch = []
    add_to_batch(batch, name="noop")
    # Pre-existing persisted state: a single-encoded JSON payload.
    raw_state = json.dumps({"count": 5})
    context_builder = EntityContextBuilder(batch=batch, state=raw_state)

    result = get_entity_state_result(context_builder, noop_entity)

    # The stored state must be byte-for-byte the same single-encoded payload...
    assert result["entityState"] == raw_state
    # ...and must still round-trip back to the original value.
    assert json.loads(result["entityState"]) == {"count": 5}

def test_entity_result_does_not_leak_into_later_operations():
    """An operation that sets no result must not return the result of an
    earlier operation in the same batch.
    """
    batch = []
    add_to_batch(batch, name="get")
    add_to_batch(batch, name="delete")
    context_builder = EntityContextBuilder(batch=batch, state=json.dumps(5))

    result = get_entity_state_result(context_builder, get_or_delete_entity)

    assert [json.loads(r["result"]) for r in result["results"]] == [5, None]

def test_entity_signal_then_call_with_pystein():
    """Tests that a simple counter entity outputs the correct value
    after a sequence of operations. Mostly just a sanity check.
    """

    # Create input batch
    batch = []
    add_to_batch(batch, name="add", input_=3)
    add_to_batch(batch, name="get")
    context_builder = EntityContextBuilder(batch=batch)

    # Run the entity, get observed result
    result = get_entity_state_result(
        context_builder,
        counter_entity_function_with_pystein,
        uses_pystein=True
        )

    # Construct expected result
    expected_state = entity_base_expected_state()
    apply_operation(expected_state, result="The state is now: 3", state=3)
    expected = expected_state.to_json()

    # Ensure expectation matches observed behavior
    assert_valid_entity_schema(result)
    assert_entity_state_equals(expected, result)

def apply_operation(entity_state: EntityState, result: Any, state: Any, is_error: bool = False):
    """Apply the effects of an operation to the expected entity state object

    Parameters
    ----------
    entity_state: EntityState
        The expected entity state object
    result: Any
        The result of the latest operation
    state: Any
        The state right after the latest operation
    is_error: bool
        Whether or not the operation resulted in an exception. Defaults to False
    """
    entity_state.state = state

    # We cannot control duration, so default it to zero and avoid checking for it
    # in later asserts
    duration = 0
    start_time = 0
    operation_result = OperationResult(
        is_error=is_error,
        duration=duration,
        execution_start_time_ms=start_time,
        result=result
    )
    entity_state._results.append(operation_result)

def add_to_batch(batch: List[Dict[str, Any]], name: str, input_: Any=None):
    """Add new work item to the batch of entity operations.

    Parameters
    ----------
    batch: List[Dict[str, Any]]
        Current list of json-serialized entity work items
    name: str
        Name of the entity operation to be performed
    input_: Optional[Any]:
        Input to the operation. Defaults to None.

    Returns
    --------
    List[Dict[str, str]]:
        Batch of json-serialized entity work items
    """
    # It is key to serialize the input twice, as this is
    # the extension behavior
    packet = {
        "name": name,
        "input": json.dumps(json.dumps(input_))
    }
    batch.append(packet)
    return batch


def entity_base_expected_state() -> EntityState:
    """Get a base entity state.

    Returns
    -------
    EntityState:
        An EntityState with no results, no signals, a None state, and entity_exists set to True.
    """
    return EntityState(results=[], signals=[], entity_exists=True, state=None)

def add_call_entity_action_for_entity(state: OrchestratorState, id_: df.EntityId, op: str, input_: Any):
    action = CallEntityAction(entity_id=id_, operation=op, input_=input_)
    state.actions.append([action])


def base_expected_state(output=None, replay_schema: ReplaySchema = ReplaySchema.V1) -> OrchestratorState:
    return OrchestratorState(is_done=False, actions=[], output=output, replay_schema=replay_schema.value)

def add_call_entity_action(state: OrchestratorState, id_: df.EntityId, op: str, input_: Any):
    action = CallEntityAction(entity_id=id_, operation=op, input_=input_)
    state.actions.append([action])

def add_signal_entity_action(state: OrchestratorState, id_: df.EntityId, op: str, input_: Any):
    action = SignalEntityAction(entity_id=id_, operation=op, input_=input_)
    state.actions.append([action])

def add_call_entity_completed_events(
        context_builder: ContextBuilder, op: str, instance_id=str, input_=None, event_id=0, is_error=False, literal_input=False):
    context_builder.add_event_sent_event(instance_id, event_id)
    context_builder.add_orchestrator_completed_event()
    context_builder.add_orchestrator_started_event()
    context_builder.add_event_raised_event(name="0000", id_=0, input_=input_, is_entity=True, is_error=is_error, literal_input=literal_input)

def test_call_entity_sent():
    context_builder = ContextBuilder('test_simple_function')

    entityId = df.EntityId("Counter", "myCounter")
    result = get_orchestration_state_result(
        context_builder, generator_function_call_entity)

    expected_state = base_expected_state()
    add_call_entity_action(expected_state, entityId, "add", 3)
    expected = expected_state.to_json()

    assert_valid_schema(result)
    assert_orchestration_state_equals(expected, result)
    
def test_signal_entity_sent():
    context_builder = ContextBuilder('test_simple_function')

    entityId = df.EntityId("Counter", "myCounter")
    result = get_orchestration_state_result(
        context_builder, generator_function_signal_entity)

    expected_state = base_expected_state()
    add_signal_entity_action(expected_state, entityId, "add", 3)
    add_call_entity_action(expected_state, entityId, "get", None)
    expected = expected_state.to_json()

    assert_valid_schema(result)
    assert_orchestration_state_equals(expected, result)

def test_signal_entity_sent_and_response_received():
    entityId = df.EntityId("Counter", "myCounter")
    context_builder = ContextBuilder('test_simple_function')
    add_call_entity_completed_events(context_builder, "get", df.EntityId.get_scheduler_id(entityId), 3, 1)


    result = get_orchestration_state_result(
        context_builder, generator_function_signal_entity)

    expected_state = base_expected_state([3])
    add_signal_entity_action(expected_state, entityId, "add", 3)
    add_call_entity_action(expected_state, entityId, "get", None)
    expected_state._is_done = True
    expected = expected_state.to_json()

    assert_valid_schema(result)
    assert_orchestration_state_equals(expected, result)


def test_call_entity_raised():
    entityId = df.EntityId("Counter", "myCounter")
    context_builder = ContextBuilder('test_simple_function')
    add_call_entity_completed_events(context_builder, "add", df.EntityId.get_scheduler_id(entityId), 3, 0)

    result = get_orchestration_state_result(
        context_builder, generator_function_call_entity)

    expected_state = base_expected_state(
        [3]
    )

    add_call_entity_action(expected_state, entityId, "add", 3)
    expected_state._is_done = True
    expected = expected_state.to_json()

    assert_valid_schema(result)

    assert_orchestration_state_equals(expected, result)

def test_call_entity_catch_exception():
    entityId = df.EntityId("Counter", "myCounter")
    context_builder = ContextBuilder('catch exceptions')
    add_call_entity_completed_events(
        context_builder,
        "add",
        df.EntityId.get_scheduler_id(entityId),
        input_="I am an error!",
        event_id=0,
        is_error=True
    )

    result = get_orchestration_state_result(
        context_builder, generator_function_catch_entity_exception)

    expected_state = base_expected_state(
        "Exception thrown"
    )

    add_call_entity_action(expected_state, entityId, "add", 3)
    expected_state._is_done = True
    expected = expected_state.to_json()

    assert_orchestration_state_equals(expected, result)

def test_timeout_entity_catch_exception():
    entityId = df.EntityId("Counter", "myCounter")
    context_builder = ContextBuilder('catch timeout exceptions')
    add_call_entity_completed_events(
        context_builder,
        "add",
        df.EntityId.get_scheduler_id(entityId),
        input_="Timeout value of 00:02:00 was exceeded by function: Functions.SlowEntity.",
        event_id=0,
        is_error=False,
        literal_input=True
    )

    result = get_orchestration_state_result(
        context_builder, generator_function_catch_entity_exception)

    expected_state = base_expected_state(
        "Exception thrown"
    )

    add_call_entity_action(expected_state, entityId, "add", 3)
    expected_state._is_done = True
    expected = expected_state.to_json()

    assert_orchestration_state_equals(expected, result)