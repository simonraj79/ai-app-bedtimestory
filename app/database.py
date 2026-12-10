import os
import psycopg

DATABASE_URL = os.environ["DATABASE_URL"]


def get_conn():
    # prepare_threshold=None: production connects through Neon's pooler, which
    # hands each transaction to whichever server connection is free. A statement
    # psycopg prepared on one of them does not exist on the next, so never
    # prepare. Each request opens its own short connection anyway, so there was
    # nothing to gain from preparing.
    #
    # connect_timeout=10: Neon's free plan puts an idle database to sleep and
    # wakes it on the next connection. That usually takes well under a second,
    # but the first request after a quiet spell should wait, not fail.
    return psycopg.connect(DATABASE_URL, connect_timeout=10, prepare_threshold=None)
