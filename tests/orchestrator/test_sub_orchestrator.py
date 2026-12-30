from unittest.mock import patch

from azure.durable_functions.models.ReplaySchema import ReplaySchema
from .orchestrator_test_utils \
    import assert_orchestration_state_equals, get_orchestration_state_result, assert_valid_schema
from tests.test_utils.ContextBuilder import ContextBuilder
from azure.durable_functions.models.OrchestratorState import OrchestratorState
from azure.durable_functions.models.actions.CallSubOrchestratorAction \
    import CallSubOrchestratorAction
import azure.durable_functions as df
import azure.functions as func

app = df.DFApp(http_auth_level=func.AuthLevel.ANONYMOUS)

def generator_function(context):
    outputs = []
    task1 = yield context.call_sub_orchestrator("HelloSubOrchestrator", "Tokyo")
    task2 = yield context.call_sub_orchestrator("HelloSubOrchestrator", "Seattle")
    task3 = yield context.call_sub_orchestrator("HelloSubOrchestrator", "London")

    outputs.append(task1)
    outputs.append(task2)
    outputs.append(task3)

    return outputs

def generator_function_call_by_function_name(context):
    outputs = []
    task1 = yield context.call_sub_orchestrator(HelloSubOrchestrator, "Tokyo")
    task2 = yield context.call_sub_orchestrator(HelloSubOrchestrator, "Seattle")
    task3 = yield context.call_sub_orchestrator(HelloSubOrchestrator, "London")

    outputs.append(task1)
    outputs.append(task2)
    outputs.append(task3)

    return outputs

@app.orchestration_trigger(context_name="context")
def HelloSubOrchestrator(context):
    return "Hello" + context

def base_expected_state(output=None, replay_schema: ReplaySchema = ReplaySchema.V1) -> OrchestratorState:
    return OrchestratorState(is_done=False, actions=[], output=output, replay_schema=replay_schema.value)


def add_hello_suborch_action(state: OrchestratorState, input_: str):
    action = CallSubOrchestratorAction(function_name='HelloSubOrchestrator', _input=input_)
    state.actions.append([action])


def add_hello_suborch_completed_events(
        context_builder: ContextBuilder, id_: int, result: str | None):
    context_builder.add_sub_orchestrator_started_event(name="HelloSubOrchestrator", id_=id_,input_="")
    context_builder.add_orchestrator_completed_event()
    context_builder.add_orchestrator_started_event()
    context_builder.add_sub_orchestrator_completed_event(result=result, id_=id_)

def test_tokyo_and_seattle_and_london_state():
    context_builder = ContextBuilder('test_simple_function')
    add_hello_suborch_completed_events(context_builder, 0, "\"Hello Tokyo!\"")
    add_hello_suborch_completed_events(context_builder, 1, "\"Hello Seattle!\"")
    add_hello_suborch_completed_events(context_builder, 2, "\"Hello London!\"")

    result = get_orchestration_state_result(
        context_builder, generator_function)

    expected_state = base_expected_state(
        ['Hello Tokyo!', 'Hello Seattle!', 'Hello London!'])
    add_hello_suborch_action(expected_state, 'Tokyo')
    add_hello_suborch_action(expected_state, 'Seattle')
    add_hello_suborch_action(expected_state, 'London')
    expected_state._is_done = True
    expected = expected_state.to_json()

    assert_valid_schema(result)
    assert_orchestration_state_equals(expected, result)

def test_call_suborchestrator_by_name():
    context_builder = ContextBuilder('test_call_suborchestrator_by_name')
    add_hello_suborch_completed_events(context_builder, 0, "\"Hello Tokyo!\"")
    add_hello_suborch_completed_events(context_builder, 1, "\"Hello Seattle!\"")
    add_hello_suborch_completed_events(context_builder, 2, "\"Hello London!\"")

    result = get_orchestration_state_result(
        context_builder, generator_function_call_by_function_name)

    expected_state = base_expected_state(
        ['Hello Tokyo!', 'Hello Seattle!', 'Hello London!'])
    add_hello_suborch_action(expected_state, 'Tokyo')
    add_hello_suborch_action(expected_state, 'Seattle')
    add_hello_suborch_action(expected_state, 'London')
    expected_state._is_done = True
    expected = expected_state.to_json()

    assert_valid_schema(result)
    assert_orchestration_state_equals(expected, result)


def test_sub_orchestrator_with_none_result():
    def parent(context):
        value = yield context.call_sub_orchestrator("HelloSubOrchestrator", "Tokyo")
        return [value]

    builder = ContextBuilder('test_sub_orchestrator_with_none_result')
    add_hello_suborch_completed_events(builder, 0, None)

    with patch("azure.durable_functions.models.TaskOrchestrationExecutor.df_loads") as loads:
        result = get_orchestration_state_result(builder, parent)

    loads.assert_not_called()
    expected = base_expected_state([None])
    add_hello_suborch_action(expected, 'Tokyo')
    expected._is_done = True
    assert_valid_schema(result)
    assert_orchestration_state_equals(expected.to_json(), result)


def test_orchestrator_without_explicit_return():
    def parent(context):
        yield context.call_sub_orchestrator("HelloSubOrchestrator", "Tokyo")

    builder = ContextBuilder('test_orchestrator_without_explicit_return')
    add_hello_suborch_completed_events(builder, 0, '"Hello Tokyo!"')

    result = get_orchestration_state_result(builder, parent)

    expected = base_expected_state()
    add_hello_suborch_action(expected, 'Tokyo')
    expected._is_done = True
    assert_valid_schema(result)
    assert "output" not in result
    assert_orchestration_state_equals(expected.to_json(), result)
