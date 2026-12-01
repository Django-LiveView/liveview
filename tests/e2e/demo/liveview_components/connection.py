from liveview import liveview_handler


@liveview_handler("drop_connection")
def drop_connection(consumer, content):
    """Close the socket from the server with an abnormal code, like a crash."""
    consumer.close(code=4001)
