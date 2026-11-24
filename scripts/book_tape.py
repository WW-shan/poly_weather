#!/usr/bin/env python3
"""Shared reader for the numeric book tape plus its empty-book sidecar."""
import heapq
import os

import pmlib


def empty_path_for(path):
    root, ext = os.path.splitext(path)
    return root + '_empty' + ext


def resolve_empty_path(path, empty_path):
    """Resolve an omitted sidecar from the selected main tape path."""
    return empty_path_for(path) if empty_path is None else empty_path


def _tagged_rows(path, strict):
    if not path or not os.path.exists(path):
        return
    for lineno, row in pmlib.iter_jsonl(path, strict=strict,
                                         require_object=True):
        yield path, lineno, row


def _sort_key(item):
    row = item[2]
    try:
        if row.get('observed_ts_ms') is not None:
            ts = float(row['observed_ts_ms']) / 1000.0
        else:
            ts = float(row.get('ts'))
    except (TypeError, ValueError, OverflowError):
        ts = float('-inf')
    return ts, 1 if row.get('empty') is True else 0


def iter_rows(path, empty_path=None, strict=True, require_exists=False):
    """Yield (source_path, line_number, row) in timestamp order.

    ``empty_path`` defaults to the conventional sidecar next to ``path``
    (``books.jsonl`` -> ``books_empty.jsonl``).  The sidecar is merged rather
    than appended because a tombstone must clear an older book and may be
    followed by a newer normal book.
    """
    if require_exists and (not path or not os.path.exists(path)):
        raise FileNotFoundError(f'book tape not found: {path}')
    empty_path = empty_path_for(path) if empty_path is None else empty_path
    streams = [_tagged_rows(path, strict)]
    if (empty_path and os.path.abspath(empty_path) != os.path.abspath(path)):
        streams.append(_tagged_rows(empty_path, strict))
    if len(streams) == 1:
        yield from streams[0]
    else:
        yield from heapq.merge(*streams, key=_sort_key)
