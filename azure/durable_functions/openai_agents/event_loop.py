#  Copyright (c) Microsoft Corporation. All rights reserved.
#  Licensed under the MIT License.
import asyncio


def ensure_event_loop():
    """Ensure an event loop is available for sync execution context.

    This is necessary when calling Runner.run_sync from Azure Functions
    Durable orchestrators, which run in a synchronous context but need
    an event loop for internal async operations.
    """
    try:
        asyncio.get_running_loop()
        return
    except RuntimeError:
        pass

    try:
        loop = asyncio.get_event_loop()
        if not loop.is_closed() and not loop.is_running():
            # Reuse the current loop if it is safe to run synchronously.
            return
    except (RuntimeError, DeprecationWarning):
        # Without a current loop, get_event_loop() can raise RuntimeError
        # or a DeprecationWarning promoted to an exception by the caller.
        pass

    asyncio.set_event_loop(asyncio.new_event_loop())
