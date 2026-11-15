"""The hexagon boundary.

``driving`` contains the input ports an adapter may call.
``driven`` contains the output ports the core calls out through.

Both sides are plain ``typing.Protocol`` definitions owned by the core, so the
core never imports an adapter and adapters never import each other.
"""
