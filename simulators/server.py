import os
import types
import socket
import logging
import importlib
import time
import threading
import multiprocessing as mp
from queue import Queue, Empty
from socketserver import (
    ThreadingTCPServer, ThreadingUDPServer, BaseRequestHandler
)
from simulators.common import ListeningSystem, SendingSystem


logging.basicConfig(
    filename=os.path.join(os.getenv('ACSDATA', ''), 'sim-server.log'),
    format='%(asctime)s %(process)d %(message)s',
    level=logging.DEBUG)


class BaseHandler(BaseRequestHandler):
    """This is the base handler class from which `ListenHandler` and
    `SendHandler` classes are inherited. It only defines the custom header
    and tail for accepting some commands not related to the system protocol,
    and the `_execute_custom_command` method to parse the received custom
    command.

    :Example:
        A $system_stop%%%%% command will stop the server, a $error%%%%% command
        will configure the system in order to respond with errors, etc."""

    custom_header, custom_tail = ('$', '%%%%%')

    @property
    def system(self):
        return self.server.system

    def _execute_custom_command(self, msg_body):
        """This method accepts a custom command (without the custom header and
        tail) formatted as `command_name:par1,par2,...,parN`. It then parses
        the command and its parameters and tries to call the system's
        equivalent method, also handling unexpected exceptions.

        :param msg_body: the custom command message without the custom header
            and tail (`$` and `%%%%%` respectively)
        :type msg_body: string"""
        if ':' in msg_body:
            name, params_str = msg_body.split(':')
        else:
            name, params_str = msg_body, ''
        if params_str:
            params = params_str.split(',')
        else:
            params = ()
        try:
            response = getattr(self.system, name)(*params)
            if isinstance(response, str):
                self.socket.sendto(
                    response.encode('latin-1'),
                    self.client_address
                )
                if response == '$server_shutdown%%%%%':
                    time.sleep(0.01)
                    self.server.shutdown()
                    self.server.server_close()
        except AttributeError:
            logging.debug('command %s not supported', name)
        except Exception as ex:
            logging.debug('unexpected exception %s', ex)


class ListenHandler(BaseHandler):

    def setup(self):
        self.custom_msg = ''
        self.socket = self.request
        self.connection_oriented = True
        self.parse_method = getattr(self.system, self.server.parser)
        if not isinstance(self.socket, tuple):  # TCP client
            logging.info('Got connection from %s', self.client_address)
            greet_msg = self.system.system_greet()
            if greet_msg:
                self.socket.sendto(
                    greet_msg.encode('latin-1'),
                    self.client_address
                )
        else:  # UDP client
            self.connection_oriented = False

    def handle(self):
        """Handles incoming messages, whether they are received via a TCP or a
        UDP socket, passing them one byte at a time to the parser configured
        for this endpoint."""
        if not self.connection_oriented:  # UDP client
            msg, self.socket = self.socket
            msg += b'\n'
            self._handle(msg)
        else:  # TCP client
            while True:
                try:
                    msg = self.socket.recv(1024)
                    if not msg:
                        break
                    self._handle(msg)
                except IOError:
                    break

    def _handle(self, msg):
        """Handles a single message chunk.

        :param msg: the received message bytes.
        """
        for byte in msg:
            response = None
            byte = chr(byte)
            try:
                response = self.parse_method(byte)
            except ValueError as ex:
                logging.debug(ex)
            except Exception:
                logging.debug('unexpected exception')
            if isinstance(response, bool):
                pass
            elif response and isinstance(response, str):
                try:
                    response = response.encode('latin-1')
                    self.socket.sendto(response, self.client_address)
                except IOError:  # skip coverage
                    # Something went wrong while sending the response,
                    # probably the client was stopped without closing
                    # the connection
                    break
            else:
                logging.debug('unexpected response: %s', response)

            if byte == self.custom_header:
                self.custom_msg = byte
            elif self.custom_msg.startswith(self.custom_header):
                self.custom_msg += byte
                if self.custom_msg.endswith(self.custom_tail):
                    msg_body = self.custom_msg[1:-len(self.custom_tail)]
                    self.custom_msg = ''
                    self._execute_custom_command(msg_body)


class SendHandler(BaseHandler):

    def handle(self):
        """Method that gets called right after the `setup` method ends its
        execution. It handles messages that the server has to periodically send
        to its connected client(s)."""
        sampling_time = self.system.sampling_time
        message_queue = Queue(1)

        self.socket = self.request
        msg = None
        if isinstance(self.socket, tuple):
            msg, self.socket = self.socket
        self.socket.setblocking(False)

        self.system.subscribe(message_queue)
        while True:
            try:
                if msg:
                    custom_msg = msg
                    msg = None
                else:
                    custom_msg = self.socket.recv(1024)
                # Check if the client is sending a custom command
                if not custom_msg:
                    break
                custom_msg = custom_msg.decode('latin-1')
                if (
                    custom_msg.startswith(self.custom_header)
                    and custom_msg.endswith(self.custom_tail)
                ):
                    self._execute_custom_command(
                        custom_msg[1:-len(self.custom_tail)]
                    )
            except IOError:
                # No data received, just pass
                pass
            try:
                response = message_queue.get(timeout=sampling_time)
                self.socket.sendto(response, self.client_address)
                if self.socket.type == socket.SOCK_DGRAM:
                    break
            except Empty:
                pass
            except IOError:
                # Something went wrong while sending the message, probably
                # the client was stopped without closing the connection
                break
        self.system.unsubscribe(message_queue)


class Server:
    """Instances one or more listening/sending socket servers sharing a
    single `System` instance.

    :param system_cls: the System class to instantiate
    :param endpoints: list of endpoint dicts, each supporting:
        - `address`: (ip, port) tuple (required)
        - `type`: ThreadingTCPServer or ThreadingUDPServer
            (default: ThreadingTCPServer)
        - `mode`: 'listen' or 'send' (default: 'listen')
        - `parser`: parser method name on `System` when `mode == 'listen'`
            (default: 'parse')
    :param kwargs: arguments passed to `system_cls(**kwargs)`
    """

    handlers = {
        'listen': ListenHandler,
        'send': SendHandler,
    }

    def __init__(self, system_cls, endpoints, kwargs=None):
        if isinstance(endpoints, dict):
            endpoints = [endpoints]
        if not endpoints:
            raise ValueError('You must specify at least one endpoint.')

        self.system_kwargs = kwargs or {}

        # Resolve class if behind a factory like MultiTypeSystem
        validation_cls = system_cls
        if hasattr(system_cls, '_resolve_system_cls'):
            validation_cls = system_cls._resolve_system_cls(
                **self.system_kwargs
            )

        self.endpoints = []
        for ep in endpoints:
            address = ep.get('address')
            if not address:
                raise ValueError('Each endpoint must specify an `address`.')

            server_type = ep.get('type', ThreadingTCPServer)
            if server_type not in (ThreadingTCPServer, ThreadingUDPServer):
                raise ValueError(
                    'Provide either the `ThreadingTCPServer` class '
                    'or the `ThreadingUDPServer` class!'
                )

            mode = ep.get('mode', 'listen')
            if mode not in self.handlers:
                raise ValueError(
                    f"Unknown endpoint mode: '{mode}'. Use 'listen' or 'send'."
                )

            parser_name = ep.get('parser', 'parse')

            if mode == 'listen':
                if not issubclass(validation_cls, ListeningSystem):
                    raise TypeError(
                        f'{validation_cls.__name__} must inherit from '
                        "ListeningSystem to use mode='listen'."
                    )
                validation_cls.validate_parser(parser_name)
            elif mode == 'send':
                if not issubclass(validation_cls, SendingSystem):
                    raise TypeError(
                        f'{validation_cls.__name__} must inherit from '
                        "SendingSystem to use mode='send'."
                    )

            self.endpoints.append({
                'address': address,
                'type': server_type,
                'mode': mode,
                'parser': parser_name,
            })

        self.system_cls = system_cls
        self.system = None
        self.servers = []
        self.threads = []
        self.main_thread = None

    def _setup(self):
        self.system = self.system_cls(**self.system_kwargs)
        try:
            for ep in self.endpoints:
                server_type = ep['type']
                server_type.allow_reuse_address = True
                handler_cls = self.handlers[ep['mode']]
                srv = server_type(ep['address'], handler_cls)
                srv.system = self.system
                srv.parser = ep['parser']
                self.servers.append(srv)
        except OSError:
            for srv in self.servers:
                srv.server_close()
            self.servers.clear()
            raise

    def serve_forever(self, serving=None, errors=None):
        """Starts the System and serves incoming requests on all endpoints."""
        try:
            self._setup()
        except OSError as ex:
            if errors is not None:
                errors.put(ex)
            if serving is not None:
                serving.set()
            return

        for server in self.servers:
            t = threading.Thread(target=server.serve_forever)
            t.daemon = True
            t.start()
            self.threads.append(t)
        if serving is not None:
            serving.set()
        try:
            for t in self.threads:
                t.join()
        except KeyboardInterrupt:
            pass

    def start(self):
        """Starts a daemon thread which calls the `serve_forever` method."""
        serving = mp.Event()
        startup_errors = Queue()
        self.main_thread = threading.Thread(
            target=self.serve_forever,
            args=(serving, startup_errors),
            daemon=True
        )
        self.main_thread.start()
        serving.wait()
        if not startup_errors.empty():
            raise startup_errors.get()

    def stop(self):
        """Stops all socket servers and the underlying System."""
        if self.system is not None:
            self.system.system_stop()
        for server in self.servers:
            server.shutdown()
            server.server_close()


class Simulator:
    """This class represents the whole simulator, composed of one
    or more servers.

    :param system_module: the module that implements the System class.
    :type system_module: module that implements the System class, string
    """
    def __init__(self, system_module, **kwargs):
        if not isinstance(system_module, types.ModuleType):
            system_module = importlib.import_module(
                f'simulators.{system_module}'
            )
        self.system = system_module.System
        self.kwargs = kwargs
        self.servers = system_module.servers
        self.system_type = kwargs.get('system_type')  # From command line
        module_name = system_module.__name__.split('.')[-1]
        self.simulator_name = self.system_type or module_name
        self.processes = []

    def start(
        self,
        context="fork",
        daemon=False,
        has_started=None
    ):
        """Starts a simulator by instancing the servers listed in the given
        module."""
        started_servers = []
        ctx = mp.get_context(context)
        startup_errors = ctx.SimpleQueue()
        process_class = ctx.Process
        executor = threading.Thread
        servers = []
        try:
            for entry in self.servers:
                endpoints, ep_kwargs = self._normalize_entry(entry)
                merged_kwargs = dict(ep_kwargs)
                merged_kwargs.update(self.kwargs)
                s = Server(self.system, endpoints, merged_kwargs)
                servers.append(s)
            for s in servers:
                started = mp.Event()
                p = executor(
                    target=s.serve_forever,
                    args=(started, startup_errors),
                    daemon=daemon
                )
                self.processes.append(p)
                started_servers.append(started)
                executor = process_class
            for process in self.processes:
                process.start()
            for started_server in started_servers:
                started_server.wait()
            if not startup_errors.empty():
                raise startup_errors.get()
            print(f"Simulator '{self.simulator_name}' up and running.")
            if has_started is not None:
                has_started.set()
            if not daemon:
                for p in self.processes:
                    p.join()
                print(f"Simulator '{self.simulator_name}' stopped.")
        except KeyboardInterrupt:
            print('')  # Skip the line displaying the SIGINT character
            self.stop()
        except OSError:
            print(f"Simulator '{self.simulator_name}' already running.")
            for s in servers:
                s.stop()
            for p in self.processes:
                if isinstance(p, mp.process.BaseProcess) and p.is_alive():
                    p.terminate()
                p.join()

    def stop(self):
        """Stops a simulator by sending the custom `$system_stop%%%%%` command
        to all servers of the given simulator."""
        def _send_stop(ep):
            address = ep['address']
            server_type = ep.get('type', ThreadingTCPServer)
            if server_type == ThreadingTCPServer:
                socket_type = socket.SOCK_STREAM
            else:
                socket_type = socket.SOCK_DGRAM
            sockobj = socket.socket(socket.AF_INET, socket_type)
            try:
                sockobj.settimeout(0.1)
                sockobj.connect(address)
                try:
                    while sockobj.recv(1024):
                        pass
                except socket.timeout:
                    pass
                sockobj.sendto(b'$system_stop%%%%%', address)
                response = sockobj.recv(1024)
                if response != b'$server_shutdown%%%%%':  # skip coverage
                    logging.warning(
                        '%s %s %s',
                        'The server did not answer with the',
                        '$server_shutdown%%%%% string!',
                        'The simulator might still be running!'
                    )
            except TimeoutError:  # skip coverage
                # We don't want to log this
                pass
            except Exception as ex:  # skip coverage
                logging.debug(ex)
            finally:
                sockobj.close()

        threads = []
        for entry in self.servers:
            endpoints, _ = self._normalize_entry(entry)
            for ep in endpoints:
                t = threading.Thread(target=_send_stop, args=(ep,))
                t.start()
                threads.append(t)
        for t in threads:
            t.join()
        for p in self.processes:
            p.join()
        if self.processes:
            print(f"Simulator '{self.simulator_name}' stopped.")
        else:
            print(f"Sent stop to '{self.simulator_name}' simulator.")

    @staticmethod
    def _normalize_entry(entry):
        if isinstance(entry, tuple):
            endpoints, ep_kwargs = entry
        else:
            endpoints, ep_kwargs = entry, {}
        if isinstance(endpoints, dict):
            endpoints = [endpoints]
        return endpoints, ep_kwargs
