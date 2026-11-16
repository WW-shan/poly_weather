"""Deny and log internet connects for the H-070 pytest child process."""
from __future__ import annotations

import json
import os
import socket
import time

_LOG = os.environ.get('H070_NETWORK_ATTEMPTS_FILE')


def _record(kind, address):
    if not _LOG:
        return
    row = {
        'ts_utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        'kind': kind,
        'address': repr(address),
    }
    with open(_LOG, 'a', encoding='utf-8') as fh:
        fh.write(json.dumps(row, sort_keys=True) + '\n')


def _is_internet(sock):
    return sock.family in (socket.AF_INET, socket.AF_INET6)


_original_connect = socket.socket.connect
_original_connect_ex = socket.socket.connect_ex
_original_create_connection = socket.create_connection


def _deny_connect(self, address):
    if _is_internet(self):
        _record('socket.connect', address)
        raise OSError('Network disabled for H-070')
    return _original_connect(self, address)


def _deny_connect_ex(self, address):
    if _is_internet(self):
        _record('socket.connect_ex', address)
        return 101
    return _original_connect_ex(self, address)


def _deny_create_connection(address, *args, **kwargs):
    _record('socket.create_connection', address)
    raise OSError('Network disabled for H-070')


socket.socket.connect = _deny_connect
socket.socket.connect_ex = _deny_connect_ex
socket.create_connection = _deny_create_connection
