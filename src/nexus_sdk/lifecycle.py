"""Lifecycle methods shared by static preflight and runtime inspection."""

BASE_METHODS = {'setup', 'run', 'teardown'}
TRANSACTION_METHODS = {'get_transaction', 'process_transaction', 'on_success',
                       'on_business_error', 'on_system_error'}
