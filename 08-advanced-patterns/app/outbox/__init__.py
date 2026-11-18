"""Transactional outbox: durable integration events and the relay that drains them.

The business transaction writes its rows *and* an outbox row in one commit. A
separate relay publishes the row afterwards, so a broker outage can never leave
committed business data without the fact that describes it.
"""
