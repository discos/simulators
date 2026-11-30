import abc


def parser(func):
    """Decorator marking a `ListeningSystem` method as a valid protocol
    byte-parser endpoint."""
    setattr(func, '_is_parser', True)
    return func


class BaseSystem(metaclass=abc.ABCMeta):
    """`System` class from which every other `System` class is inherited.
    If a custom command that can be useful for every kind of simulator has to
    be implemented, this class is the right place."""

    def system_stop(self):
        """Sends back to the server the message `$server_shutdown%%%%%`
        ordering it to stop accepting requests, to close its socket and to shut
        down.

        :return: a message telling the server to proceed with its shutdown."""
        return '$server_shutdown%%%%%'

    @staticmethod
    def system_greet():
        """Override this method to define a greeting message to send to the
        clients as soon as they connect.

        :return: the greeting message to sent to connected clients."""
        return None


class ListeningSystem(BaseSystem):
    """Implements a server that waits for its client(s) to send a command, it
    can then answer back when required.

    Each listening endpoint configured for a `ListeningSystem` subclass points
    to a parser method on the `System` instance (decorated with `@parser`, or
    named `parse` by default). Every parser method must accept a single `byte`
    argument and return:

    - `False` when the given byte is not a valid header while expecting one;
    - `True` when a valid byte is accumulated or a command without reply
      completes;
    - `str` containing the response bytes when a command with reply completes;
    - raise `ValueError` on malformed frames or unknown commands."""

    @classmethod
    def get_parsers(cls):
        """Returns a dict `{method_name: unbound_method}` of all registered
        parser methods on this class (always including `parse`)."""
        parsers = {}
        for name in dir(cls):
            attr = getattr(cls, name, None)
            if callable(attr) and (
                getattr(attr, '_is_parser', False) or name == 'parse'
            ):
                parsers[name] = attr
        return parsers

    @classmethod
    def validate_parser(cls, parser_name):
        """Checks that `parser_name` is a registered parser method on this
        `ListeningSystem` subclass."""
        parsers = cls.get_parsers()
        if not parsers:
            raise TypeError(
                f'{cls.__name__} inherits from ListeningSystem but defines '
                'no @parser methods.'
            )
        if parser_name not in parsers:
            raise TypeError(
                f"'{parser_name}' is not a registered parser on "
                f"{cls.__name__}. Available parsers: {list(parsers.keys())}"
            )


class SendingSystem(BaseSystem):
    """Implements a server that periodically sends some information data
    regarding the status of the system to every connected client. The time
    period is the one defined as `sampling_time` variable, which defaults
    to 10ms and can be overridden. The class also accepts simulator-related
    custom commands, but no regular commands are accepted (they are ignored
    and immediately discarded)."""

    sampling_time = 0.01  # 10ms

    @abc.abstractmethod
    def subscribe(self, q):
        """Passes a queue object to the System instance in order for it to add
        it to its clients list. The System will therefore put any new status
        message into this queue, along with the queue of other clients, as soon
        as the status message is updated. Additional information here:
        https://github.com/discos/simulators/issues/175

        :param q: the queue object in which the System will put the last status
            message to be sent to the client.
        :type q: Queue"""

    @abc.abstractmethod
    def unsubscribe(self, q):
        """Passes a queue object to the System instance in order for it to be
        removed from the clients list. The System will therefore release the
        handle to the queue object in order for the garbage collector to
        destroy it when the client has finally disconnected. Additional
        information here:
        https://github.com/discos/simulators/issues/175

        :param q: the queue object that contains the last status message to
            send to the connected client.
        :type q: Queue"""


class MultiTypeSystem:
    """This class acts as a 'class factory', it means that given the
    attributes `systems`, creating an instance of `MultiTypeSystem` (or some
    other class that inherits from this one) will actually create an object of
    the required type defined in the `systems` dict."""

    def __new__(cls, **kwargs):
        sys_type = kwargs.pop('system_type', None)
        if sys_type not in cls.systems:
            raise ValueError(f'System type {sys_type} not found.')
        return cls.systems[sys_type].System(**kwargs)

    @classmethod
    def _resolve_system_cls(cls, **kwargs):
        sys_type = kwargs.get('system_type')
        if sys_type not in cls.systems:
            raise ValueError(f'System type {sys_type} not found.')
        return cls.systems[sys_type].System
