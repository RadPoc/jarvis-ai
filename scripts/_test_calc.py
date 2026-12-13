from actions.apps import OpenAppAction, _process_is_running

action = OpenAppAction()
result = action.execute('calculator')
print(f'success={result.success}')
print(f'message={repr(result.message)}')
print(f'error={repr(result.error)}')

running = _process_is_running('CalculatorApp')
print(f'CalculatorApp running after: {running}')
