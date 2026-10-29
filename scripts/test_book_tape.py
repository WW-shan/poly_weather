#!/usr/bin/env python3
import json
import os

import book_tape


def test_iter_rows_merges_sidecar_between_normal_rows(tmp_path):
    main = tmp_path / 'books.jsonl'
    side = tmp_path / 'books_empty.jsonl'
    now = 1000
    main.write_text(
        json.dumps(dict(cond='c1', ts=now, yes_bid=0.4)) + '\n' +
        json.dumps(dict(cond='c1', ts=now + 2, yes_bid=0.5)) + '\n')
    side.write_text(json.dumps(dict(cond='c1', ts=now + 1, empty=True)) + '\n')
    rows = [row for _path, _lineno, row in book_tape.iter_rows(str(main))]
    assert [(r['ts'], r.get('empty', False)) for r in rows] == [
        (now, False), (now + 1, True), (now + 2, False)]


def test_iter_rows_uses_conventional_sidecar_name(tmp_path):
    main = tmp_path / 'nonweather_books.jsonl'
    side = tmp_path / 'nonweather_books_empty.jsonl'
    main.write_text(json.dumps(dict(cond='c1', ts=1, yes_bid=0.4)) + '\n')
    side.write_text(json.dumps(dict(cond='c1', ts=2, empty=True)) + '\n')
    rows = list(book_tape.iter_rows(str(main)))
    assert [r[2].get('empty', False) for r in rows] == [False, True]
    assert os.path.basename(rows[-1][0]) == side.name


def test_resolve_empty_path_tracks_custom_books_file():
    assert book_tape.resolve_empty_path(
        '/tmp/custom/books.jsonl', None) == '/tmp/custom/books_empty.jsonl'
    assert book_tape.resolve_empty_path(
        '/tmp/custom/books.jsonl', '/tmp/explicit.jsonl') == '/tmp/explicit.jsonl'
    assert book_tape.resolve_empty_path('/tmp/custom/books.jsonl', '') == ''
